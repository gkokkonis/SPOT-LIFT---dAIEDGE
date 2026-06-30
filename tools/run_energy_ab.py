#!/usr/bin/env python3
"""Batch driver for the naive-vs-EKF energy A/B.

For each (mode, speed) condition: relaunch the sim with the right env, wait for
readiness, fire N V-runs back-to-back. Each run self-logs one row to the CSV
(finaldocs/metrics/naive_vs_ekf_timing.csv) via spot_setup._emit_ab_row.

Usage:
    python3 tools/run_energy_ab.py --runs 20 --sigma 0.06 \
        --conditions naive:slow naive:fast ours:slow ours:fast
Run AFTER calibration (Task 9). Locks sigma via --sigma.
"""
import argparse
import os
import subprocess
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAUNCH = os.path.join(REPO, "scripts", "start_isaac_sim_with_mcp.sh")
SIM_EXEC = os.path.join(REPO, "tools", "sim_exec.py")


def _exec(code: str) -> str:
    out = subprocess.run([sys.executable, SIM_EXEC, "-c", code],
                         capture_output=True, text=True, timeout=60)
    return (out.stdout + out.stderr).strip()


def _wait_ready(timeout=90):
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = _exec("import sys;R=sys.modules['__main__'].RUNNER;"
                  "print('READY' if getattr(R,'_arm_base',None) is not None else 'NOT_READY')")
        if "READY" in r and "NOT_READY" not in r:
            return True
        time.sleep(2)
    return False


def _run_once(seed: int, run_timeout=60):
    _exec(f"import os,sys;os.environ['SPOT_RUN_SEED']='{seed}';"
          "R=sys.modules['__main__'].RUNNER;R._start_v_demo()")
    deadline = time.time() + run_timeout
    while time.time() < deadline:
        time.sleep(2)
        st = _exec("import sys;print(sys.modules['__main__'].RUNNER._demo_phase)")
        if "IDLE" in st:
            return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=20)
    ap.add_argument("--sigma", type=float, required=True)
    ap.add_argument("--max-retries", type=int, default=6)
    ap.add_argument("--conditions", nargs="+",
                    default=["naive:slow", "naive:fast", "ours:slow", "ours:fast"])
    args = ap.parse_args()

    for cond in args.conditions:
        mode, speed = cond.split(":")
        env = dict(os.environ)
        env["SPOT_EKF_ENABLED"] = "0" if mode == "naive" else "1"
        env["SPOT_SPEED_FACTOR"] = "0.6" if speed == "slow" else "1.0"
        env["SPOT_NAIVE_NOISE_SIGMA"] = str(args.sigma) if mode == "naive" else "0.0"
        env["SPOT_NAIVE_MAX_RETRIES"] = str(args.max_retries)
        env["SPOT_AB_LOG"] = "1"
        print(f"\n=== condition {cond}: relaunching sim ===", flush=True)
        subprocess.Popen([LAUNCH], env=env, cwd=REPO,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not _wait_ready():
            print(f"!! sim not ready for {cond}, skipping", flush=True)
            continue
        for k in range(args.runs):
            ok = _run_once(seed=k)
            print(f"  {cond} run {k+1}/{args.runs} {'ok' if ok else 'TIMEOUT'}", flush=True)
        subprocess.run(["pkill", "-f", "isaac-sim-standalone-5.1"])
        time.sleep(5)
    print("\nbatch done -> finaldocs/metrics/naive_vs_ekf_timing.csv", flush=True)


if __name__ == "__main__":
    main()
