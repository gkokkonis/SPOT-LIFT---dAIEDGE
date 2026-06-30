#!/usr/bin/env python3
"""KPI logger node — captures per-grasp energy + decision timing.

Runs on the Jetson (or desktop, for the comparison baseline). Subscribes
to /spot/state/observation and /spot/cmd/decision; samples SoC power
via jtop (Jetson) or turbostat-friendly /proc/stat-derived CPU load
(desktop fallback) every 100 ms.

On a grasp-cycle boundary (phase transition into REACH from any non-
REACH phase) it closes out the previous cycle and writes a CSV row:

    cycle_id, started_at_iso, ended_at_iso, wall_ms,
    n_observations, n_decisions, n_ekf_active,
    mean_power_W, peak_power_W, energy_J,
    last_mass_kg, last_stability, last_label, backend

Env vars:
    KPI_CSV         output file path (default: /workspace/logs/kpi_<ts>.csv)
    KPI_BACKEND     "jetson" (use jtop) or "desktop" (CPU% × cpu_TDP)
                    (default: jetson if jtop available, else desktop)
    KPI_CPU_TDP_W   nominal TDP for desktop CPU power estimate (default: 55)
"""

from __future__ import annotations

import csv
import datetime as dt
import os
import signal
import sys
import threading
import time
from collections import deque
from pathlib import Path


def _maybe_self_import_paths() -> None:
    here = Path(__file__).resolve()
    repo_root = here.parents[2]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))


def _now_iso() -> str:
    return dt.datetime.now().isoformat(timespec="milliseconds")


# ---------------------------------------------------------------------------#
# Power samplers
# ---------------------------------------------------------------------------#
class JetsonPowerSampler:
    """Reads `Power TOT` from jtop. Runs in its own thread because jtop
    blocks until the daemon reports."""

    def __init__(self) -> None:
        self.latest_watts = 0.0
        self.samples: deque[tuple[float, float]] = deque(maxlen=10_000)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def _run(self) -> None:
        try:
            from jtop import jtop
        except Exception as exc:
            print(f"[kpi] jtop not importable: {exc!r} — power samples = 0", file=sys.stderr)
            return
        try:
            with jtop() as j:
                while not self._stop.is_set():
                    if j.ok():
                        s = j.stats
                        # jtop reports milliwatts; we want watts.
                        mw = float(s.get("Power TOT") or 0.0)
                        watts = mw / 1000.0
                        self.latest_watts = watts
                        self.samples.append((time.time(), watts))
        except Exception as exc:
            print(f"[kpi] jtop loop ended: {exc!r}", file=sys.stderr)


class DesktopPowerSampler:
    """Fallback: estimate desktop CPU power as CPU% × TDP. For honest
    numbers we expect the user runs turbostat in parallel — see
    `scripts/measure_desktop_brain_kpi.sh` — and this estimate is just
    a sanity-check sidecar."""

    def __init__(self, tdp_w: float = 55.0) -> None:
        self.tdp_w = tdp_w
        self.latest_watts = 0.0
        self.samples: deque[tuple[float, float]] = deque(maxlen=10_000)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._prev = self._read_proc_stat()

    @staticmethod
    def _read_proc_stat() -> tuple[int, int]:
        with open("/proc/stat") as f:
            parts = f.readline().split()
        # idle = idle + iowait; total = sum of all numeric fields
        nums = list(map(int, parts[1:]))
        idle = nums[3] + nums[4]
        total = sum(nums)
        return total, idle

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def _run(self) -> None:
        while not self._stop.is_set():
            time.sleep(0.1)
            try:
                cur_total, cur_idle = self._read_proc_stat()
                pt, pi = self._prev
                self._prev = (cur_total, cur_idle)
                dt_total = cur_total - pt
                dt_idle = cur_idle - pi
                cpu_pct = max(0.0, min(1.0, 1.0 - dt_idle / dt_total)) if dt_total else 0.0
                self.latest_watts = cpu_pct * self.tdp_w
                self.samples.append((time.time(), self.latest_watts))
            except Exception:
                pass


