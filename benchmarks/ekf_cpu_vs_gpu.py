"""EKF CPU vs GPU benchmark — same code, two backends.

Run as:
    # CPU mode
    JAX_PLATFORMS=cpu python3 benchmarks/ekf_cpu_vs_gpu.py | tee logs/ekf_bench_cpu.txt

    # GPU mode (default)
    python3 benchmarks/ekf_cpu_vs_gpu.py | tee logs/ekf_bench_gpu.txt

The EKF code itself (`applications/estimation/ekf_mass.py`) is untouched —
only the JAX backend changes. Identical convergence is expected; latency
should differ.
"""
import os

# VRAM guards must precede any jax import (constitution §3)
os.environ.setdefault("TF_FORCE_GPU_ALLOW_GROWTH", "true")
os.environ.setdefault("XLA_PYTHON_CLIENT_PREALLOCATE", "false")

import argparse
import sys
import time
from pathlib import Path

# Make the project root importable so we get the SAME EKF the demo uses
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import jax
import numpy as np

from applications.estimation import MassEKFEstimator
from applications.estimation.decision_logic import make_decision


def synth_torque(true_mass_kg: float, lever_arm: float = 0.55, sigma: float = 0.3) -> float:
    """Synthetic wrist torque: τ = m·g·L + N(0, σ).

    Same generator as `_step_ekf` in `applications/spot_setup.py` so the
    benchmark numbers are directly comparable to the live demo readings.
    """
    g = 9.81
    return float(abs(true_mass_kg * g * lever_arm + np.random.normal(0.0, sigma)))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steps", type=int, default=1000,
                        help="Number of update steps in the latency benchmark (default: 1000)")
    parser.add_argument("--true-mass", type=float, default=0.10,
                        help="True payload mass in kg (default: 0.10)")
    parser.add_argument("--trace-steps", type=int, default=100,
                        help="Number of steps in the convergence trace (default: 100)")
    parser.add_argument("--trace-every", type=int, default=5,
                        help="Log every Nth step in the trace (default: 5)")
    parser.add_argument("--seed", type=int, default=42,
                        help="numpy random seed for reproducible torque sequence")
    args = parser.parse_args()

    np.random.seed(args.seed)

    print("=" * 70)
    print("  EKF Benchmark — Dynamax + JAX")
    print("=" * 70)
    print(f"JAX version:   {jax.__version__}")
    print(f"JAX backend:   {jax.default_backend()}")
    print(f"JAX devices:   {jax.devices()}")
    print(f"Active device: {jax.devices()[0]}")
    print(f"True mass:     {args.true_mass} kg")
    print(f"Steps (bench): {args.steps}")
    print(f"Trace steps:   {args.trace_steps} (logged every {args.trace_every})")
    print()

    # -------------------------------------------------------------------- #
    # 1. JIT pre-warm (the very first update compiles the EKF kernel;     #
    #    we exclude that latency from the benchmark)                       #
    # -------------------------------------------------------------------- #
    t0 = time.perf_counter()
    warm = MassEKFEstimator()
    warm.update(0.5)
    jax.block_until_ready(warm.mu)
    prewarm_ms = (time.perf_counter() - t0) * 1000.0
    print(f"[prewarm] JIT compile + first update: {prewarm_ms:.1f} ms")

    # -------------------------------------------------------------------- #
    # 2. Convergence trace — show that math is identical CPU vs GPU       #
    # -------------------------------------------------------------------- #
    print()
    print("=" * 70)
    print("  Convergence trace")
    print("=" * 70)
    print(f"{'step':>5}  {'tau (Nm)':>10}  {'mu (kg)':>10}  {'sigma2':>12}  decision")
    print("-" * 70)

    np.random.seed(args.seed)  # reset so trace and bench use same sequences
    ekf = MassEKFEstimator()
    for step in range(args.trace_steps):
        tau = synth_torque(args.true_mass)
        ekf.update(tau)
        jax.block_until_ready(ekf.mu)
        if step % args.trace_every == 0 or step == args.trace_steps - 1:
            mu = float(ekf.mu[0])
            sigma2 = float(ekf.Sigma[0, 0])
            decision, _ = make_decision(ekf.mu, ekf.Sigma, mass_limit=100.0)
            print(f"{step:>5}  {tau:>+10.4f}  {mu:>10.5f}  {sigma2:>12.6f}  {decision}")

    final_mu = float(ekf.mu[0])
    final_sigma2 = float(ekf.Sigma[0, 0])
    convergence_error_g = abs(final_mu - args.true_mass) * 1000.0

    # -------------------------------------------------------------------- #
    # 3. Latency benchmark — fresh filter, jax.block_until_ready every    #
    #    update for fair timing (JAX is async by default)                  #
    # -------------------------------------------------------------------- #
    print()
    print("=" * 70)
    print("  Latency benchmark")
    print("=" * 70)

    np.random.seed(args.seed + 1)
    ekf = MassEKFEstimator()
    ekf.update(0.5)            # fresh prewarm
    jax.block_until_ready(ekf.mu)

    start = time.perf_counter()
    for _ in range(args.steps):
        ekf.update(synth_torque(args.true_mass))
        jax.block_until_ready(ekf.mu)
    elapsed = time.perf_counter() - start

    avg_us_per_step = (elapsed / args.steps) * 1e6
    hz = args.steps / elapsed

    # -------------------------------------------------------------------- #
    # 4. Summary report                                                   #
    # -------------------------------------------------------------------- #
    print()
    print("=" * 70)
    print("  Summary")
    print("=" * 70)
    print(f"Backend:                 {jax.default_backend()}")
    print(f"Device:                  {jax.devices()[0]}")
    print(f"Steps benchmarked:       {args.steps}")
    print(f"Total time:              {elapsed * 1000.0:.2f} ms")
    print(f"Avg latency:             {avg_us_per_step:.2f} us/step")
    print(f"Effective rate:          {hz:.0f} Hz")
    print(f"JIT prewarm cost (one-shot): {prewarm_ms:.1f} ms")
    print()
    print(f"Final mass estimate:     {final_mu:.5f} kg  (true: {args.true_mass} kg)")
    print(f"Convergence error:       {convergence_error_g:.2f} g")
    print(f"Final variance sigma^2:  {final_sigma2:.6f}")
    print(f"Final std dev sigma:     {final_sigma2 ** 0.5:.5f} kg")
    print()
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
