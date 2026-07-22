#!/usr/bin/env python3
"""Spike A (TRT-plugin path, KPI 2.4/2.5): per-op device-time profile of
Contact-GraspNet on the Jetson NX.

Replaces the *inferred* "~93% custom ops" figure with a MEASURED per-op-type
breakdown: traces N warm inferences with TF RunMetadata FULL_TRACE and
aggregates GPU-stream + CPU time per op type, custom PointNet++ ops starred.

Run INSIDE the running ``spot_graspnet`` container (repo at /workspace):
    cd /workspace && PYTHONPATH=/workspace python3 /tmp/nx_op_profile.py [N=5]

Emits parseable lines:
    INFER <i> ms=..                      # traced-inference wall time
    GPU_TOTAL_MS_PER_INFER ..            # summed GPU kernel time / inference
    GPU_CUSTOM_SHARE pct=..              # THE go/no-go number
    GPU_OPTYPE[*] <type> ms=.. pct=..    # top op types (* = custom)
    CPU_* (same trio for CPU-side time)
    WALL mean_ms=..
"""
import collections
import sys
import time

import numpy as np

N = int(sys.argv[1]) if len(sys.argv) > 1 else 5

from applications.perception.grasp_infer import GraspInfer  # noqa: E402
import tensorflow.compat.v1 as tf  # noqa: E402

CUSTOM = {"FarthestPointSample", "GatherPoint", "GroupPoint", "ProbSample",
          "QueryBallPoint", "SelectionSort", "ThreeInterpolate", "ThreeNN"}


def synth_cloud(n=2048, edge=0.06):
    """Same generator as nx_fp16_probe.py so numbers stay comparable."""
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
print(f"LOAD_READY {time.time():.3f}", flush=True)

# op-name -> op-type map from the live graph (covers compute nodes; memcpy
# and stream bookkeeping entries fall back to the timeline label).
name2type = {op.name: op.type for op in gi.sess.graph.get_operations()}

orig_run = gi.sess.run
metas = []
capture = {"on": False}


def patched_run(fetches, feed_dict=None, options=None, run_metadata=None):
    if not capture["on"]:
        return orig_run(fetches, feed_dict=feed_dict)
    opts = tf.RunOptions(trace_level=tf.RunOptions.FULL_TRACE)
    md = tf.RunMetadata()
    out = orig_run(fetches, feed_dict=feed_dict, options=opts, run_metadata=md)
    metas.append(md)
    return out


gi.sess.run = patched_run

for _ in range(2):  # warm passes, untraced
    gi.infer_topk(cloud, k=5, min_score=0.1, nms_radius=0.02)

capture["on"] = True
wall = []
for i in range(N):
    t0 = time.time()
    gi.infer_topk(cloud, k=5, min_score=0.1, nms_radius=0.02)
    wall.append((time.time() - t0) * 1000.0)
    print(f"INFER {i} ms={wall[-1]:.1f}", flush=True)
capture["on"] = False
gi.sess.run = orig_run

# Aggregate device time per op type. Prefer the GPU "stream:all" view (true
# kernel time); fall back to the plain GPU device if a build lacks it.
by_dev = collections.defaultdict(collections.Counter)
samples = []
for md in metas:
    for dev in md.step_stats.dev_stats:
        for ns in dev.node_stats:
            # GPU-tracer stream entries are "op_name:OpType#id=N" — strip the
            # annotation to resolve against the graph; plain entries resolve
            # directly; last resort parses the timeline label.
            base = ns.node_name.split(":", 1)[0].split("#", 1)[0]
            t = name2type.get(ns.node_name) or name2type.get(base)
            if t is None:
                tl = ns.timeline_label or ""
                t = tl.split("=", 1)[1].strip().split("(", 1)[0].strip() if "=" in tl else "_untyped"
            if "stream:all" in dev.device and len(samples) < 12 and t == "_untyped":
                samples.append((ns.node_name[:110], (ns.timeline_label or "")[:110]))
            by_dev[dev.device][t] += ns.op_end_rel_micros - ns.op_start_rel_micros
for nn, tl in samples:
    print(f"RAW_STREAM_SAMPLE name={nn!r} label={tl!r}", flush=True)

gpu_stream = [d for d in by_dev if "stream:all" in d]
# The op-launch view carries proper graph node names (stream:all kernel
# entries are mangled and don't resolve to op types) — use it for the split.
gpu_plain = [d for d in by_dev if "GPU" in d and "stream" not in d
             and "memcpy" not in d and "sync" not in d]
cpu_devs = [d for d in by_dev if "CPU" in d]

stream_ctr = collections.Counter()
for d in gpu_stream:
    stream_ctr.update(by_dev[d])
launch_ctr = collections.Counter()
for d in gpu_plain:
    launch_ctr.update(by_dev[d])
cpu_ctr = collections.Counter()
for d in cpu_devs:
    cpu_ctr.update(by_dev[d])
print(f"DEVICES gpu_stream={gpu_stream} gpu_plain={gpu_plain} cpu={cpu_devs}", flush=True)


def report(tag, ctr):
    tot = sum(ctr.values())
    if not tot:
        print(f"{tag} EMPTY", flush=True)
        return
    cust = sum(v for k, v in ctr.items() if k in CUSTOM)
    print(f"{tag}_TOTAL_MS_PER_INFER {tot / 1000.0 / N:.1f}", flush=True)
    print(f"{tag}_CUSTOM_SHARE pct={100.0 * cust / tot:.1f}", flush=True)
    for k, v in ctr.most_common(22):
        star = "*" if k in CUSTOM else " "
        print(f"{tag}_OPTYPE{star} {k} ms={v / 1000.0 / N:.2f} pct={100.0 * v / tot:.1f}", flush=True)


report("GPU_STREAM", stream_ctr)  # true kernel time — the authoritative split
report("GPU_LAUNCH", launch_ctr)  # executor op view (enqueue spans)
report("CPU", cpu_ctr)
print(f"WALL mean_ms={sum(wall) / len(wall):.1f} n={N}", flush=True)
