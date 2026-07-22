#!/usr/bin/env python3
"""TRT parity — stage 2 (compare side). Runs INSIDE spot_graspnet.

Loads a trtexec --exportOutput JSON, reports tensor-level deltas vs the
stage-1 TF reference, then — the honest part — feeds the TRT tensors through
the UNMODIFIED candidate pipeline (predict_scene_grasps postprocessing +
infer_topk sort/NMS) by mocking sess.run, and compares the resulting top-5
against the TF top-5. Zero reimplemented selection logic.

    python3 /tmp/nx_trt_parity2.py /workspace/.../trt_out_2048_fp16.json

Emits:
    TENSOR <name> maxabs=.. rel=..
    TRT_TOP5 n=.. scores=[..]
    TOP5_MATCH pos_delta_max_m=.. score_delta_max=.. same_count=../5
    PARITY_VERDICT tensor_ok=.. candidates_ok=..
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, "/tmp")
from applications.perception.grasp_infer import GraspInfer  # noqa: E402

TRT_JSON = sys.argv[1]
REF = "/workspace/logs/trt_spike"
NAMES = ["grasp_preds", "scores", "pred_points", "offset_bins"]


def synth_cloud(n=2048, edge=0.06):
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


with open(TRT_JSON) as f:
    entries = json.load(f)
trt = {}
for e in entries:
    dims = [int(x) for x in str(e["dimensions"]).split("x")]
    trt[e["name"]] = np.asarray(e["values"], np.float32).reshape(dims)

tensor_ok = True
for n in NAMES:
    ref = np.load(os.path.join(REF, f"tf_{n}.npy")).astype(np.float32)
    got = trt[n]
    if got.shape != ref.shape:
        got = got.reshape(ref.shape)
    d = float(np.max(np.abs(got - ref))) if ref.size else 0.0
    scale = float(np.max(np.abs(ref))) if ref.size else 1.0
    rel = d / max(1e-9, scale)
    # NOTE: for the 2048-pt (Route B) engine the tensors are EXPECTED to
    # differ (dedup'd neighborhoods) — tensor deltas are informational there;
    # the candidate-level comparison below is the criterion.
    print(f"TENSOR {n} maxabs={d:.6g} rel={rel:.4g}", flush=True)
    if rel > 5e-3:
        tensor_ok = False

# ---- candidate-level: same code path, TRT tensors --------------------------
gi = GraspInfer()
if gi.grasp_estimator is None or gi.sess is None:
    print("LOAD_FAILED", flush=True)
    sys.exit(2)

seq = [trt["grasp_preds"], trt["scores"], trt["pred_points"], trt["offset_bins"]]


def mock_run(fetches, feed_dict=None, options=None, run_metadata=None):
    return list(seq)


gi.sess.run = mock_run
cands = gi.infer_topk(synth_cloud(), k=5, min_score=0.1, nms_radius=0.02)

poses = np.stack([p for p, s in cands]) if cands else np.zeros((0, 6), np.float32)
scs = np.array([s for p, s in cands], np.float32)
print(f"TRT_TOP5 n={len(cands)} scores={[round(float(s), 4) for s in scs]}", flush=True)

ref5 = np.load(os.path.join(REF, "tf_top5.npz"))
rp, rs = ref5["poses"], ref5["scores"]
m = min(len(rp), len(poses))
cand_ok = len(poses) == len(rp)
if m:
    pos_d = float(np.max(np.linalg.norm(poses[:m, :3] - rp[:m, :3], axis=1)))
    sc_d = float(np.max(np.abs(scs[:m] - rs[:m])))
    print(f"TOP5_MATCH pos_delta_max_m={pos_d:.5f} score_delta_max={sc_d:.5f} "
          f"same_count={m}/{len(rp)}", flush=True)
    if pos_d > 0.01 or sc_d > 0.05:  # 1 cm / 5-point score budget
        cand_ok = False
print(f"PARITY_VERDICT tensor_ok={tensor_ok} candidates_ok={cand_ok}", flush=True)
