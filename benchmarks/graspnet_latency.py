"""Contact-GraspNet inference latency + GPU power benchmark.

Run inside `.cgn_venv` (where TF 2.12 + cu11 libs live):

    PYTHONPATH=. .cgn_venv/bin/python benchmarks/graspnet_latency.py \\
        --warmup 5 --runs 50 \\
        | tee logs/graspnet_bench_fp32.txt

Optionally use the runtime-set LD_LIBRARY_PATH for the cu11 wheel libs:

    VENV=$PWD/.cgn_venv/lib/python3.10/site-packages/nvidia \\
    LD_LIBRARY_PATH="$VENV/cuda_runtime/lib:$VENV/cudnn/lib:$VENV/cublas/lib:$VENV/cusparse/lib:$VENV/cusolver/lib:$VENV/cufft/lib:$VENV/curand/lib:$VENV/nccl/lib" \\
    PYTHONPATH=. .cgn_venv/bin/python benchmarks/graspnet_latency.py

Reports per-run latency stats (mean, p50, p95, p99) plus the GPU power
draw before/during/after (sampled via `nvidia-smi`). Output is plain
text — drop into KPI 2.4 paper section as the FP32 baseline.

A future run with TensorRT FP16 (Week 1 of the 2-week roadmap) produces
the matched FP16 file; diff gives the energy/latency reduction claim.
"""
import argparse
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path


def _gpu_power_w() -> float:
    """Sample one instantaneous GPU power reading in watts via nvidia-smi."""
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=power.draw",
             "--format=csv,noheader,nounits"],
            text=True, timeout=2.0,
        )
        return float(out.strip().splitlines()[0])
    except Exception:
        return float("nan")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--warmup", type=int, default=5,
                    help="Warmup inferences (excluded from stats)")
    ap.add_argument("--runs", type=int, default=50,
                    help="Timed inferences for the stats")
    ap.add_argument("--points", type=int, default=2048,
                    help="Points per cloud")
    ap.add_argument("--k", type=int, default=5,
                    help="top-k value")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(repo_root))

    print("=" * 64)
    print("Contact-GraspNet inference latency benchmark")
    print("=" * 64)
    print(f"  runs        : {args.runs} (after {args.warmup} warmup)")
    print(f"  cloud size  : {args.points} pts")
    print(f"  top-k       : {args.k}")
    print(f"  python      : {sys.version.split()[0]}")

    import numpy as np
    print(f"  numpy       : {np.__version__}")
    try:
        import tensorflow as tf
        print(f"  tensorflow  : {tf.__version__}")
        print(f"  GPU devices : {tf.config.list_physical_devices('GPU')}")
    except Exception as e:
        print(f"  tensorflow  : import failed: {e}")

    print()
    print("[load] importing applications.perception.grasp_infer...")
    from applications.perception.grasp_infer import GraspInfer
    t0 = time.perf_counter()
    gi = GraspInfer()
    print(f"[load] model ready in {time.perf_counter() - t0:.2f} s")

    rng = np.random.default_rng(args.seed)
    print()
    print(f"[idle ] GPU power before warmup : {_gpu_power_w():.2f} W")
    print(f"[warm ] running {args.warmup} warmup inferences...")
    for i in range(args.warmup):
        pts = rng.uniform(0.4, 0.5, (args.points, 3)).astype(np.float32)
        _ = gi.infer_topk(pts, k=args.k)
    print(f"[warm ] GPU power after warmup  : {_gpu_power_w():.2f} W")

    latencies_ms = []
    powers_w = []
    print()
    print(f"[bench] running {args.runs} timed inferences...")
    for i in range(args.runs):
        pts = rng.uniform(0.4, 0.5, (args.points, 3)).astype(np.float32)
        t = time.perf_counter()
        out = gi.infer_topk(pts, k=args.k)
        dt_ms = (time.perf_counter() - t) * 1000.0
        latencies_ms.append(dt_ms)
        # Sample power mid-burst — read one nvidia-smi per inference.
        # Adds ~5 ms but is consistent across runs so the comparison is fair.
        powers_w.append(_gpu_power_w())
        if (i + 1) % 10 == 0:
            print(f"  [{i+1:3d}/{args.runs}] last={dt_ms:.1f}ms  "
                  f"power={powers_w[-1]:.1f}W  candidates={len(out)}")

    latencies_ms.sort()
    p50 = latencies_ms[len(latencies_ms) // 2]
    p95 = latencies_ms[int(len(latencies_ms) * 0.95)]
    p99 = latencies_ms[min(len(latencies_ms) - 1, int(len(latencies_ms) * 0.99))]
    mean_ms = statistics.fmean(latencies_ms)
    std_ms = statistics.stdev(latencies_ms) if len(latencies_ms) > 1 else 0.0

    valid_powers = [p for p in powers_w if p == p]  # filter NaN
    mean_power = statistics.fmean(valid_powers) if valid_powers else float("nan")
    energy_per_inference_mJ = mean_power * (mean_ms / 1000.0) * 1000.0

    print()
    print("=" * 64)
    print("RESULTS")
    print("=" * 64)
    print(f"  latency (ms)  mean : {mean_ms:.2f} ± {std_ms:.2f}")
    print(f"                 p50 : {p50:.2f}")
    print(f"                 p95 : {p95:.2f}")
    print(f"                 p99 : {p99:.2f}")
    print(f"                 min : {latencies_ms[0]:.2f}")
    print(f"                 max : {latencies_ms[-1]:.2f}")
    print(f"  GPU power (W) mean : {mean_power:.2f}")
    print(f"                 idle: {_gpu_power_w():.2f}")
    print(f"  energy per inference : {energy_per_inference_mJ:.2f} mJ")
    print(f"  throughput          : {1000.0 / mean_ms:.2f} inferences/s")
    print("=" * 64)

    return 0


if __name__ == "__main__":
    sys.exit(main())
