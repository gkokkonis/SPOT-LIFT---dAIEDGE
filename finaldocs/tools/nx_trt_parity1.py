#!/usr/bin/env python3
"""TRT parity — stage 1 (TF reference side). Runs INSIDE spot_graspnet.

Runs the standard synthetic-cube top-5 inference while capturing the EXACT
tensor fed to the TF graph, then re-fetches the 4 raw inference tensors with
that same feed. Everything the TRT engines need lands in
/workspace/logs/trt_spike/:

    points_fed.bin / .npy      (1,20000,3) exact fed tensor  -> Route A input
    points_fed_2048.bin        (1,2048,3)  its first 2048 rows (the original,
                               pre-duplication points)        -> Route B input
    tf_grasp_preds.npy, tf_scores.npy, tf_pred_points.npy, tf_offset_bins.npy
    tf_top5.npz                poses (5,6) + scores (5,) from the live path

    python3 /tmp/nx_trt_parity1.py
"""
import os
import sys

import numpy as np

sys.path.insert(0, "/tmp")
from applications.perception.grasp_infer import GraspInfer  # noqa: E402

OUT = "/workspace/logs/trt_spike"
os.makedirs(OUT, exist_ok=True)


def synth_cloud(n=2048, edge=0.06):
    """Identical generator to nx_fp16_probe.py / bench_cgn_optim.py."""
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


cloud = synth_cloud()
gi = GraspInfer()
if gi.grasp_estimator is None or gi.sess is None:
    print("LOAD_FAILED", flush=True)
    sys.exit(2)
print("LOAD_READY", flush=True)

captured = {}
orig_run = gi.sess.run


def patched(fetches, feed_dict=None, options=None, run_metadata=None):
    if feed_dict:
        for v in feed_dict.values():
            if hasattr(v, "ndim") and getattr(v, "ndim", 0) == 3 and v.shape[-1] == 3:
                captured["points"] = np.asarray(v, np.float32)
    return orig_run(fetches, feed_dict=feed_dict)


gi.sess.run = patched
cands = gi.infer_topk(cloud, k=5, min_score=0.1, nms_radius=0.02)
gi.sess.run = orig_run

pts = captured.get("points")
if pts is None:
    print("CAPTURE_FAILED", flush=True)
    sys.exit(2)
print(f"CAPTURED_FEED shape={pts.shape}", flush=True)

# Deterministic graph -> same values as the live call.
ge = gi.grasp_estimator
feed = {ge.placeholders["pointclouds_pl"]: pts,
        ge.placeholders["is_training_pl"]: False}
outs = orig_run(ge.inference_ops, feed_dict=feed)
names = ["grasp_preds", "scores", "pred_points", "offset_bins"]
for n, a in zip(names, outs):
    a = np.asarray(a, np.float32)
    np.save(os.path.join(OUT, f"tf_{n}.npy"), a)
    print(f"TF_OUT {n} shape={a.shape}", flush=True)

pts.astype(np.float32).tofile(os.path.join(OUT, "points_fed.bin"))
np.save(os.path.join(OUT, "points_fed.npy"), pts)
# regularize_pc_point_count APPENDS duplicates when oversampling, so the
# first 2048 rows are exactly the original (preprocessed) points.
pts[:, :2048, :].astype(np.float32).tofile(os.path.join(OUT, "points_fed_2048.bin"))

poses = np.stack([p for p, s in cands]) if cands else np.zeros((0, 6), np.float32)
scs = np.array([s for p, s in cands], np.float32)
np.savez(os.path.join(OUT, "tf_top5.npz"), poses=poses, scores=scs)
print(f"TF_TOP5 n={len(cands)} scores={[round(float(s),4) for s in scs]}", flush=True)
print("STAGE1_DONE", flush=True)
