"""2-D mass+stability EKF latency benchmark (CPU vs GPU).

Same code, two JAX backends. Mirrors the 1-D ekf_cpu_vs_gpu.py pattern.

Run as:
    # CPU
    JAX_PLATFORMS=cpu /path/to/python benchmarks/ekf_2d_latency.py \\
        | tee logs/ekf2d_bench_cpu.txt
    # GPU (default)
    /path/to/python benchmarks/ekf_2d_latency.py \\
        | tee logs/ekf2d_bench_gpu.txt

The filter code (`applications/estimation/ekf_mass_stability.py`) is
untouched — only the JAX backend changes. Identical posterior is
expected; latency should differ. EKF runtime throttle (every 10
physics steps, ~6 Hz) is well below the per-step latency budget on
either backend.
"""
import argparse
import os
import statistics
import sys
import time
from pathlib import Path

# VRAM guards before jax import
os.environ.setdefault("TF_FORCE_GPU_ALLOW_GROWTH", "true")
os.environ.setdefault("XLA_PYTHON_CLIENT_PREALLOCATE", "false")

repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--warmup", type=int, default=5)
    ap.add_argument("--runs", type=int, default=200)
    ap.add_argument("--mass", type=float, default=0.10, help="true mass (kg)")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    import jax
    import numpy as np

    print("=" * 64)
    print("2-D EKF [mass, stability] latency benchmark")
    print("=" * 64)
    print(f"  python      : {sys.version.split()[0]}")
    print(f"  numpy       : {np.__version__}")
    print(f"  jax         : {jax.__version__}")
    print(f"  jax backend : {jax.default_backend()}")
    print(f"  jax devices : {jax.devices()}")
    print(f"  warmup runs : {args.warmup}")
    print(f"  timed runs  : {args.runs}")
    print()

    from applications.estimation import (
        MassStabilityEKFEstimator,
        make_decision_2d,
    )

    print("[load] instantiating EKF (triggers Dynamax JIT compile)...")
    t_load = time.perf_counter()
    ekf = MassStabilityEKFEstimator()
    # Warmup updates trigger the first JIT compile
    rng = np.random.default_rng(args.seed)
    for _ in range(args.warmup):
        tau = abs(args.mass * 9.81 * 0.55 + float(rng.normal(0, 0.3)))
        ekf.update(tau, 0.0)
    print(f"[load] EKF + JIT warmup done in {time.perf_counter() - t_load:.2f} s")

    # --- Timed runs ---
    ekf = MassStabilityEKFEstimator()  # fresh instance, JIT cache stays warm
    latencies_us = []
    prev_stab = 1.0
    decision_counts = {"PROCEED": 0, "WAIT": 0, "ABORT": 0}
    print(f"[bench] running {args.runs} timed updates...")
    for i in range(args.runs):
        tau = abs(args.mass * 9.81 * 0.55 + float(rng.normal(0, 0.3)))
        tilt = float(rng.normal(0, 0.02))
        t = time.perf_counter()
        m, s = ekf.update(tau, tilt)
        ds_dt = s - prev_stab
        prev_stab = s
        state, _ = make_decision_2d(ekf.mu, ekf.Sigma, d_s_dt=ds_dt)
        dt_us = (time.perf_counter() - t) * 1_000_000.0
        latencies_us.append(dt_us)
        decision_counts[state] = decision_counts.get(state, 0) + 1

    latencies_us.sort()
    p50 = latencies_us[len(latencies_us) // 2]
    p95 = latencies_us[int(len(latencies_us) * 0.95)]
    p99 = latencies_us[min(len(latencies_us) - 1, int(len(latencies_us) * 0.99))]
    mean_us = statistics.fmean(latencies_us)
    std_us = statistics.stdev(latencies_us) if len(latencies_us) > 1 else 0.0

    # Convergence — check the filter actually estimates the mass correctly
    final_mass, final_stab = ekf.get_state()
    final_sigma_m, final_sigma_s = ekf.get_uncertainty()

    print()
    print("=" * 64)
    print("LATENCY")
    print("=" * 64)
    print(f"  per-update mean : {mean_us:.0f} us ± {std_us:.0f}")
    print(f"               p50: {p50:.0f} us")
    print(f"               p95: {p95:.0f} us")
    print(f"               p99: {p99:.0f} us")
    print(f"               min: {latencies_us[0]:.0f} us")
    print(f"               max: {latencies_us[-1]:.0f} us")
    print(f"  rate equivalent : {1_000_000.0 / mean_us:.0f} updates/s")
    print(f"  physics budget  : 16667 us (60 Hz) — { 'OK' if mean_us < 16667 else 'OVER' }")
    print()
    print("CONVERGENCE")
    print(f"  posterior mass      : {final_mass:.4f} kg (true {args.mass})")
    print(f"  posterior stability : {final_stab:.3f}")
    print(f"  σ²_mass             : {final_sigma_m:.5f}")
    print(f"  σ²_stability        : {final_sigma_s:.5f}")
    print(f"  decision counts     : {decision_counts}")
    print("=" * 64)

    return 0


if __name__ == "__main__":
    sys.exit(main())
