#!/usr/bin/env python3
"""Convert a frozen Contact-GraspNet GraphDef to ONNX for the TensorRT
custom-plugin path (KPI 2.4/2.5).

- The 6 PointNet++ custom ops pass through as custom-domain nodes (op type
  preserved — the TRT ONNX parser's plugin fallback matches on op type).
- ``Cross`` (unsupported by ONNX) is decomposed here:
  a x b = a[yzx]*b[zxy] - a[zxy]*b[yzx]  (Gather/Mul/Sub).
- Ends with a census: op counts, custom-node attributes (npoint/radius/
  nsample must survive for the plugins), and any leftover If nodes.

    PYTHONPATH=$PWD .cgn_venv/bin/python tools/cgn_export_onnx.py \
        logs/trt_spike/cgn_frozen_20000.pb logs/trt_spike/cgn_20000.onnx
"""
import collections
import os
import sys

import numpy as np

PB = sys.argv[1]
OUT = sys.argv[2]

# Custom-op .so must be registered before import_graph_def (shape functions).
SO_DIR = "applications/perception/contact_graspnet/pointnet2/tf_ops"
import tensorflow.compat.v1 as tf  # noqa: E402

for so in ("sampling/tf_sampling_so.so", "grouping/tf_grouping_so.so",
           "3d_interpolation/tf_interpolate_so.so"):
    tf.load_op_library(os.path.join(SO_DIR, so))

import tf2onnx  # noqa: E402
from tf2onnx import optimizer, tfonnx, utils  # noqa: E402
from tf2onnx.handler import tf_op  # noqa: E402

CUSTOM_OPS = ["FarthestPointSample", "GatherPoint", "GroupPoint",
              "QueryBallPoint", "ThreeNN", "ThreeInterpolate"]
DOMAIN = "spot.pointnet2"

INPUTS = ["Placeholder:0"]
OUTPUTS = ["concat_2:0", "Sigmoid:0", "layer1/GatherPoint:0", "GatherNd:0"]


@tf_op("Cross")
class Cross:
    """tf.linalg.cross -> Gather/Mul/Sub decomposition (last axis = 3)."""

    @classmethod
    def version_13(cls, ctx, node, **kwargs):
        a, b = node.input[0], node.input[1]
        out = node.output[0]
        shapes = node.output_shapes
        dtypes = node.output_dtypes
        name = node.name
        ctx.remove_node(name)
        p1 = ctx.make_const(utils.make_name(name + "_yzx"),
                            np.array([1, 2, 0], dtype=np.int64))
        p2 = ctx.make_const(utils.make_name(name + "_zxy"),
                            np.array([2, 0, 1], dtype=np.int64))
        a1 = ctx.make_node("Gather", [a, p1.output[0]], attr={"axis": -1})
        b2 = ctx.make_node("Gather", [b, p2.output[0]], attr={"axis": -1})
        a2 = ctx.make_node("Gather", [a, p2.output[0]], attr={"axis": -1})
        b1 = ctx.make_node("Gather", [b, p1.output[0]], attr={"axis": -1})
        m1 = ctx.make_node("Mul", [a1.output[0], b2.output[0]])
        m2 = ctx.make_node("Mul", [a2.output[0], b1.output[0]])
        ctx.make_node("Sub", [m1.output[0], m2.output[0]], outputs=[out],
                      name=name, shapes=shapes, dtypes=dtypes)


def passthrough(ctx, node, name, args):
    node.domain = DOMAIN
    return node


custom_handlers = {op: (passthrough, []) for op in CUSTOM_OPS}

gd = tf.GraphDef()
with open(PB, "rb") as f:
    gd.ParseFromString(f.read())
with tf.Graph().as_default() as tf_graph:
    tf.import_graph_def(gd, name="")

g = tfonnx.process_tf_graph(tf_graph, opset=13, input_names=INPUTS,
                            output_names=OUTPUTS,
                            custom_op_handlers=custom_handlers,
                            extra_opset=[utils.make_opsetid(DOMAIN, 1)])
g = optimizer.optimize_graph(g)
model = g.make_model("contact_graspnet")


