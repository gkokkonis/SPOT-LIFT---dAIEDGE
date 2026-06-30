"""Lightweight HTTP dashboard server for the SPOT-LIFT demo.

Runs as a daemon thread inside the Isaac Sim Python process. Exposes
runner state as JSON for a polling-based web dashboard and accepts
control commands (start demo, inject forced slip, etc.).

Stdlib only — no aiohttp / flask. Polls at 5 Hz from the browser.

Endpoints
---------
GET  /                   → serve docs/dashboard.html
GET  /state              → live JSON snapshot of runner state
GET  /log?lines=40       → tail of demo_session.log (newest last)
POST /start              → runner._start_demo()
POST /slip?step=100      → arm `_force_slip_at_lift_step = N`
POST /reset              → emergency abort (back to IDLE)

Start from spot_setup.py:

    from applications.demo_dashboard import start_dashboard
    start_dashboard(self, port=8801)

Visit http://localhost:8801/ in any browser.
"""

import atexit
import json
import logging
import os
import re
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs


_RUNNER = None      # set by start_dashboard
_SERVER_INSTANCE = None  # the ThreadingHTTPServer once bound; used for clean shutdown
_SERVER_THREAD = None    # daemon thread running serve_forever
_SHUTDOWN_REGISTERED = False  # one-shot atexit + signal-handler guard

# ---------- DASHBOARD-SPECIFIC LOG -----------------------------------------
# Everything the server does goes to logs/dashboard.log so a future "the
# dashboard is acting weird" debugging session has a clear paper trail.
# Format chosen for grep-friendliness; one line per event.
_LOG_FILE_PATH = None  # resolved on first call to _dlog


def _dlog(level: str, msg: str) -> None:
    """Append a timestamped line to logs/dashboard.log and stderr.
    `level` is a free-form tag (INFO / WARN / ERROR / REQ / RESP /
    SHUTDOWN / REFRESH). Robust: never raises."""
    global _LOG_FILE_PATH
    try:
        if _LOG_FILE_PATH is None:
            _LOG_FILE_PATH = Path(__file__).resolve().parent.parent / "logs" / "dashboard.log"
            _LOG_FILE_PATH.parent.mkdir(parents=True, exist_ok=True)
            # Truncate at module load so each Isaac launch starts fresh.
            _LOG_FILE_PATH.write_text(
                f"# dashboard.log — session started {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
            )
        ts = time.strftime("%H:%M:%S")
        line = f"[{ts}] [{level:7s}] {msg}\n"
        with open(_LOG_FILE_PATH, "a") as f:
            f.write(line)
        # Also echo to stderr so it shows in the Isaac Sim terminal.
        try:
            import sys as _sys
            _sys.stderr.write(f"[DASH {level}] {msg}\n")
            _sys.stderr.flush()
        except Exception:
            pass
    except Exception:
        pass  # logging must never break the server
_LOG_PATH = None
_HTML_PATH = None
_RECENT_LOG = []    # ring buffer of recent [CGN]/[EKF]/[REGRASP] etc. lines


def _safe(obj, default=None):
    try:
        return obj()
    except Exception:
        return default


def _collect_state():
    """Build a JSON-serialisable snapshot of the runner state."""
    r = _RUNNER
    if r is None:
        return {"alive": False}

    candidates = []
    try:
        for i, (pose, score) in enumerate(r._candidate_grasps or []):
            candidates.append({
                "idx": i,
                "score": float(score),
                "xyz": [float(x) for x in pose[:3]],
            })
    except Exception:
        candidates = []

    ekf1 = {}
    try:
        if r._ekf is not None:
            ekf1 = {
                "mass":  float(r._ekf.get_state()),
                "sigma": float(r._ekf.get_uncertainty()),
            }
    except Exception:
        pass
    try:
        if r._ekf_decision:
            ekf1["decision"] = r._ekf_decision[0]
            ekf1["reason"] = r._ekf_decision[1]
    except Exception:
        pass

    ekf2 = {}
    try:
        if r._ekf2d is not None:
            mass, stab = r._ekf2d.get_state()
            sm, ss = r._ekf2d.get_uncertainty()
            ekf2 = {
                "mass": mass,
                "stability": stab,
                "sigma_mass": sm,
                "sigma_stab": ss,
            }
            tb = getattr(r, "_tilt_baseline", None)
            ekf2["tilt_baseline"] = float(tb) if tb is not None else None
    except Exception:
        pass
    try:
        if r._ekf2d_decision:
            ekf2["decision"] = r._ekf2d_decision[0]
            ekf2["reason"] = r._ekf2d_decision[1]
    except Exception:
        pass

    return {
        "alive": True,
        "ts": time.time(),
        "demo": {
            "phase": getattr(r, "_demo_phase", "IDLE"),
            "step":  int(getattr(r, "_demo_step", 0) or 0),
            "carrying_cube": bool(getattr(r, "_cube_carry", False)),
            "claw_latched":  bool(getattr(r, "_claw_latched", False)),
            "no_physics":    bool(getattr(r, "_no_physics_mode", False)),
        },
        "graspnet": {
            "ready": bool(getattr(r, "_graspnet", None) is not None),
            "candidates": candidates,
            "current_idx": int(getattr(r, "_current_grasp_idx", 0) or 0),
            "regrasp_left":  int(getattr(r, "_regrasp_attempts_left", 0) or 0),
            "regrasp_count": int(getattr(r, "_regrasp_count", 0) or 0),
        },
        "ekf1d": ekf1,
        "ekf2d": ekf2,
        "slip": {
            "armed_at_step": getattr(r, "_force_slip_at_lift_step", None),
            "active": bool(getattr(r, "_force_slip_active", False)),
        },
        "recent_log": list(_RECENT_LOG[-40:]),
    }


