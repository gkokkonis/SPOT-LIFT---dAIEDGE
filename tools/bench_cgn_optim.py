"""Benchmark Contact-GraspNet inference latency under each optimisation combo.

Spawns a *fresh* `cgn_server` subprocess via `ContactGraspNetClient`, with
the GRASPNET_FP16 / GRASPNET_XLA env vars set before TF imports. The
first inference is treated as a warmup (PTX JIT + XLA cluster compile)
and dropped from the timing aggregates.

Usage:
    .cgn_venv/bin/python tools/bench_cgn_optim.py \
        --combo baseline --n 20 --out logs/cgn_bench_<ts>.csv

    --combo ∈ {baseline, fp16, xla, fp16_xla}
    --n      number of timed inferences (warmup adds 1 on top)
    --out    csv path; appended to if it exists, header written if new

Output CSV columns:
    combo, n, mean_ms, p50_ms, p95_ms, min_ms, max_ms, warmup_ms,
    cloud_points, candidates_returned_first
"""

from __future__ import annotations

import argparse
import csv
import os
import statistics
import sys
import time
from pathlib import Path

import numpy as np


REPO_ROOT = Path(__file__).resolve().parent.parent


def _synthetic_cube_cloud(n_points: int = 2048, edge: float = 0.06) -> np.ndarray:
    """2048 noisy points roughly on the faces of a 6 cm cube placed at
    (0.4, 0, 0). Same scale as the live raycast cube cloud."""
    rng = np.random.default_rng(seed=42)
    half = edge / 2.0
    per_face = n_points // 6
    pts = []
    centers = [
        ([+half, 0, 0], [0, half, half]),   # +x face
        ([-half, 0, 0], [0, half, half]),   # -x face
        ([0, +half, 0], [half, 0, half]),   # +y face
        ([0, -half, 0], [half, 0, half]),   # -y face
        ([0, 0, +half], [half, half, 0]),   # +z face
        ([0, 0, -half], [half, half, 0]),   # -z face
    ]
    for c, span in centers:
        u = rng.uniform(-1, 1, per_face)
        v = rng.uniform(-1, 1, per_face)
        face = np.zeros((per_face, 3), dtype=np.float32)
        for axis in range(3):
            face[:, axis] = c[axis] + (span[axis] * u if span[axis] != 0 else span[axis] * v)
        pts.append(face)
    cloud = np.concatenate(pts, axis=0)
    cloud = cloud + np.array([0.4, 0.0, 0.0], dtype=np.float32)
    # Pad / trim to exactly n_points
    if len(cloud) < n_points:
        extra = rng.normal(size=(n_points - len(cloud), 3), scale=0.005).astype(np.float32)
        extra = extra + np.array([0.4, 0.0, 0.0], dtype=np.float32)
        cloud = np.concatenate([cloud, extra], axis=0)
    elif len(cloud) > n_points:
        idx = rng.choice(len(cloud), n_points, replace=False)
        cloud = cloud[idx]
    # Add small jitter so it's not a perfect lattice
    cloud = cloud + rng.normal(size=cloud.shape, scale=0.001).astype(np.float32)
    return cloud.astype(np.float32)


def _apply_combo_env(combo: str) -> None:
    """Set GRASPNET_FP16 / GRASPNET_XLA in os.environ before client spawn."""
    for k in ("GRASPNET_FP16", "GRASPNET_XLA"):
        os.environ.pop(k, None)
    if combo == "baseline":
        return
    if combo == "fp16":
        os.environ["GRASPNET_FP16"] = "1"
    elif combo == "xla":
        os.environ["GRASPNET_XLA"] = "1"
    elif combo == "fp16_xla":
        os.environ["GRASPNET_FP16"] = "1"
        os.environ["GRASPNET_XLA"] = "1"
    else:
        raise SystemExit(f"unknown combo {combo!r}")


def _bench(combo: str, n: int) -> dict:
    _apply_combo_env(combo)
    # Import AFTER setting env so the client forwards them.
    sys.path.insert(0, str(REPO_ROOT))
    from applications.perception.cgn_client import ContactGraspNetClient

    cloud = _synthetic_cube_cloud(n_points=2048, edge=0.06)
    client = ContactGraspNetClient()

    sys.stderr.write(f"[bench] combo={combo} — pre-warming server...\n")
    if not client.init():
        sys.stderr.write(f"[bench] init() failed for combo {combo}\n")
        client.close()
        raise SystemExit(2)

    # Warmup: one full inference (eats PTX JIT + XLA cluster compile cost).
    t0 = time.perf_counter()
    first = client.infer_topk(cloud, k=5, min_score=0.1, nms_radius=0.02)
    warmup_ms = (time.perf_counter() - t0) * 1000.0
    sys.stderr.write(
        f"[bench] combo={combo} warmup={warmup_ms:.1f}ms "
        f"first_candidates={len(first)}\n"
    )

    timings_ms = []
    for i in range(n):
        t0 = time.perf_counter()
        _ = client.infer_topk(cloud, k=5, min_score=0.1, nms_radius=0.02)
        timings_ms.append((time.perf_counter() - t0) * 1000.0)
    client.close()

    timings_ms.sort()
    p50 = statistics.median(timings_ms)
    p95 = timings_ms[max(0, int(0.95 * len(timings_ms)) - 1)]
    return {
        "combo": combo,
        "n": n,
        "mean_ms": round(statistics.fmean(timings_ms), 2),
        "p50_ms": round(p50, 2),
        "p95_ms": round(p95, 2),
        "min_ms": round(min(timings_ms), 2),
        "max_ms": round(max(timings_ms), 2),
        "warmup_ms": round(warmup_ms, 2),
        "cloud_points": int(cloud.shape[0]),
        "candidates_returned_first": len(first),
    }


def _append_csv(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header_needed = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(row.keys()))
        if header_needed:
            writer.writeheader()
        writer.writerow(row)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--combo", required=True,
                    choices=["baseline", "fp16", "xla", "fp16_xla"])
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    row = _bench(args.combo, args.n)
    _append_csv(args.out, row)
    sys.stdout.write(
        f"{row['combo']:>10s}  n={row['n']:>3d}  "
        f"mean={row['mean_ms']:>6.1f}ms  p50={row['p50_ms']:>6.1f}ms  "
        f"p95={row['p95_ms']:>6.1f}ms  warmup={row['warmup_ms']:>6.0f}ms\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
