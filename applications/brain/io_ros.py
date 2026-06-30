"""RosBrainIO — adapter that talks to the world over ROS 2 topics.

Mirror image of `LocalBrainIO`: instead of touching SpotSetup
attributes directly, it publishes BrainDecision JSON to a command
topic and reads BrainObservation JSON from a state topic.

Used by `applications/ros2/brain_node.py` (the separate process that
hosts the FSM brain — runs on the desktop today for the loopback
test, on the Jetson NX later).

Wire format is `std_msgs/String` with a JSON body. Stock-message-only
keeps the contract upgrade-safe — when we later promote to typed
messages, only this file changes; the `Brain` class doesn't move.
"""

from __future__ import annotations

import json
import threading
from dataclasses import asdict
from typing import Optional

from applications.brain.io import BrainDecision, BrainObservation
from applications.ros2 import DEC_TOPIC, OBS_TOPIC, QOS_DEPTH


class RosBrainIO:
    """Brain-side ROS adapter (the brain reads obs, applies decisions)."""

    def __init__(self, node) -> None:
        """Construct on top of an existing rclpy node so caller controls
        the spin loop. Use `make_default()` for a self-contained instance."""
        from std_msgs.msg import String  # local — rclpy must be ready first

        self._node = node
        self._lock = threading.Lock()
        self._latest_obs: Optional[BrainObservation] = None

        self._pub = node.create_publisher(String, DEC_TOPIC, QOS_DEPTH)
        self._sub = node.create_subscription(
            String, OBS_TOPIC, self._on_obs, QOS_DEPTH
        )

    @classmethod
    def make_default(cls, node_name: str = "spot_brain") -> "RosBrainIO":
        """Convenience: initialise rclpy + spin on a default node."""
        import rclpy

        if not rclpy.ok():
            rclpy.init()
        node = rclpy.create_node(node_name)
        return cls(node)

    # ------------------------------------------------------------------ #
    # BrainIO Protocol
    # ------------------------------------------------------------------ #
    def read(self) -> BrainObservation:
        """Return the most recent observation. Returns an IDLE-shaped
        observation if no message has been received yet (so the Brain
        cleanly no-ops via its phase gate)."""
        with self._lock:
            if self._latest_obs is None:
                return BrainObservation(
                    phase="IDLE", step=0, cube_carry=False,
                    tau_obs=0.0, tilt_obs=0.0, mass_true=0.0,
                )
            return self._latest_obs

    def apply(self, decision: BrainDecision) -> None:
        from std_msgs.msg import String

        msg = String()
        msg.data = json.dumps({
            "abort": decision.abort,
            "regrasp": decision.regrasp,
            "ekf_state": list(decision.ekf_state) if decision.ekf_state else None,
            "log_messages": list(decision.log_messages),
        })
        self._pub.publish(msg)

    # ------------------------------------------------------------------ #
    # Internal
    # ------------------------------------------------------------------ #
    def _on_obs(self, msg) -> None:
        try:
            d = json.loads(msg.data)
            obs = BrainObservation(
                phase=str(d["phase"]),
                step=int(d["step"]),
                cube_carry=bool(d["cube_carry"]),
                tau_obs=float(d["tau_obs"]),
                tilt_obs=float(d["tilt_obs"]),
                mass_true=float(d["mass_true"]),
            )
        except Exception as exc:
            self._node.get_logger().warn(f"bad obs payload: {exc!r}")
            return
        with self._lock:
            self._latest_obs = obs


def encode_observation(obs: BrainObservation) -> str:
    """Helper used by the Isaac-side bridge — same JSON shape as `_on_obs`."""
    return json.dumps(asdict(obs))


def decode_decision(payload: str) -> BrainDecision:
    """Helper used by the Isaac-side bridge to turn a /spot/cmd/decision
    payload back into a BrainDecision."""
    d = json.loads(payload)
    return BrainDecision(
        abort=d.get("abort"),
        regrasp=d.get("regrasp"),
        ekf_state=tuple(d["ekf_state"]) if d.get("ekf_state") else None,
        log_messages=list(d.get("log_messages") or []),
    )