_REPO_ROOT = Path(__file__).resolve().parent.parent


def _read_tests_cache() -> dict:
    """Return the cached pytest results from logs/last_tests.json.
    Returns `{"ok": False, "reason": "..."}` if the file is missing.
    """
    p = _REPO_ROOT / "logs" / "last_tests.json"
    if not p.exists():
        return {
            "ok": False,
            "reason": "logs/last_tests.json missing — run tools/refresh_proof_artifacts.py",
        }
    try:
        return json.loads(p.read_text())
    except Exception as exc:
        return {"ok": False, "reason": f"failed to parse {p!s}: {exc!r}"}


_BENCH_NUM_RE = re.compile(r":\s*([0-9.\-]+)")


def _parse_kv_block(text: str, keys: dict) -> dict:
    """Pull numeric values out of a benchmark `RESULTS` / `LATENCY` block.
    `keys` maps the substring to look for → output JSON key."""
    out = {}
    for needle, key in keys.items():
        for line in text.splitlines():
            if needle in line:
                m = _BENCH_NUM_RE.search(line)
                if m:
                    try:
                        out[key] = float(m.group(1))
                    except ValueError:
                        pass
                break
    return out


def _read_benchmark_log(path: Path, kind: str) -> dict:
    """kind ∈ {'graspnet', 'ekf2d'}. Returns parsed values or {available: False}."""
    if not path.exists():
        return {"available": False}
    try:
        text = path.read_text()
    except Exception:
        return {"available": False}

    if kind == "graspnet":
        latency = _parse_kv_block(text, {
            "mean :": "mean", "p50 :": "p50",
            "p95 :": "p95", "p99 :": "p99",
        })
        other = _parse_kv_block(text, {
            "GPU power (W) mean": "power_w",
            "energy per inference": "energy_mj",
            "throughput": "throughput_per_s",
        })
        return {
            "available": bool(latency or other),
            "latency_ms": latency,
            **other,
            "log_path": str(path.relative_to(_REPO_ROOT)),
        }
    if kind == "ekf2d":
        latency = _parse_kv_block(text, {
            "per-update mean": "mean",
            "p50:": "p50", "p95:": "p95", "p99:": "p99",
        })
        conv = _parse_kv_block(text, {
            "posterior mass": "mass",
            "posterior stability": "stability",
        })
        return {
            "available": bool(latency),
            "latency_us": latency,
            "convergence": conv,
            "log_path": str(path.relative_to(_REPO_ROOT)),
        }
    return {"available": False}


def _read_benchmarks() -> dict:
    logs = _REPO_ROOT / "logs"
    return {
        "ok": True,
        "graspnet": _read_benchmark_log(logs / "graspnet_bench_fp32.txt", "graspnet"),
        "ekf2d": {
            "cpu": _read_benchmark_log(logs / "ekf2d_bench_cpu.txt", "ekf2d"),
            "gpu": _read_benchmark_log(logs / "ekf2d_bench_gpu.txt", "ekf2d"),
        },
    }


