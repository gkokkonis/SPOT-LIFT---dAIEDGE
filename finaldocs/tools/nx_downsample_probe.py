#!/usr/bin/env python3
"""KPI 2.4/2.5 probe — Contact-GraspNet inference latency vs DATA.raw_num_points.

WHY raw_num_points (not the input cloud size): the estimator calls
regularize_pc_point_count(pc, raw_num_points) internally
(contact_grasp_estimator.py:160), so feeding fewer input points just gets the
cloud up/down-sampled back to raw_num_points -> zero latency change. The REAL
downsample lever is the config value raw_num_points, which sets how many points
the PointNet++ set-abstraction layers actually process.

Run INSIDE the spot_graspnet container (repo on PYTHONPATH, cwd = repo root):
    python3 kpi_validation/tools/nx_downsample_probe.py <raw_num_points> [n_iters]

Prints (parseable):
    PROBE   requested vs EFFECTIVE raw_num_points  (verify the override took!)
    INFER i ms=.. ncand=..                          (per iteration)
    RESULT raw_num_points=.. mean_ms=.. median_ms=.. min_ms=.. mean_ncand=..

Latency is content-independent, so a synthetic cloud is fine here. Accuracy
delta (needs a real scene cloud) is a separate follow-up.
"""
import sys
import time
import statistics as st
import numpy as np

# Importing grasp_infer wires sys.path for config_utils + contact_grasp_estimator
# and runs the _tf_vram_guard / config import ordering correctly.
from applications.perception import grasp_infer as GI  # noqa: E402
import config_utils  # noqa: E402
from contact_grasp_estimator import GraspEstimator  # noqa: E402
import tensorflow.compat.v1 as tf  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 2048
ITERS = int(sys.argv[2]) if len(sys.argv) > 2 else 10
CKPT = GI._DEFAULT_CHECKPOINT

cfg = config_utils.load_config(CKPT, batch_size=1, arg_configs=[])
before = cfg["DATA"].get("raw_num_points", cfg["DATA"].get("num_point"))
cfg["DATA"]["raw_num_points"] = N          # the lever
eff = cfg["DATA"].get("raw_num_points")
print(f"PROBE requested={N} before={before} EFFECTIVE_raw_num_points={eff} "
      f"num_point={cfg['DATA'].get('num_point')}", flush=True)

try:
    ge = GraspEstimator(cfg)
    ge.build_network()
    tf_cfg = tf.ConfigProto()
    tf_cfg.gpu_options.allow_growth = True
    tf_cfg.allow_soft_placement = True
    sess = tf.Session(config=tf_cfg)
    saver = tf.train.Saver(save_relative_paths=True)
    ge.load_weights(sess, saver, CKPT, mode="test")
    print("LOADED", flush=True)
except Exception as exc:  # noqa: BLE001
    print(f"BUILD_OR_LOAD_FAILED raw_num_points={eff}: {exc!r}", flush=True)
    sys.exit(2)

# Synthetic cloud, deliberately larger than N so regularize_pc_point_count must
# downsample to exactly raw_num_points (mirrors the real pipeline).
rng = np.random.RandomState(0)
cloud = (rng.rand(4096, 3).astype("float32") - 0.5) * 0.4
cloud += np.array([0.4, 0.0, 0.5], dtype="float32")


def _ncand(scores):
    if isinstance(scores, dict):
        return int(sum(len(v) for v in scores.values()))
    try:
        return int(len(scores))
    except Exception:
        return -1


# Warm up (JIT / CUDA kernels) — not timed.
for _ in range(2):
    try:
        ge.predict_scene_grasps(sess, cloud, forward_passes=1)
    except Exception as exc:  # noqa: BLE001
        print(f"INFER_FAILED raw_num_points={eff}: {exc!r}", flush=True)
        sys.exit(3)

lat, ncands = [], []
for i in range(ITERS):
    t0 = time.time()
    out = ge.predict_scene_grasps(sess, cloud, forward_passes=1)
    dt = (time.time() - t0) * 1000.0
    scores = out[1] if isinstance(out, (tuple, list)) and len(out) > 1 else {}
    lat.append(dt)
    ncands.append(_ncand(scores))
    print(f"INFER {i} ms={dt:.1f} ncand={ncands[-1]}", flush=True)

print(f"RESULT raw_num_points={eff} iters={ITERS} "
      f"mean_ms={st.mean(lat):.1f} median_ms={st.median(lat):.1f} "
      f"min_ms={min(lat):.1f} max_ms={max(lat):.1f} mean_ncand={st.mean(ncands):.1f}",
      flush=True)
