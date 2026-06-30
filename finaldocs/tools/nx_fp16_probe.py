#!/usr/bin/env python3
"""KPI 2.4 on-device probe: Contact-GraspNet inference latency + peak RSS,
FP16 (TF auto mixed-precision) ON vs OFF, on the Jetson Xavier NX.

Run INSIDE the running ``spot_graspnet`` container (repo bind-mounted at
``/workspace`` and on PYTHONPATH; cwd = repo root). FP16 is selected by the
``GRASPNET_FP16`` env var, read by ``_tf_vram_guard`` at import AND by
``GraspInfer``'s ConfigProto rewriter flag — exactly the same switch the
production ``cgn_server`` uses. This is a *config flag*, not new pipeline code.

    GRASPNET_FP16=0 python3 finaldocs/tools/nx_fp16_probe.py 20
    GRASPNET_FP16=1 python3 finaldocs/tools/nx_fp16_probe.py 20

Emits parseable lines (paired by the host-side tegrastats power/RAM sampler):
    FP16 <0|1>
    LOAD_READY <epoch>
    INFER_WINDOW_START <epoch>
    INFER <i> ms=.. ncand=..
    INFER_WINDOW_END <epoch>
    MEM VmHWM_kB=..            # peak resident set of this Python process
    RESULT fp16=.. n=.. mean_ms=.. median_ms=.. p95_ms=.. min_ms=.. max_ms=.. mean_ncand=..

Latency is content-independent, so the synthetic 2048-pt cube cloud (same as
``tools/bench_cgn_optim.py``) is fine here. Accuracy parity (candidate count /
scores) is reported alongside via ncand.
"""
import os
import sys
import time
import statistics as st

import numpy as np

FP16 = os.environ.get("GRASPNET_FP16", "").strip().lower() in ("1", "true", "yes", "on")
N = int(sys.argv[1]) if len(sys.argv) > 1 else 20

# Importing grasp_infer runs the _tf_vram_guard env setup + the contact_graspnet
# sys.path wiring in the correct order (it reads GRASPNET_FP16 set above).
from applications.perception.grasp_infer import GraspInfer  # noqa: E402


def synth_cloud(n=2048, edge=0.06):
    """2048 noisy points on a 6 cm cube at (0.4, 0, 0) — identical generator to
    tools/bench_cgn_optim.py so desktop and NX numbers are comparable."""
    rng = np.random.default_rng(42)
    half = edge / 2.0
    per = n // 6
    faces = []
    cs = [([+half, 0, 0], [0, half, half]), ([-half, 0, 0], [0, half, half]),
          ([0, +half, 0], [half, 0, half]), ([0, -half, 0], [half, 0, half]),
          ([0, 0, +half], [half, half, 0]), ([0, 0, -half], [half, half, 0])]
    for c, span in cs:
        u = rng.uniform(-1, 1, per)
        v = rng.uniform(-1, 1, per)
        f = np.zeros((per, 3), np.float32)
        for a in range(3):
            f[:, a] = c[a] + (span[a] * u if span[a] != 0 else span[a] * v)
        faces.append(f)
    cl = np.concatenate(faces) + np.array([0.4, 0, 0], np.float32)
    if len(cl) < n:
        ex = rng.normal(size=(n - len(cl), 3), scale=0.005).astype(np.float32)
        cl = np.concatenate([cl, ex + np.array([0.4, 0, 0], np.float32)])
    return (cl + rng.normal(size=cl.shape, scale=0.001).astype(np.float32)).astype(np.float32)


def vmhwm_kb():
    try:
        for line in open("/proc/self/status"):
            if line.startswith("VmHWM:"):
                return int(line.split()[1])
    except Exception:
        return -1
    return -1


print(f"FP16 {1 if FP16 else 0}", flush=True)
cloud = synth_cloud()
gi = GraspInfer()
if gi.grasp_estimator is None or gi.sess is None:
    print("LOAD_FAILED", flush=True)
    sys.exit(2)
print(f"LOAD_READY {time.time():.3f}", flush=True)

# Warm (not timed): 2 passes absorb PTX JIT + grappler FP16 rewrite cost.
for _ in range(2):
    gi.infer_topk(cloud, k=5, min_score=0.1, nms_radius=0.02)

print(f"INFER_WINDOW_START {time.time():.3f}", flush=True)
lat, nc = [], []
for i in range(N):
    t0 = time.time()
    cands = gi.infer_topk(cloud, k=5, min_score=0.1, nms_radius=0.02)
    dt = (time.time() - t0) * 1000.0
    lat.append(dt)
    nc.append(len(cands))
    print(f"INFER {i} ms={dt:.1f} ncand={len(cands)}", flush=True)
print(f"INFER_WINDOW_END {time.time():.3f}", flush=True)
print(f"MEM VmHWM_kB={vmhwm_kb()}", flush=True)

lat_s = sorted(lat)
p95 = lat_s[max(0, int(0.95 * len(lat_s)) - 1)]
print(f"RESULT fp16={1 if FP16 else 0} n={N} mean_ms={st.mean(lat):.1f} "
      f"median_ms={st.median(lat):.1f} p95_ms={p95:.1f} min_ms={min(lat):.1f} "
      f"max_ms={max(lat):.1f} mean_ncand={st.mean(nc):.1f}", flush=True)