# ---------------------------------------------------------------------------#
# Cycle aggregator
# ---------------------------------------------------------------------------#
class CycleAggregator:
    """Tracks one in-flight grasp cycle from REACH (or first observation
    after the previous SETTLE) through to the next REACH. Writes a CSV
    row when the cycle closes."""

    HEADER = [
        "cycle_id", "started_at_iso", "ended_at_iso", "wall_ms",
        "n_observations", "n_decisions", "n_ekf_active",
        "mean_power_W", "peak_power_W", "energy_J",
        "last_mass_kg", "last_stability", "last_label", "backend",
    ]

    def __init__(self, csv_path: Path, backend_label: str) -> None:
        self.csv_path = csv_path
        self.backend_label = backend_label
        self._lock = threading.Lock()
        self.cycle_id = 0
        self._reset()

        csv_path.parent.mkdir(parents=True, exist_ok=True)
        new_file = not csv_path.exists()
        self._fh = csv_path.open("a", newline="")
        self._writer = csv.writer(self._fh)
        if new_file:
            self._writer.writerow(self.HEADER)
            self._fh.flush()

    def _reset(self) -> None:
        self._t_start: float | None = None
        self._n_obs = 0
        self._n_dec = 0
        self._n_ekf = 0
        self._last_mass = ""
        self._last_stab = ""
        self._last_label = ""

    def on_observation(self, phase: str) -> None:
        with self._lock:
            if self._t_start is None and phase != "IDLE":
                self._t_start = time.time()
            self._n_obs += 1

    def on_decision(self, mass: float, stab: float, label: str) -> None:
        with self._lock:
            self._n_dec += 1
            if label:
                self._n_ekf += 1
                self._last_mass = f"{mass:.4f}"
                self._last_stab = f"{stab:.4f}"
                self._last_label = label

    def maybe_close(self, phase: str, power_samples: deque) -> bool:
        """Call after each observation; closes the cycle when SETTLE
        ends (next REACH is seen). Returns True if a row was written."""
        with self._lock:
            # Detect REACH after a non-IDLE/non-REACH state we've been in
            # — i.e. start of a new cycle. We close the previous one here.
            # First cycle: just start; nothing to close.
            if phase != "REACH":
                self._last_phase = phase
                return False
            prev_phase = getattr(self, "_last_phase", None)
            self._last_phase = "REACH"
            if prev_phase in (None, "REACH"):
                # Either first cycle ever, or we're still in REACH.
                if self._t_start is None:
                    self._t_start = time.time()
                return False
            # We were in some other phase (SETTLE typically) and just saw
            # REACH — that's a cycle boundary. Close it.
            self._close_cycle_locked(power_samples)
            self.cycle_id += 1
            self._reset()
            self._t_start = time.time()
            return True

    def force_close(self, power_samples: deque) -> bool:
        with self._lock:
            if self._t_start is None:
                return False
            self._close_cycle_locked(power_samples)
            self.cycle_id += 1
            self._reset()
            return True

    def _close_cycle_locked(self, power_samples: deque) -> None:
        t_end = time.time()
        wall_ms = int((t_end - self._t_start) * 1000) if self._t_start else 0
        in_window = [w for (t, w) in list(power_samples)
                     if self._t_start <= t <= t_end]
        if in_window:
            mean_w = sum(in_window) / len(in_window)
            peak_w = max(in_window)
            energy_j = mean_w * (wall_ms / 1000.0)
        else:
            mean_w = peak_w = energy_j = 0.0
        self._writer.writerow([
            self.cycle_id,
            dt.datetime.fromtimestamp(self._t_start).isoformat(timespec="milliseconds"),
            dt.datetime.fromtimestamp(t_end).isoformat(timespec="milliseconds"),
            wall_ms,
            self._n_obs, self._n_dec, self._n_ekf,
            f"{mean_w:.3f}", f"{peak_w:.3f}", f"{energy_j:.3f}",
            self._last_mass, self._last_stab, self._last_label,
            self.backend_label,
        ])
        self._fh.flush()
        print(f"[kpi] cycle {self.cycle_id} closed — "
              f"{wall_ms} ms, {self._n_dec} decisions, "
              f"{mean_w:.2f} W mean, {energy_j:.2f} J, "
              f"final {self._last_label}")

    def close(self) -> None:
        try:
            self._fh.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------#
# Main
# ---------------------------------------------------------------------------#
def main() -> int:
    _maybe_self_import_paths()

    import json

    from applications.ros2._ros_env import prepare_ros_env
    prepare_ros_env()
    import rclpy
    from std_msgs.msg import String
    from applications.ros2 import DEC_TOPIC, OBS_TOPIC

    ts = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
    csv_path = Path(os.environ.get(
        "KPI_CSV", f"/workspace/logs/kpi_{ts}.csv"
    ))

    backend_env = os.environ.get("KPI_BACKEND", "").lower()
    if backend_env == "jetson" or (backend_env == "" and _jtop_available()):
        sampler = JetsonPowerSampler()
        backend_label = "jetson"
    else:
        tdp = float(os.environ.get("KPI_CPU_TDP_W", "55"))
        sampler = DesktopPowerSampler(tdp_w=tdp)
        backend_label = f"desktop_tdp{int(tdp)}"

    sampler.start()
    aggr = CycleAggregator(csv_path, backend_label)

    if not rclpy.ok():
        rclpy.init()
    node = rclpy.create_node("spot_kpi_logger")

    def _on_obs(msg) -> None:
        try:
            d = json.loads(msg.data)
        except Exception:
            return
        phase = str(d.get("phase", ""))
        aggr.on_observation(phase)
        if aggr.maybe_close(phase, sampler.samples):
            pass  # row written in maybe_close

    def _on_dec(msg) -> None:
        try:
            d = json.loads(msg.data)
        except Exception:
            return
        es = d.get("ekf_state")
        if es and len(es) >= 9:
            # Tuple shape from Brain.tick(): (state1d, reason1d, mu1d,
            # sigma1d, mass2d, stab2d, ds_dt, state2d, reason2d, tau)
            try:
                state1d = str(es[0])
                mass2d = float(es[4])
                stab2d = float(es[5])
                aggr.on_decision(mass2d, stab2d, state1d)
            except Exception:
                pass

    node.create_subscription(String, OBS_TOPIC, _on_obs, 30)
    node.create_subscription(String, DEC_TOPIC, _on_dec, 30)

    def _shutdown(signum, frame):
        node.get_logger().info("shutdown — closing CSV")
        aggr.force_close(sampler.samples)
        sampler.stop()
        aggr.close()
        try:
            node.destroy_node()
            rclpy.shutdown()
        except Exception:
            pass
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    node.get_logger().info(
        f"kpi_logger online — backend={backend_label}, csv={csv_path}"
    )
    try:
        rclpy.spin(node)
    finally:
        aggr.force_close(sampler.samples)
        sampler.stop()
        aggr.close()
    return 0


def _jtop_available() -> bool:
    try:
        import jtop  # noqa: F401
        return True
    except Exception:
        return False


if __name__ == "__main__":
    sys.exit(main())
