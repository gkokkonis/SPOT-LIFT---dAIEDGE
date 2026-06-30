#!/usr/bin/env python3
"""Brain process — runs the `Brain` decision layer over ROS 2.

Run on the desktop today for the loopback test, on the Jetson NX
later. The Brain code and the BrainIO contract are identical to the
in-process LocalBrainIO path — only the transport changes.

Usage (desktop loopback):
    # Terminal A — launch Isaac with the ROS bridge enabled:
    SPOT_BRAIN_TRANSPORT=ros ./scripts/start_isaac_sim_with_mcp.sh

    # Terminal B — launch the brain process:
    ./scripts/run_brain_node.sh
    # or:
    python applications/ros2/brain_node.py

The brain auto-resets its EKF whenever it sees the FSM step counter
drop back near zero in GRASP — that's the bridge's "fresh grasp"
signal without needing a separate /spot/cmd/reset topic.
"""

from __future__ import annotations

import os
import signal
import sys
from pathlib import Path


def _maybe_self_import_paths() -> None:
    """When invoked directly (`python applications/ros2/brain_node.py`)
    we need the repo root on `sys.path` so `applications.brain` resolves."""
    here = Path(__file__).resolve()
    repo_root = here.parents[2]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))


def main() -> int:
    _maybe_self_import_paths()

    from applications.ros2._ros_env import prepare_ros_env
    prepare_ros_env()

    import rclpy

    from applications.brain.io_ros import RosBrainIO

    # BRAIN_VARIANT=ekf (default) | naive
    # The naive variant skips the Bayesian filter entirely — used for the
    # ablation study (`docs/jetson_ekf_ablation.md`).
    variant = os.environ.get("BRAIN_VARIANT", "ekf").lower()
    if variant == "naive":
        from applications.brain.naive_brain import NaiveBrain
        brain = NaiveBrain()
    else:
        from applications.brain import Brain
        brain = Brain()

    if not rclpy.ok():
        rclpy.init()

    node = rclpy.create_node("spot_brain")
    io = RosBrainIO(node)
    brain.reset()
    node.get_logger().info(f"brain variant: {variant}")

    last_step = -1
    last_phase = "IDLE"

    def _on_shutdown(signum, frame):
        node.get_logger().info("shutdown signal received")
        rclpy.shutdown()
        sys.exit(0)

    signal.signal(signal.SIGINT, _on_shutdown)
    signal.signal(signal.SIGTERM, _on_shutdown)

    node.get_logger().info("spot_brain online — waiting for observations…")

    # 60 Hz spin matches the Isaac physics tick rate; brain's own
    # throttle (step%10) keeps EKF work cheap.
    rate_hz = float(os.environ.get("SPOT_BRAIN_RATE_HZ", "60"))
    period = 1.0 / rate_hz

    try:
        while rclpy.ok():
            # Drain pending observation callbacks before tick.
            rclpy.spin_once(node, timeout_sec=period)

            obs = io.read()
            # Auto-reset: each time the FSM enters GRASP (step rewinds to ~0
            # in the GRASP phase) the local path runs Brain.reset(). Mirror
            # that here so the EKF state matches across transports.
            if obs.phase == "GRASP" and last_phase != "GRASP":
                brain.reset()
                node.get_logger().info("brain reset on GRASP entry")
            last_phase = obs.phase
            last_step = obs.step

            decision = brain.tick(obs)
            io.apply(decision)
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