def inline_const_ifs(model):
    """Fold If nodes whose cond is a constant initializer (the dp1*/cond
    dropout conditionals — tf.cond doesn't build-time-fold even with a
    constant pred). Branch subgraphs capture outer tensors by name, so a
    single-Identity branch folds to a pure rename; general branches splice."""
    from onnx import helper, numpy_helper
    gr = model.graph
    init = {i.name: numpy_helper.to_array(i) for i in gr.initializer}
    remap, keep, folded = {}, [], 0
    for n in gr.node:
        if n.op_type == "If" and n.input[0] in init and init[n.input[0]].size == 1:
            cond = bool(init[n.input[0]].flat[0])
            branch = next(helper.get_attribute_value(a) for a in n.attribute
                          if a.name == ("then_branch" if cond else "else_branch"))
            if len(branch.node) == 1 and branch.node[0].op_type == "Identity":
                src = branch.node[0].input[0]          # outer-scope tensor
                for if_out in n.output:
                    remap[if_out] = src
            else:
                keep.extend(branch.node)
                for if_out, br_out in zip(n.output, [o.name for o in branch.output]):
                    remap[if_out] = br_out
            folded += 1
        else:
            keep.append(n)
    for n in keep:
        n.input[:] = [remap.get(x, x) for x in n.input]
    del gr.node[:]
    gr.node.extend(keep)
    print(f"IF_FOLDED {folded}", flush=True)
    return model


model = inline_const_ifs(model)


def rename_io(model):
    """Colon-free IO names (trtexec --loadInputs splits on ':'). Global
    remap: producer outputs, every consumer ref, and graph IO entries."""
    remap = {
        "Placeholder:0": "points",
        "concat_2:0": "grasp_preds",       # (1, npoint, 4, 4) 6-DoF grasps
        "Sigmoid:0": "scores",             # (1, npoint, 1) contact scores
        "layer1/GatherPoint:0": "pred_points",  # (1, npoint, 3)
        "GatherNd:0": "offset_bins",       # (1, npoint) gripper offsets
    }
    gr = model.graph
    for n in gr.node:
        n.input[:] = [remap.get(x, x) for x in n.input]
        n.output[:] = [remap.get(x, x) for x in n.output]
    for io in list(gr.input) + list(gr.output):
        if io.name in remap:
            io.name = remap[io.name]
    print(f"IO_RENAMED {list(remap.values())}", flush=True)
    return model


model = rename_io(model)
utils.save_protobuf(OUT, model)
print(f"WROTE {OUT} bytes={os.path.getsize(OUT)}", flush=True)

# ---- census ---------------------------------------------------------------
import onnx  # noqa: E402

m = onnx.load(OUT)
cnt = collections.Counter(n.op_type for n in m.graph.node)
print(f"ONNX_CENSUS distinct={len(cnt)} {cnt.most_common(40)}", flush=True)
custom_total = sum(cnt[o] for o in CUSTOM_OPS)
print(f"ONNX_CUSTOM total={custom_total} "
      f"{ {o: cnt[o] for o in CUSTOM_OPS if cnt[o]} }", flush=True)

seen_attr = set()
for n in m.graph.node:
    if n.op_type in CUSTOM_OPS and n.op_type not in seen_attr:
        seen_attr.add(n.op_type)
        attrs = {a.name: onnx.helper.get_attribute_value(a) for a in n.attribute}
        print(f"ONNX_CUSTOM_ATTRS {n.op_type} domain={n.domain!r} attrs={attrs}",
              flush=True)

ifs = [n for n in m.graph.node if n.op_type == "If"]
print(f"ONNX_IF_NODES {len(ifs)} {[n.name for n in ifs]}", flush=True)
for n in m.graph.node:
    if n.op_type == "Cross":
        print("ONNX_CROSS_LEFTOVER — decomposition did not fire!", flush=True)

ins = [(i.name, [d.dim_value or d.dim_param for d in i.type.tensor_type.shape.dim])
       for i in m.graph.input]
outs = [(o.name, [d.dim_value or d.dim_param for d in o.type.tensor_type.shape.dim])
        for o in m.graph.output]
print(f"ONNX_IO inputs={ins} outputs={outs}", flush=True)
