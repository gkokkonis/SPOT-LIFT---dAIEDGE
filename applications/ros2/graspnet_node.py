#!/usr/bin/env python3
"""Contact-GraspNet ROS 2 node — runs on the Jetson NX.

Subscribes to /spot/perception/cloud (sensor_msgs/PointCloud2 from the
desktop's Isaac Sim raycast), runs `GraspInfer.infer_topk`, publishes
JSON over /spot/perception/candidates (std_msgs/String).

Sized for ONE-SHOT-per-grasp use, not streaming. The Isaac side
publishes a cloud only when it's about to enter REACH; the node
responds with top-k candidates ranked by Contact-GraspNet confidence;
the desktop then drives IK as before. No throttling needed on the
subscribe side.

Pre-warms the model at startup (~10-30 s on Xavier NX cold start),
then each inference is the steady-state per-grasp cost.

Run via the spot_graspnet container ENTRYPOINT (see
`docker/Dockerfile.nx_graspnet`). Logs go to docker stdout/stderr.

Environment knobs (all optional, default off):
    GRASPNET_FP16=1   mixed-precision graph rewrite — same flag as the
                      desktop CGN server; meaningful gain only on
                      Tensor-Core GPUs (Xavier NX has none, kept for
                      A/B with the desktop bench tooling).
    GRASPNET_XLA=1    session-level XLA JIT — same caveat as desktop;
                      may help on Xavier NX since it's a different
                      compiler chain than the broken Blackwell ptxas.
"""

from __future__ import annotations

import json
import os
import signal
import sys
import time
from pathlib import Path

import numpy as np


def _maybe_self_import_paths() -> None:
    here = Path(__file__).resolve()
    repo_root = here.parents[2]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))


def main() -> int:
    _maybe_self_import_paths()

    # `prepare_ros_env` is an Isaac-vendored-ROS workaround that
    # gracefully no-ops when the Isaac dir doesn't exist (which it
    # doesn't on the Jetson container — system ROS Humble takes over).
    from applications.ros2._ros_env import prepare_ros_env
    prepare_ros_env()

    import rclpy
    from std_msgs.msg import Float32MultiArray, String

    from applications.ros2 import CAND_TOPIC, CLOUD_TOPIC, QOS_DEPTH

    # Pre-warm GraspInfer BEFORE rclpy spin, otherwise the first cloud
    # message would sit in the queue while TF loads (~10-30 s on NX).
    print("[graspnet_node] pre-warming GraspInfer …", flush=True)
    t_load = time.perf_counter()
    from applications.perception.grasp_infer import GraspInfer
    gi = GraspInfer()
    print(
        f"[graspnet_node] GraspInfer load took {time.perf_counter() - t_load:.1f}s",
        flush=True,
    )

    if gi.grasp_estimator is None or gi.sess is None:
        print(
            "[graspnet_node] FATAL: GraspInfer failed to initialise. "
            "Check that the PointNet2 .so files compiled for aarch64 "
            "(see scripts/nx_compile_pointnet2_ops.sh).",
            file=sys.stderr,
            flush=True,
        )
        return 1

    if not rclpy.ok():
        rclpy.init()

    node = rclpy.create_node("spot_graspnet")
    pub = node.create_publisher(String, CAND_TOPIC, QOS_DEPTH)
    inference_count = [0]

    def on_cloud(msg) -> None:
        inference_count[0] += 1
        i = inference_count[0]

        # Wire format: Float32MultiArray with a flat (N*3,) float buffer.
        # The MultiArrayLayout `dim[0].size = N` carries the row count;
        # `dim[0].label` carries the request seq ("req:<n>") that the
        # desktop client uses to match its response. Stick to std_msgs to
        # avoid the sensor_msgs_py / sensor_msgs apt fight on the
        # dustynv image.
        req_seq = -1
        try:
            buf = np.asarray(msg.data, dtype=np.float32)
            if msg.layout.dim and msg.layout.dim[0].size > 0:
                n = int(msg.layout.dim[0].size)
                label = str(msg.layout.dim[0].label or "")
                if label.startswith("req:"):
                    try:
                        req_seq = int(label[4:])
                    except ValueError:
                        req_seq = -1
            else:
                n = buf.size // 3
            cloud = buf.reshape(n, 3).astype(np.float32)
        except Exception as exc:
            node.get_logger().error(
                f"cloud #{i}: parse failed — {type(exc).__name__}: {exc}"
            )
            return

        if cloud.ndim != 2 or cloud.shape[1] != 3:
            node.get_logger().error(
                f"cloud #{i}: bad shape {cloud.shape}, expected (N, 3)"
            )
            return
        if cloud.shape[0] == 0:
            node.get_logger().warn(f"cloud #{i}: empty cloud — skipping")
            return

        t0 = time.perf_counter()
        kept = gi.infer_topk(cloud, k=5, min_score=0.1, nms_radius=0.02)
        dt_ms = (time.perf_counter() - t0) * 1000.0

        out = String()
        # Echo the REQUEST seq (from the layout label) so the desktop
        # client can match its pending wait. Keep `local_idx` as
        # diagnostic info but the matched key is `seq`.
        out.data = json.dumps({
            "candidates": [
                {"pose": [float(x) for x in pose], "score": float(score)}
                for pose, score in kept
            ],
            "cloud_points": int(cloud.shape[0]),
            "inference_ms": round(dt_ms, 2),
            "seq": int(req_seq),
            "local_idx": int(i),
        })
        pub.publish(out)
        node.get_logger().info(
            f"cloud #{i}: {cloud.shape[0]} pts → {len(kept)} candidates "
            f"({dt_ms:.0f} ms)"
        )

    sub = node.create_subscription(Float32MultiArray, CLOUD_TOPIC, on_cloud, QOS_DEPTH)
    _ = sub  # avoid unused-warning; the subscription is held by rclpy

    def _on_shutdown(signum, frame):
        node.get_logger().info(f"shutdown signal {signum} received")
        rclpy.shutdown()
        sys.exit(0)

    signal.signal(signal.SIGINT, _on_shutdown)
    signal.signal(signal.SIGTERM, _on_shutdown)

    node.get_logger().info(
        f"spot_graspnet online — sub {CLOUD_TOPIC}, pub {CAND_TOPIC}"
    )

    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
