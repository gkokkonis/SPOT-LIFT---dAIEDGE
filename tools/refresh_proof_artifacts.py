#!/usr/bin/env python3
"""Run pytest + (optionally) benchmarks, write structured artifacts that the
dashboard reads to populate the Tests + Benchmarks panels.

Outputs:
  - logs/last_tests.json          → consumed by /tests endpoint
  - logs/last_refresh_output.txt  → captured pytest stdout/stderr (debug)
  - logs/graspnet_bench_fp32.txt  → only if --refresh-benchmarks
  - logs/ekf2d_bench_cpu.txt      → only if --refresh-benchmarks
  - logs/ekf2d_bench_gpu.txt      → only if --refresh-benchmarks

The pytest output is parsed with simple regex on the `-v` text format.
No `pytest-json-report` dependency required.

Usage:
    python3 tools/refresh_proof_artifacts.py                  # tests only (~60s)
    python3 tools/refresh_proof_artifacts.py --refresh-benchmarks  # +5 min
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LOGS = REPO / "logs"
LOGS.mkdir(parents=True, exist_ok=True)

ISAAC_PY = "/home/spot/Desktop/isaac-sim-standalone-5.1.0-linux-x86_64/kit/python/bin/python3"
if not Path(ISAAC_PY).exists():
    ISAAC_PY = sys.executable  # fallback


# Matches lines like:
#   tests/test_decision_logic_2d.py::test_proceed_happy_path PASSED [  7%]
#   tests/test_ekf_mass_stability.py::test_slip FAILED [...]
TEST_LINE_RE = re.compile(
    r"^(?P<file>tests/\S+\.py)::(?P<name>\S+)\s+(?P<status>PASSED|FAILED|SKIPPED|XFAIL|XPASS)"
)
SUMMARY_RE = re.compile(r"(\d+)\s+(passed|failed|skipped|errors?|warnings?)")
DURATION_RE = re.compile(r"in\s+([\d.]+)s")


def run_pytest() -> dict:
    """Run pytest, parse the verbose output, return a JSON-ready dict."""
    print("[refresh] running pytest tests/ -v ...", flush=True)
    t0 = time.perf_counter()
    cmd = [ISAAC_PY, "-m", "pytest", "tests/", "-v", "--tb=short", "--no-header"]
    proc = subprocess.run(
        cmd, cwd=str(REPO), capture_output=True, text=True, timeout=180
    )
    elapsed = time.perf_counter() - t0
    full_out = proc.stdout + ("\n[STDERR]\n" + proc.stderr if proc.stderr else "")

    tests = []
    for line in full_out.splitlines():
        m = TEST_LINE_RE.search(line)
        if m:
            tests.append({
                "file": os.path.basename(m.group("file")),
                "name": m.group("name"),
                "status": m.group("status"),
            })

    counts = {"passed": 0, "failed": 0, "skipped": 0}
    for t in tests:
        s = t["status"].lower()
        if s == "passed":  counts["passed"] += 1
        elif s == "failed": counts["failed"] += 1
        elif s == "skipped": counts["skipped"] += 1

    # Pytest summary line override (more reliable on summary mode)
    for line in full_out.splitlines():
        if "passed" in line.lower() or "failed" in line.lower():
            for n, kind in SUMMARY_RE.findall(line):
                if kind.startswith("passed"):  counts["passed"]  = int(n)
                if kind.startswith("failed"):  counts["failed"]  = int(n)
                if kind.startswith("skipped"): counts["skipped"] = int(n)

    total = counts["passed"] + counts["failed"] + counts["skipped"]
    dur_match = DURATION_RE.search(full_out)
    parsed_duration = float(dur_match.group(1)) if dur_match else None

    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "ran_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "duration_s": parsed_duration if parsed_duration is not None else round(elapsed, 1),
        "wallclock_s": round(elapsed, 1),
        "passed": counts["passed"],
        "failed": counts["failed"],
        "skipped": counts["skipped"],
        "total": total or len(tests),
        "tests": tests,
        "python": ISAAC_PY,
    }


def run_graspnet_benchmark() -> int:
    print("[refresh] running benchmarks/graspnet_latency.py (FP32) ...", flush=True)
    venv_nvidia = REPO / ".cgn_venv/lib/python3.10/site-packages/nvidia"
    ld = ":".join(str(venv_nvidia / sub) for sub in (
        "cuda_runtime/lib", "cudnn/lib", "cublas/lib",
        "cusparse/lib", "cusolver/lib", "cufft/lib",
        "curand/lib", "nccl/lib",
    ))
    env = os.environ.copy()
    env["LD_LIBRARY_PATH"] = ld + ":" + env.get("LD_LIBRARY_PATH", "")
    env["TF_CPP_MIN_LOG_LEVEL"] = "2"
    env["PYTHONPATH"] = str(REPO)
    cgn_py = str(REPO / ".cgn_venv/bin/python")
    out_path = LOGS / "graspnet_bench_fp32.txt"
    with open(out_path, "w") as f:
        return subprocess.run(
            [cgn_py, str(REPO / "benchmarks/graspnet_latency.py"),
             "--warmup", "5", "--runs", "30"],
            cwd=str(REPO), env=env, stdout=f, stderr=subprocess.STDOUT,
            timeout=600,
        ).returncode


def run_ekf_benchmark(jax_platforms: str, out_name: str) -> int:
    print(f"[refresh] running benchmarks/ekf_2d_latency.py ({jax_platforms or 'gpu'}) ...", flush=True)
    env = os.environ.copy()
    if jax_platforms:
        env["JAX_PLATFORMS"] = jax_platforms
    out_path = LOGS / out_name
    with open(out_path, "w") as f:
        return subprocess.run(
            [ISAAC_PY, str(REPO / "benchmarks/ekf_2d_latency.py"),
             "--warmup", "5", "--runs", "200"],
            cwd=str(REPO), env=env, stdout=f, stderr=subprocess.STDOUT,
            timeout=180,
        ).returncode


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh-benchmarks", action="store_true",
                    help="Also re-run the latency benchmarks (~5 min total)")
    args = ap.parse_args()

    tests_payload = run_pytest()
    out_json = LOGS / "last_tests.json"
    out_json.write_text(json.dumps(tests_payload, indent=2))
    print(f"[refresh] wrote {out_json} — "
          f"{tests_payload['passed']}/{tests_payload['total']} passed "
          f"in {tests_payload['duration_s']}s", flush=True)

    if args.refresh_benchmarks:
        rc = run_graspnet_benchmark()
        print(f"[refresh] graspnet bench rc={rc}", flush=True)
        rc = run_ekf_benchmark("", "ekf2d_bench_gpu.txt")
        print(f"[refresh] ekf gpu bench rc={rc}", flush=True)
        rc = run_ekf_benchmark("cpu", "ekf2d_bench_cpu.txt")
        print(f"[refresh] ekf cpu bench rc={rc}", flush=True)


if __name__ == "__main__":
    main()
