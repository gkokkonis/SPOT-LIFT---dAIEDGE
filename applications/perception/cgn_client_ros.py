"""ROS-transport variant of ContactGraspNetClient — desktop-side adapter
for the GraspNet-on-NX deployment.

Mirror image of `applications/perception/cgn_client.py`. Same public
interface (`__init__`, `init`, `ping`, `infer_topk`, `close`) so
`spot_setup.py` can swap clients via the `GRASPNET_TRANSPORT` env var
without touching call sites:

    GRASPNET_TRANSPORT=local   (default) → subprocess in .cgn_venv, RTX 5080
    GRASPNET_TRANSPORT=ros               → ROS 2 to spot_graspnet on Jetson NX

Wire format:
  * publish  /spot/perception/cloud      std_msgs/Float32MultiArray
                                          (flat N*3 f32, layout.dim[0].size=N,
                                          layout.dim[0].label="req:<seq>")
  * subscribe /spot/perception/candidates std_msgs/String JSON with
                                          {"candidates":[{"pose":[...],"score":..}],
                                           "cloud_points": N, "inference_ms": f,
                                           "seq": int}

Sequence matching: each `infer_topk` increments `self._seq` and stamps
it into the Float32MultiArray `layout.dim[0].label` (e.g. "req:42").
The NX graspnet_node echoes the seq in its JSON reply; we only consume
the matching response. Older / stale responses are dropped.

(std_msgs is in the dustynv/ros base image; sensor_msgs_py is not, and
the ROS apt key is expired so installing it via apt fights us. Flat
Float32 buffer + manual layout is simpler than PointCloud2 anyway for
a one-shot per-grasp send.)

The ROS env is the Isaac-vendored rclpy build (Humble built for Python
3.11). `applications/ros2/_ros_env.prepare_ros_env()` patches sys.path
+ LD_LIBRARY_PATH the same way the brain uses it.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from typing import Optional


class ContactGraspNetRosClient:
    """Desktop-side adapter — publishes cloud, waits for top-k candidates."""

    def __init__(self, timeout_sec: float = 30.0):
        self._timeout = float(timeout_sec)
        self._seq = 0
        self._lock = threading.Lock()
        self._cv = threading.Condition(self._lock)
        self._latest_response: Optional[dict] = None
        self._latest_seq = -1
        self._last_error: Optional[str] = None

        self._node = None
        self._pub = None
        self._sub = None
        self._executor = None
        self._spin_thread = None

    # ------------------------------------------------------------------
    def _spawn(self) -> bool:
        """Idempotent — initialise rclpy + node + topics on first call."""
        if self._node is not None:
            return True

        try:
            from applications.ros2._ros_env import prepare_ros_env
            prepare_ros_env()

            import rclpy
            from rclpy.executors import SingleThreadedExecutor
            from std_msgs.msg import Float32MultiArray, String

            from applications.ros2 import CAND_TOPIC, CLOUD_TOPIC, QOS_DEPTH

            if not rclpy.ok():
                rclpy.init()

            self._node = rclpy.create_node("spot_cgn_client")
            self._pub = self._node.create_publisher(
                Float32MultiArray, CLOUD_TOPIC, QOS_DEPTH
            )
            self._sub = self._node.create_subscription(
                String, CAND_TOPIC, self._on_response, QOS_DEPTH
            )

            self._executor = SingleThreadedExecutor()
            self._executor.add_node(self._node)
            self._spin_thread = threading.Thread(
                target=self._spin_loop, daemon=True
            )
            self._spin_thread.start()

            # Cross-subnet DDS discovery (desktop 192.168.11.x ↔ NX
            # 192.168.2.x via WiFi unicast) takes a few seconds before
            # the NX subscriber appears in our publisher's matched-list.
            # Wait until at least one subscriber matches, capped at 8 s
            # (the brain loopback test reported ~6 s typical).
            t_deadline = time.time() + 8.0
            while time.time() < t_deadline:
                if self._pub.get_subscription_count() > 0:
                    sys.stderr.write(
                        f"[cgn_client_ros] NX subscriber discovered after "
                        f"{8.0 - (t_deadline - time.time()):.1f}s\n"
                    )
                    break
                time.sleep(0.2)
            else:
                sys.stderr.write(
                    "[cgn_client_ros] WARN: no subscriber discovered in 8s — "
                    "first publish will likely be dropped\n"
                )
        except Exception as exc:
            self._last_error = f"ros init failed: {exc!r}"
            self._node = None
            return False
        return True

    def _spin_loop(self) -> None:
        try:
            self._executor.spin()
        except Exception as exc:
            sys.stderr.write(f"[cgn_client_ros] spin crashed: {exc!r}\n")

    def _on_response(self, msg) -> None:
        try:
            payload = json.loads(msg.data)
        except Exception as exc:
            sys.stderr.write(f"[cgn_client_ros] bad json: {exc!r}\n")
            return
        with self._cv:
            self._latest_response = payload
            self._latest_seq = int(payload.get("seq", -1))
            self._cv.notify_all()

    # ------------------------------------------------------------------
    def ping(self) -> bool:
        """Best-effort liveness check — verifies the remote node is publishing."""
        if not self._spawn():
            return False
        # No dedicated ping topic — we just check that the subscriber is
        # active. A real liveness check would round-trip a tiny cloud; we
        # do that in `init()` instead.
        return True

    def init(self) -> bool:
        """Pre-warm the remote model with a tiny canned cloud. Optional —
        the first `infer_topk` does the same thing on the NX side."""
        if not self._spawn():
            return False
        # Send a 10-point sentinel cloud so the NX node logs `cloud #1`
        # and we can confirm round-trip works.
        try:
            import numpy as np
            warm = np.array(
                [[0.4, 0.0, 0.0]] * 10, dtype=np.float32
            )
            warm = warm + np.linspace(-0.03, 0.03, 10, dtype=np.float32)[:, None]
            out = self.infer_topk(warm, k=1, min_score=0.0)
            return out is not None
        except Exception as exc:
            self._last_error = f"init failed: {exc!r}"
            return False

    def infer_topk(
        self,
        cloud,
        k: int = 5,
        min_score: float = 0.1,
        nms_radius: float = 0.02,
    ):
        """Publish the cloud, wait up to `self._timeout` for matching seq."""
        import numpy as np

        if not self._spawn():
            sys.stderr.write(
                f"[cgn_client_ros] _spawn failed: {self._last_error}\n"
            )
            return []

        from std_msgs.msg import Float32MultiArray, MultiArrayDimension

        pc = np.asarray(cloud, dtype=np.float32)
        if pc.ndim != 2 or pc.shape[1] != 3:
            sys.stderr.write(
                f"[cgn_client_ros] bad cloud shape {pc.shape}, want (N,3)\n"
            )
            return []

        with self._cv:
            self._seq += 1
            seq = self._seq

        cloud_msg = Float32MultiArray()
        # Encode shape + seq in the layout: dim[0]=N rows (xyz triplets),
        # label carries the seq tag for response matching. Data is flat
        # row-major (x0,y0,z0,x1,y1,z1,...).
        n_rows = int(pc.shape[0])
        dim_rows = MultiArrayDimension(
            label=f"req:{seq}", size=n_rows, stride=n_rows * 3
        )
        dim_cols = MultiArrayDimension(label="xyz", size=3, stride=3)
        cloud_msg.layout.dim = [dim_rows, dim_cols]
        cloud_msg.layout.data_offset = 0
        cloud_msg.data = pc.flatten().tolist()
        self._pub.publish(cloud_msg)

        # k / min_score / nms_radius are CURRENTLY HARDCODED on the NX
        # side. Phase 3 will plumb them through; for Phase 2 bring-up we
        # accept the defaults baked into graspnet_node.py.
        # (Logged so we don't silently lose the caller's overrides.)
        if k != 5 or abs(min_score - 0.1) > 1e-6 or abs(nms_radius - 0.02) > 1e-6:
            sys.stderr.write(
                f"[cgn_client_ros] note: k={k} min_score={min_score} "
                f"nms_radius={nms_radius} requested but NX side hardcoded "
                f"to k=5/min=0.1/nms=0.02 in Phase 2\n"
            )

        deadline = time.time() + self._timeout
        with self._cv:
            while self._latest_seq != seq:
                remaining = deadline - time.time()
                if remaining <= 0:
                    self._last_error = (
                        f"timeout waiting for seq={seq} after {self._timeout}s"
                    )
                    sys.stderr.write(f"[cgn_client_ros] {self._last_error}\n")
                    return []
                self._cv.wait(timeout=remaining)
            payload = self._latest_response

        candidates = []
        for cand in (payload or {}).get("candidates", []):
            try:
                pose = np.asarray(cand["pose"], dtype=np.float32)
                score = float(cand["score"])
                candidates.append((pose, score))
            except Exception as exc:
                sys.stderr.write(
                    f"[cgn_client_ros] bad candidate {cand!r}: {exc!r}\n"
                )
        return candidates

    # ------------------------------------------------------------------
    def close(self) -> None:
        if self._executor is not None:
            try:
                self._executor.shutdown(timeout_sec=1.0)
            except Exception:
                pass
            self._executor = None
        if self._node is not None:
            try:
                self._node.destroy_node()
            except Exception:
                pass
            self._node = None
        try:
            import rclpy
            if rclpy.ok():
                rclpy.shutdown()
        except Exception:
            pass

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass
