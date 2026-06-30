"""Isaac-side ROS bridge.

Runs inside Isaac Sim's Python process. Each `_step_ekf` tick:
  1. snapshots SpotSetup state into a `BrainObservation` (via
     `LocalBrainIO.read`),
  2. publishes it as JSON on `/spot/state/observation`,
  3. drains pending ROS callbacks (`rclpy.spin_once(timeout=0)`),
  4. if a `BrainDecision` arrived since the last tick, applies it
     via `LocalBrainIO.apply` — same side effects as the local path.

The brain itself runs in a different Python process (today on the
same desktop for the loopback test, on the Jetson NX later).

Activation is opt-in via env: `SPOT_BRAIN_TRANSPORT=ros`. Default
(unset or anything else) leaves the local in-process brain path
untouched.
"""

from __future__ import annotations

import threading
from typing import Optional

from applications.brain.io import BrainDecision
from applications.brain.io_local import LocalBrainIO
from applications.brain.io_ros import decode_decision, encode_observation
from applications.ros2 import DEC_TOPIC, OBS_TOPIC, QOS_DEPTH


class IsaacBridge:
    """ROS 2 endpoint that hosts SpotSetup state on the desktop."""

    def __init__(self, setup, node_name: str = "spot_isaac_bridge") -> None:
        from applications.ros2._ros_env import prepare_ros_env
        prepare_ros_env()

        import rclpy
        from std_msgs.msg import String

        if not rclpy.ok():
            rclpy.init()
        self._rclpy = rclpy
        self._node = rclpy.create_node(node_name)
        self._setup = setup
        self._local_io = LocalBrainIO(setup)

        self._lock = threading.Lock()
        self._pending: Optional[BrainDecision] = None

        self._pub = self._node.create_publisher(String, OBS_TOPIC, QOS_DEPTH)
        self._sub = self._node.create_subscription(
            String, DEC_TOPIC, self._on_decision, QOS_DEPTH
        )

        setup._log("[ROS] IsaacBridge ready — publishing %s, subscribing %s"
                   % (OBS_TOPIC, DEC_TOPIC))

    # ------------------------------------------------------------------ #
    # Per-tick hook called from spot_setup._step_ekf
    # ------------------------------------------------------------------ #
    def tick(self) -> None:
        from std_msgs.msg import String

        obs = self._local_io.read()

        msg = String()
        msg.data = encode_observation(obs)
        self._pub.publish(msg)

        # Drain pending subscriber callbacks (non-blocking).
        self._rclpy.spin_once(self._node, timeout_sec=0.0)

        with self._lock:
            decision = self._pending
            self._pending = None
        if decision is not None:
            self._local_io.apply(decision)

    def shutdown(self) -> None:
        try:
            self._node.destroy_node()
            self._rclpy.shutdown()
        except Exception:
            pass

    # ------------------------------------------------------------------ #
    # Internal
    # ------------------------------------------------------------------ #
    def _on_decision(self, msg) -> None:
        try:
            decision = decode_decision(msg.data)
        except Exception as exc:
            self._node.get_logger().warn(f"bad decision payload: {exc!r}")
            return
        with self._lock:
            self._pending = decision
