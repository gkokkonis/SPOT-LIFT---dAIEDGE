#!/usr/bin/env python3
"""Multi-seed parity sweep, stage 1 (TF side) — one model load, N seeds.

Hardens the single-input parity evidence: for each seed, generates a fresh
synthetic cloud (same generator family, different RNG), runs the LIVE TF
path, captures the exact fed tensor + raw outputs + top-5.

    python3 /tmp/nx_trt_sweep1.py 7 123 999
Writes per seed into /workspace/logs/trt_spike/sweep/:
    s<seed>_points_2048.bin  s<seed>_tf_{grasp_preds,scores,pred_points,offset_bins}.npy
    s<seed>_tf_top5.npz
"""
import os
import sys

import numpy as np

from applications.perception.grasp_infer import GraspInfer  # noqa: E402

SEEDS = [int(x) for x in sys.argv[1:]] or [7, 123, 999]
OUT = "/workspace/logs/trt_spike/sweep"
os.makedirs(OUT, exist_ok=True)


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
print("LOAD_READY", flush=True)
ge = gi.grasp_estimator
orig_run = gi.sess.run

for seed in SEEDS:
    cloud = synth_cloud(seed)
    captured = {}

    def patched(fetches, feed_dict=None, options=None, run_metadata=None):
        if feed_dict:
            for v in feed_dict.values():
                if hasattr(v, "ndim") and getattr(v, "ndim", 0) == 3 and v.shape[-1] == 3:
                    captured["points"] = np.asarray(v, np.float32)
        return orig_run(fetches, feed_dict=feed_dict)

    gi.sess.run = patched
    cands = gi.infer_topk(cloud, k=5, min_score=0.1, nms_radius=0.02)
    gi.sess.run = orig_run
    pts = captured["points"]
    feed = {ge.placeholders["pointclouds_pl"]: pts,
            ge.placeholders["is_training_pl"]: False}
    outs = orig_run(ge.inference_ops, feed_dict=feed)
    names = ["grasp_preds", "scores", "pred_points", "offset_bins"]
    for n, a in zip(names, outs):
        np.save(os.path.join(OUT, f"s{seed}_tf_{n}.npy"), np.asarray(a, np.float32))
    pts[:, :2048, :].astype(np.float32).tofile(os.path.join(OUT, f"s{seed}_points_2048.bin"))
    poses = np.stack([p for p, s in cands]) if cands else np.zeros((0, 6), np.float32)
    scs = np.array([s for p, s in cands], np.float32)
    np.savez(os.path.join(OUT, f"s{seed}_tf_top5.npz"), poses=poses, scores=scs)
    print(f"SEED {seed} tf_top5 n={len(cands)} scores={[round(float(x),4) for x in scs]}", flush=True)
print("SWEEP1_DONE", flush=True)
