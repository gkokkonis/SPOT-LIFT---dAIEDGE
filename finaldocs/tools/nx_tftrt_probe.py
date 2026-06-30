#!/usr/bin/env python3
"""KPI 2.4 on-device TF-TRT feasibility probe (Jetson Xavier NX).

The DESKTOP ruled out TF-TRT because its TensorRT (10.16) cannot bind TF 2.12's
TF-TRT 8.x bridge. The NX ships TensorRT 8.5.2.2 — a *compatible* pairing — so
the NX is where TF-TRT can actually be attempted. This is the ONE timeboxed,
no-custom-plugin attempt the milestone asks for. It:

  1. builds the Contact-GraspNet inference graph + restores published weights,
  2. freezes it to a GraphDef (outputs = GraspEstimator.inference_ops),
  3. censuses op types, counting the PointNet++ custom CUDA ops that TensorRT
     has NO converter for (they act as hard segmentation boundaries),
  4. runs TrtGraphConverter(precision_mode=FP16).convert() and reports how many
     TRTEngineOp subgraphs TF-TRT could actually build vs total nodes — i.e. how
     much of the model TF-TRT can accelerate — OR the exact build error.

Run INSIDE spot_graspnet (cwd=/workspace, PYTHONPATH=/workspace):
    python3 /tmp/nx_tftrt_probe.py
"""
import sys
import time
import collections

# Importing grasp_infer wires the contact_graspnet sys.path + VRAM guard order.
from applications.perception import grasp_infer as GI  # noqa: E402
import config_utils  # noqa: E402
from contact_grasp_estimator import GraspEstimator  # noqa: E402
import tensorflow.compat.v1 as tf  # noqa: E402

# Inference-relevant PointNet++ custom op types (the *Grad ops are training-only).
CUSTOM_OPS = {"FarthestPointSample", "GatherPoint", "GroupPoint", "ProbSample",
              "QueryBallPoint", "SelectionSort", "ThreeInterpolate", "ThreeNN"}

try:
    import tensorrt as trt
    print(f"TRT_PKG {trt.__version__}", flush=True)
except Exception as e:  # noqa: BLE001
    print(f"TRT_PKG_ERR {e!r}", flush=True)

try:
    from tensorflow.python.compiler.tensorrt import trt_convert as tftrt
    print("TF_TRT_BRIDGE import OK", flush=True)
except Exception as e:  # noqa: BLE001
    print(f"TF_TRT_BRIDGE_ERR {e!r}", flush=True)
    sys.exit(1)

CKPT = GI._DEFAULT_CHECKPOINT
cfg = config_utils.load_config(CKPT, batch_size=1, arg_configs=[])
ge = GraspEstimator(cfg)
ge.build_network()
tf_cfg = tf.ConfigProto()
tf_cfg.gpu_options.allow_growth = True
tf_cfg.allow_soft_placement = True
sess = tf.Session(config=tf_cfg)
saver = tf.train.Saver(save_relative_paths=True)
ge.load_weights(sess, saver, CKPT, mode="test")
print("LOADED", flush=True)

outs = []
for t in ge.inference_ops:
    try:
        outs.append(t.op.name)
    except Exception:  # noqa: BLE001
        pass
print(f"OUTPUT_NODES {outs}", flush=True)

gdef = sess.graph.as_graph_def()
cnt = collections.Counter(n.op for n in gdef.node)
custom_total = sum(c for op, c in cnt.items() if op in CUSTOM_OPS)
present_custom = {op: cnt[op] for op in sorted(CUSTOM_OPS) if cnt[op]}
print(f"GRAPH total_nodes={len(gdef.node)} distinct_op_types={len(cnt)}", flush=True)
print(f"CUSTOM_OP_COUNTS {present_custom}", flush=True)
print(f"CUSTOM_OPS_TOTAL {custom_total} of {len(gdef.node)} nodes "
      f"({100.0 * custom_total / max(1, len(gdef.node)):.1f}% non-TRT-convertible custom ops)", flush=True)
print(f"TOP_OP_TYPES {cnt.most_common(12)}", flush=True)

try:
    frozen = tf.graph_util.convert_variables_to_constants(sess, gdef, outs)
    print(f"FROZEN nodes={len(frozen.node)}", flush=True)
except Exception as e:  # noqa: BLE001
    print(f"FREEZE_FAILED {type(e).__name__}: {str(e)[:300]}", flush=True)
    sys.exit(0)

conv = None
for kwargs in (
    dict(input_graph_def=frozen, nodes_denylist=outs, precision_mode="FP16"),
    dict(input_graph_def=frozen, nodes_blacklist=outs, precision_mode="FP16"),
    dict(input_graph_def=frozen, nodes_denylist=outs, precision_mode="FP16", is_dynamic_op=True),
):
    try:
        conv = tftrt.TrtGraphConverter(**kwargs)
        print(f"TFTRT_CTOR_OK keys={sorted(kwargs)}", flush=True)
        break
    except TypeError as te:
        print(f"TFTRT_CTOR_TYPEERR {te}", flush=True)
if conv is None:
    print("TFTRT_CTOR_ALL_FAILED", flush=True)
    sys.exit(0)
try:
    t0 = time.time()
    trt_gdef = conv.convert()
    dt = time.time() - t0
    trt_cnt = collections.Counter(n.op for n in trt_gdef.node)
    engines = trt_cnt.get("TRTEngineOp", 0)
    remaining_custom = sum(trt_cnt[o] for o in CUSTOM_OPS)
    print(f"TFTRT_CONVERT_OK engines={engines} total_nodes={len(trt_gdef.node)} "
          f"remaining_custom_ops={remaining_custom} convert_s={dt:.1f}", flush=True)
    print(f"TFTRT_RESULT TRTEngineOp={engines} of {len(trt_gdef.node)} nodes "
          f"-> {100.0 * engines / max(1, len(trt_gdef.node)):.2f}% of graph is a TRT engine", flush=True)
except Exception as e:  # noqa: BLE001
    print(f"TFTRT_CONVERT_FAILED {type(e).__name__}: {str(e)[:400]}", flush=True)