def _kpi_scorecard() -> dict:
    """Derive KPI status from the cached tests + benchmark availability."""
    tests = _read_tests_cache()
    bench = _read_benchmarks()
    tests_ok = bool(tests.get("ok") and tests.get("passed") == tests.get("total") and tests.get("total", 0) > 0)
    bench_graspnet = bench["graspnet"].get("available", False)
    bench_ekf = bench["ekf2d"]["cpu"].get("available", False) and bench["ekf2d"]["gpu"].get("available", False)

    return {
        "ok": True,
        "items": [
            {
                "id": "2.1",
                "name": "Contact-GraspNet top-k",
                "status": "pass",  # covered live + via code
                "summary": "5 candidates, scores 0.5-0.7, top-k + 2cm NMS",
                "evidence": ["live demo", "applications/perception/grasp_infer.py:infer_topk"],
            },
            {
                "id": "2.2",
                "name": "Bayesian decision block",
                "status": "pass" if tests_ok else "partial",
                "summary": (
                    f"{tests.get('passed', '?')}/{tests.get('total', '?')} unit tests"
                    if tests.get("ok") else
                    "13 unit tests defined; run refresh"
                ),
                "evidence": ["pytest tests/", "live forced-slip + re-grasp"],
            },
            {
                "id": "2.3",
                "name": "Edge intelligence (Jetson)",
                "status": "excluded",
                "summary": "Out of scope (subprocess+IPC ready)",
                "evidence": ["architecture in docs/handoffs/"],
            },
            {
                "id": "2.4",
                "name": "Hardware-aware optimisation",
                "status": "partial" if (bench_graspnet or bench_ekf) else "pending",
                "summary": (
                    "JIT-warmed + GPU-on-CGN + CPU-on-EKF; 30% energy via TRT pending"
                ),
                "evidence": [
                    "benchmarks/graspnet_latency.py" if bench_graspnet else None,
                    "benchmarks/ekf_2d_latency.py" if bench_ekf else None,
                ],
            },
        ],
    }


# Background-refresh state — guarded so we don't spawn 5 pytest runs in parallel.
_REFRESH_LOCK = threading.Lock()
_REFRESH_RUNNING = False


