#!/usr/bin/env python3
"""Multi-seed parity sweep, stage 2 (compare) — one model load, N seeds.

    python3 /tmp/nx_trt_sweep2.py 7 123 999
Reads s<seed>_trt.json (trtexec output) + the stage-1 refs; pipes the TRT
tensors through the UNMODIFIED candidate pipeline with the matching cloud.
"""
import json
import os
import sys

import numpy as np

from applications.perception.grasp_infer import GraspInfer  # noqa: E402

SEEDS = [int(x) for x in sys.argv[1:]] or [7, 123, 999]
D = "/workspace/logs/trt_spike/sweep"
NAMES = ["grasp_preds", "scores", "pred_points", "offset_bins"]


def synth_cloud(seed, n=2048, edge=0.06):
    rng = np.random.default_rng(seed)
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


gi = GraspInfer()
if gi.grasp_estimator is None or gi.sess is None:
    print("LOAD_FAILED", flush=True)
    sys.exit(2)
orig_run = gi.sess.run

JSON_DIR = "/workspace/applications/perception/trt_plugins"  # host-writable

for seed in SEEDS:
    with open(os.path.join(JSON_DIR, f"sweep_s{seed}_trt.json")) as f:
        entries = json.load(f)
    trt = {}
    for e in entries:
        dims = [int(x) for x in str(e["dimensions"]).split("x")]
        trt[e["name"]] = np.asarray(e["values"], np.float32).reshape(dims)
    seq = [trt["grasp_preds"], trt["scores"], trt["pred_points"], trt["offset_bins"]]
    gi.sess.run = lambda *a, **k: list(seq)
    cands = gi.infer_topk(synth_cloud(seed), k=5, min_score=0.1, nms_radius=0.02)
    gi.sess.run = orig_run
    poses = np.stack([p for p, s in cands]) if cands else np.zeros((0, 6), np.float32)
    scs = np.array([s for p, s in cands], np.float32)
    ref = np.load(os.path.join(D, f"s{seed}_tf_top5.npz"))
    rp, rs = ref["poses"], ref["scores"]
    m = min(len(rp), len(poses))
    pos_d = float(np.max(np.linalg.norm(poses[:m, :3] - rp[:m, :3], axis=1))) if m else -1
    sc_d = float(np.max(np.abs(scs[:m] - rs[:m]))) if m else -1
    same_n = len(poses) == len(rp)
    print(f"SEED {seed} n={len(poses)}/{len(rp)} trt_scores={[round(float(x),4) for x in scs]} "
          f"pos_delta_max_m={pos_d:.5f} score_delta_max={sc_d:.5f} "
          f"ok={same_n and pos_d <= 0.01 and sc_d <= 0.05}", flush=True)
print("SWEEP2_DONE", flush=True)
