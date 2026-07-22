#!/usr/bin/env python3
"""Freeze Contact-GraspNet to a GraphDef + op census — Day-1 spike for the
TensorRT-custom-plugin path (KPI 2.4/2.5, per Miguel's 2026-06-30 suggestion).

Runs on the DESKTOP, CPU-only is fine: it only builds the graph, restores
weights, and freezes — no inference kernels execute. Loading scaffold is
verbatim from finaldocs/tools/nx_tftrt_probe.py (proven on the NX).

    PYTHONPATH=$PWD .cgn_venv/bin/python tools/cgn_freeze_graph.py [out_dir] [num_points]

``num_points`` (default: config's raw_num_points = 20000) overrides the input
point count the graph is built for. 2048 = "Route B": the real cloud size our
pipeline produces, skipping the x10 duplicate padding — same weights, the
convs are point-count-agnostic. Output: <out_dir>/cgn_frozen_<N>.pb

Emits parseable lines:
    PLACEHOLDER <tensor> dtype=.. shape=..     # every graph input candidate
    OUTPUT_NODES [..]                          # GraspEstimator.inference_ops
    FROZEN nodes=N
    FROZEN_CENSUS distinct=K [(op, count)..]   # what TRT must convert
    FROZEN_CUSTOM {op: count} total=N          # the plugin worklist
    LIVE_PLACEHOLDERS [..]                     # inputs the frozen graph keeps
    WROTE <out_dir>/cgn_frozen.pb bytes=..
"""
import collections
import os
import sys

# Importing grasp_infer wires the contact_graspnet sys.path + VRAM guard order.
from applications.perception import grasp_infer as GI  # noqa: E402
import config_utils  # noqa: E402
from contact_grasp_estimator import GraspEstimator  # noqa: E402
import tensorflow.compat.v1 as tf  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else "logs/trt_spike"
os.makedirs(OUT, exist_ok=True)

# Inference-relevant PointNet++ custom op types (the *Grad ops are training-only).
CUSTOM_OPS = {"FarthestPointSample", "GatherPoint", "GroupPoint", "ProbSample",
              "QueryBallPoint", "SelectionSort", "ThreeInterpolate", "ThreeNN"}

N_POINTS = int(sys.argv[2]) if len(sys.argv) > 2 else None

CKPT = GI._DEFAULT_CHECKPOINT
cfg = config_utils.load_config(CKPT, batch_size=1, arg_configs=[])
if N_POINTS:
    # Rebuild the graph for a different input point count (placeholder shape).
    # Weights are point-count-agnostic; the FPS/grouping pyramid (npoint_0 etc.)
    # comes from the MODEL config and is untouched.
    cfg["DATA"]["raw_num_points"] = N_POINTS
    cfg["DATA"]["ndataset_points"] = N_POINTS
ge = GraspEstimator(cfg)
# Build with is_training as a graph CONSTANT (not a placeholder): the
# batch-norm/dropout training conditionals then fold away at build time —
# no If nodes, no half-frozen branch functions (they broke tf2onnx/grappler),
# and a cleaner feed-forward graph for TensorRT.
ge.placeholders["is_training_pl"] = tf.constant(False, name="is_training_const")
ge.build_network()
tf_cfg = tf.ConfigProto()
tf_cfg.gpu_options.allow_growth = True
tf_cfg.allow_soft_placement = True
# CPU-only freeze: only place the subgraphs actually run (restore + var reads),
# not the whole graph — the PointNet++ custom ops are GPU-kernel-only and would
# otherwise fail placement on a GPU-less host.
tf_cfg.graph_options.place_pruned_graph = True
sess = tf.Session(config=tf_cfg)
saver = tf.train.Saver(save_relative_paths=True)
ge.load_weights(sess, saver, CKPT, mode="test")
print("LOADED", flush=True)

g = sess.graph
phs = [op for op in g.get_operations() if op.type == "Placeholder"]
for op in phs:
    t = op.outputs[0]
    print(f"PLACEHOLDER {t.name} dtype={t.dtype.name} shape={t.shape}", flush=True)

outs = []
for t in ge.inference_ops:
    try:
        outs.append(t.op.name)
    except Exception:  # noqa: BLE001
        pass
print(f"OUTPUT_NODES {outs}", flush=True)

frozen = tf.graph_util.convert_variables_to_constants(sess, g.as_graph_def(), outs)
print(f"FROZEN nodes={len(frozen.node)}", flush=True)
cnt = collections.Counter(n.op for n in frozen.node)
custom = {op: cnt[op] for op in sorted(CUSTOM_OPS) if cnt[op]}
print(f"FROZEN_CENSUS distinct={len(cnt)} {cnt.most_common(40)}", flush=True)
print(f"FROZEN_CUSTOM {custom} total={sum(custom.values())}", flush=True)

# Which placeholders does the frozen inference subgraph actually keep as inputs?
kept = {n.name for n in frozen.node}
live = [op.outputs[0].name for op in phs if op.name in kept]
print(f"LIVE_PLACEHOLDERS {live}", flush=True)

path = os.path.join(OUT, f"cgn_frozen_{N_POINTS or cfg['DATA']['raw_num_points']}.pb")
with open(path, "wb") as f:
    f.write(frozen.SerializeToString())
print(f"WROTE {path} bytes={os.path.getsize(path)}", flush=True)