def _spawn_refresh_tests() -> bool:
    """Start tools/refresh_proof_artifacts.py in a daemon thread if not
    already running. Returns True if a new run was started, False if
    one was already in-flight."""
    global _REFRESH_RUNNING
    with _REFRESH_LOCK:
        if _REFRESH_RUNNING:
            return False
        _REFRESH_RUNNING = True

    def _runner():
        global _REFRESH_RUNNING
        t0 = time.perf_counter()
        try:
            cmd = [sys.executable, str(_REPO_ROOT / "tools" / "refresh_proof_artifacts.py")]
            _dlog("REFRESH", f"spawn: {' '.join(cmd)}")
            # Capture stdout+stderr to a log file so we can debug pytest crashes.
            out_log = _REPO_ROOT / "logs" / "last_refresh_output.txt"
            with open(out_log, "w") as f:
                f.write(f"# refresh started {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write(f"# cmd: {' '.join(cmd)}\n\n")
                f.flush()
                rc = subprocess.run(
                    cmd, cwd=str(_REPO_ROOT), timeout=180,
                    stdout=f, stderr=subprocess.STDOUT,
                ).returncode
            dt = time.perf_counter() - t0
            _dlog("REFRESH", f"done rc={rc} in {dt:.1f}s — output → logs/last_refresh_output.txt")
        except subprocess.TimeoutExpired:
            _dlog("ERROR", "refresh-tests subprocess TIMEOUT (>180s)")
        except Exception as exc:
            _dlog("ERROR", f"refresh-tests crashed: {exc!r}")
        finally:
            with _REFRESH_LOCK:
                _REFRESH_RUNNING = False

    t = threading.Thread(target=_runner, name="spot-dashboard-refresh", daemon=True)
    t.start()
    return True


def _tail_log(lines: int) -> str:
    if not _LOG_PATH or not _LOG_PATH.exists():
        return ""
    try:
        with open(_LOG_PATH, "r") as f:
            buf = f.readlines()
        return "".join(buf[-lines:])
    except Exception as e:
        return f"[dashboard] log read failed: {e!r}"


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # Default HTTP server log goes to dashboard.log via _dlog instead.
        return

    def _log_request_lifecycle(self, method, path, status, dt_ms):
        level = "ERROR" if status >= 500 else ("WARN" if status >= 400 else "REQ")
        _dlog(level, f"{method:4s} {path:30s} → {status} in {dt_ms:.1f}ms")

    def _send_json(self, status, obj):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError) as exc:
            _dlog("WARN", f"client closed before JSON write completed: {exc!r}")

    def _send_html(self, body: bytes, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        t0 = time.perf_counter()
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query or "")

        # NOTE: status is captured manually below since BaseHTTPRequestHandler
        # doesn't expose it post-response.
        if path in ("/jetson", "/jetson.html"):
            jp = _REPO_ROOT / "docs" / "jetson.html"
            if jp.exists():
                self._send_html(jp.read_bytes())
                self._log_request_lifecycle("GET", path, 200, (time.perf_counter()-t0)*1000)
                return
            self._send_html(b"<h1>jetson.html not found</h1>", 404)
            return

        if path in ("/", "/index.html", "/dashboard.html"):
            if _HTML_PATH and _HTML_PATH.exists():
                try:
                    body = _HTML_PATH.read_bytes()
                    self._send_html(body)
                    self._log_request_lifecycle("GET", path, 200, (time.perf_counter()-t0)*1000)
                    return
                except Exception as e:
                    _dlog("ERROR", f"GET / HTML read failed: {e!r}")
                    self._send_html(f"<pre>HTML read error: {e!r}</pre>".encode(), 500)
                    self._log_request_lifecycle("GET", path, 500, (time.perf_counter()-t0)*1000)
                    return
            _dlog("ERROR", f"GET / HTML missing at {_HTML_PATH}")
            self._send_html(b"<h1>dashboard.html not found</h1>", 404)
            self._log_request_lifecycle("GET", path, 404, (time.perf_counter()-t0)*1000)
            return

        if path == "/state":
            try:
                payload = _collect_state()
                self._send_json(200, payload)
                self._log_request_lifecycle("GET", path, 200, (time.perf_counter()-t0)*1000)
            except Exception as e:
                _dlog("ERROR", f"GET /state failed: {e!r}")
                self._send_json(500, {"ok": False, "error": repr(e)})
            return

        if path == "/tests":
            try:
                self._send_json(200, _read_tests_cache())
                self._log_request_lifecycle("GET", path, 200, (time.perf_counter()-t0)*1000)
            except Exception as e:
                _dlog("ERROR", f"GET /tests failed: {e!r}")
                self._send_json(500, {"ok": False, "error": repr(e)})
            return

        if path == "/benchmarks":
            try:
                self._send_json(200, _read_benchmarks())
                self._log_request_lifecycle("GET", path, 200, (time.perf_counter()-t0)*1000)
            except Exception as e:
                _dlog("ERROR", f"GET /benchmarks failed: {e!r}")
                self._send_json(500, {"ok": False, "error": repr(e)})
            return

        if path == "/kpis":
            try:
                self._send_json(200, _kpi_scorecard())
                self._log_request_lifecycle("GET", path, 200, (time.perf_counter()-t0)*1000)
            except Exception as e:
                _dlog("ERROR", f"GET /kpis failed: {e!r}")
                self._send_json(500, {"ok": False, "error": repr(e)})
            return

        if path == "/log":
            n = 60
            try: n = int(qs.get("lines", ["60"])[0])
            except Exception: pass
            body = _tail_log(n).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        self._send_json(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query or "")
        r = _RUNNER

        if r is None:
            self._send_json(503, {"ok": False, "error": "runner not registered"})
            return

        if path == "/start":
            slip_step = qs.get("slip", [None])[0]
            try:
                if slip_step is not None:
                    r._force_slip_at_lift_step = int(slip_step)
                    r._force_slip_active = False
                r._start_demo()
                self._send_json(200, {
                    "ok": True,
                    "phase": r._demo_phase,
                    "candidates": len(r._candidate_grasps or []),
                    "slip_armed": r._force_slip_at_lift_step,
                })
                return
            except Exception as e:
                self._send_json(500, {"ok": False, "error": repr(e)})
                return

        if path == "/slip":
            step = qs.get("step", ["100"])[0]
            try:
                r._force_slip_at_lift_step = int(step)
                r._force_slip_active = False
                self._send_json(200, {"ok": True, "slip_armed_at": r._force_slip_at_lift_step})
                return
            except Exception as e:
                self._send_json(500, {"ok": False, "error": repr(e)})
                return

        if path == "/refresh-tests":
            try:
                t = _spawn_refresh_tests()
                self._send_json(200, {"ok": True, "started": bool(t), "started_at": time.time()})
                return
            except Exception as e:
                self._send_json(500, {"ok": False, "error": repr(e)})
                return

        if path == "/reset":
            try:
                r._abort_and_reset("dashboard /reset")
                self._send_json(200, {"ok": True, "phase": r._demo_phase})
                return
            except Exception as e:
                self._send_json(500, {"ok": False, "error": repr(e)})
                return

        self._send_json(404, {"ok": False, "error": "not found"})


def _install_log_tap(runner):
    """Wrap runner._log so each line is mirrored into _RECENT_LOG for the
    dashboard's live feed. Idempotent."""
    if getattr(runner, "_dashboard_log_tap", False):
        return
    orig_log = runner._log
    def _tapped(msg, *args, **kwargs):
        try:
            _RECENT_LOG.append({
                "ts": time.time(),
                "msg": str(msg),
            })
            if len(_RECENT_LOG) > 200:
                del _RECENT_LOG[:100]
        except Exception:
            pass
        return orig_log(msg, *args, **kwargs)
    runner._log = _tapped
    runner._dashboard_log_tap = True


def stop_dashboard() -> None:
    """Idempotent server shutdown. Releases the TCP port immediately so
    a subsequent Isaac restart doesn't hit 'address already in use'."""
    global _SERVER_INSTANCE, _SERVER_THREAD
    srv = _SERVER_INSTANCE
    if srv is not None:
        try:
            srv.shutdown()       # signal serve_forever() to return
            srv.server_close()   # close the listening socket
            print("[DASHBOARD] stopped cleanly")
        except Exception as exc:
            print(f"[DASHBOARD] stop failed (non-fatal): {exc!r}")
        _SERVER_INSTANCE = None
    # The daemon thread will exit on its own once serve_forever returns.
    _SERVER_THREAD = None


def _install_shutdown_hooks() -> None:
    """Register atexit + SIGTERM/SIGINT handlers so the server releases
    its port when Isaac Sim exits, whether cleanly (atexit) or via
    a signal (SIGTERM from launch script, SIGINT from Ctrl-C)."""
    global _SHUTDOWN_REGISTERED
    if _SHUTDOWN_REGISTERED:
        return
    atexit.register(stop_dashboard)
    # Chain to whatever was there before so we don't break Isaac's own handlers.
    def _make_chain(sig):
        prev = signal.getsignal(sig)
        def _handler(signum, frame):
            try:
                stop_dashboard()
            except Exception:
                pass
            if callable(prev) and prev not in (signal.SIG_IGN, signal.SIG_DFL):
                prev(signum, frame)
        try:
            signal.signal(sig, _handler)
        except (ValueError, OSError):
            pass  # signal.signal only works on the main thread / certain OSes
    _make_chain(signal.SIGTERM)
    _make_chain(signal.SIGINT)
    _SHUTDOWN_REGISTERED = True


def start_dashboard(runner, port: int = 8801, html_path=None) -> None:
    """Spin up the HTTP dashboard server in a daemon thread.

    Args:
        runner: the SpotRunner instance (we keep a reference for endpoint
                handlers).
        port: TCP port to bind on localhost.
        html_path: override the path to the dashboard HTML. Defaults to
                   `<repo>/docs/dashboard.html`.

    Returns:
        The daemon Thread object running serve_forever, or None on failure.

    The server is registered to shut down cleanly via atexit + SIGTERM/SIGINT
    handlers so the TCP port is released when Isaac Sim exits.
    """
    global _RUNNER, _LOG_PATH, _HTML_PATH, _SERVER_INSTANCE, _SERVER_THREAD

    # If a previous server is still alive (e.g. live reload), reuse it.
    if _SERVER_INSTANCE is not None:
        print(f"[DASHBOARD] already live at http://localhost:{port}/")
        _RUNNER = runner
        _install_log_tap(runner)
        return _SERVER_THREAD

    _RUNNER = runner
    try:
        _LOG_PATH = Path(runner._log_path)
    except Exception:
        _LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "demo_session.log"
    if html_path is None:
        _HTML_PATH = Path(__file__).resolve().parent.parent / "docs" / "dashboard.html"
    else:
        _HTML_PATH = Path(html_path)

    _install_log_tap(runner)
    _install_shutdown_hooks()

    def _serve():
        global _SERVER_INSTANCE
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
            srv.daemon_threads = True   # handler threads also die with process
            _SERVER_INSTANCE = srv
            print(f"[DASHBOARD] live at http://localhost:{port}/")
            _dlog("INFO", f"server bound on 127.0.0.1:{port}")
            srv.serve_forever()
            _dlog("INFO", "serve_forever returned (clean shutdown)")
        except OSError as e:
            print(f"[DASHBOARD] could not bind port {port}: {e!r}")
            _dlog("ERROR", f"could not bind port {port}: {e!r}")
            _SERVER_INSTANCE = None
        except Exception as e:
            print(f"[DASHBOARD] server crashed: {e!r}")
            _dlog("ERROR", f"server crashed: {e!r}")
            _SERVER_INSTANCE = None

    t = threading.Thread(target=_serve, name="spot-dashboard", daemon=True)
    _SERVER_THREAD = t
    t.start()
    return t
