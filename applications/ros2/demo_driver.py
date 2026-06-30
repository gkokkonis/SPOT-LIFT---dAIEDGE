#!/usr/bin/env python3
"""Synthetic grasp-cycle driver for KPI runs.

Publishes a sequence of `BrainObservation` JSON messages on
`/spot/state/observation` that walks the FSM through the full demo
phase sequence (REACH → PRE_GRASP → DESCEND → GRASP → LIFT →
MOVE_OVER_BUCKET → DROP → SETTLE). The actual brain (running on the
Jetson or desktop) ticks, decides, and publishes responses on
/spot/cmd/decision exactly as it would under live Isaac.

Use this when you want repeatable KPI numbers without needing the
visual Isaac demo to be running. Same observation contract; same
brain code path.

Env vars:
    DRIVER_CYCLES         number of grasp cycles to drive (default: 10)
    DRIVER_RATE_HZ        publish rate per phase (default: 30)
    DRIVER_TRUE_MASS_KG   ground-truth cube mass for the synth obs
                          (default: 0.10)

Usage:
    python applications/ros2/demo_driver.py
"""

from __future__ import annotations

import json
import os
import signal
import sys
import time
from pathlib import Path


# (phase, n_steps_at_60Hz_reference) — same ratios as PHASE_DURATIONS
# in applications/spot_setup.py, scaled to a 15 s cycle target.
_CYCLE_STEPS = [
    ("REACH", 90),
    ("PRE_GRASP", 60),
    ("DESCEND", 90),
    ("GRASP", 90),
    ("LIFT", 300),
    ("MOVE_OVER_BUCKET", 90),
    ("DROP", 120),
    ("SETTLE", 60),
]


def _maybe_self_import_paths() -> None:
    here = Path(__file__).resolve()
    repo_root = here.parents[2]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))


def main() -> int:
    _maybe_self_import_paths()

    from applications.ros2._ros_env import prepare_ros_env
    prepare_ros_env()

    import rclpy
    from std_msgs.msg import String
    from applications.ros2 import OBS_TOPIC

    cycles = int(os.environ.get("DRIVER_CYCLES", "10"))
    rate_hz = float(os.environ.get("DRIVER_RATE_HZ", "30"))
    true_mass = float(os.environ.get("DRIVER_TRUE_MASS_KG", "0.10"))
    # Slip injection: at this cycle (0-indexed), once LIFT reaches the
    # given step the effective mass drops to 0 → torque collapses to
    # sensor noise → a Bayesian brain should detect via stability.
    # Set DRIVER_INJECT_SLIP_AT_CYCLE=-1 (default) to never inject.
    slip_at_cycle = int(os.environ.get("DRIVER_INJECT_SLIP_AT_CYCLE", "-1"))
    slip_at_lift_step = int(os.environ.get("DRIVER_SLIP_AT_LIFT_STEP", "120"))

    period = 1.0 / rate_hz
    g, L = 9.81, 0.55
    base_tau = true_mass * g * L

    if not rclpy.ok():
        rclpy.init()
    node = rclpy.create_node("spot_demo_driver")
    pub = node.create_publisher(String, OBS_TOPIC, 30)

    stop = {"flag": False}

    def _shutdown(signum, frame):
        node.get_logger().info("shutdown — stopping driver")
        stop["flag"] = True
    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    # Allow a moment for the brain + kpi_logger to subscribe.
    node.get_logger().info("driver waiting for subscribers...")
    deadline = time.time() + 4.0
    while time.time() < deadline:
        rclpy.spin_once(node, timeout_sec=0.1)
        if pub.get_subscription_count() >= 1:
            node.get_logger().info(
                f"discovered {pub.get_subscription_count()} subscriber(s)"
            )
            break

    node.get_logger().info(
        f"driving {cycles} cycle(s) at {rate_hz} Hz, true_mass={true_mass} kg"
    )
    import random
    rng = random.Random(7)

    t_start = time.time()
    for cycle_id in range(cycles):
        if stop["flag"]:
            break
        slip_armed_this_cycle = (cycle_id == slip_at_cycle)
        if slip_armed_this_cycle:
            node.get_logger().info(
                f"cycle {cycle_id+1}: SLIP INJECTION armed for LIFT step ≥ {slip_at_lift_step}"
            )
        for phase, n_steps in _CYCLE_STEPS:
            for step in range(n_steps):
                if stop["flag"]:
                    break
                # Synthetic noisy torque; matches LocalBrainIO.read()
                effective = true_mass if phase in ("LIFT", "MOVE_OVER_BUCKET") else 0.0
                # Slip injection: once LIFT reaches `slip_at_lift_step`,
                # effective mass goes to 0 → torque collapses to sensor noise.
                # Also tilt the gripper to amplify the 2D EKF signal.
                slip_fired = (
                    slip_armed_this_cycle
                    and phase in ("LIFT", "MOVE_OVER_BUCKET")
                    and step >= slip_at_lift_step
                )
                if slip_fired:
                    effective = 0.0
                tau = abs(effective * g * L + rng.gauss(0.0, 0.3))
                if slip_fired:
                    tilt = abs(0.5 + rng.gauss(0.0, 0.05))
                else:
                    tilt = abs(rng.gauss(0.0, 0.02)) if phase != "LIFT" else abs(rng.gauss(0.05, 0.02))
                msg = String()
                msg.data = json.dumps({
                    "phase": phase,
                    "step": step,
                    "cube_carry": phase in ("LIFT", "MOVE_OVER_BUCKET", "DROP"),
                    "tau_obs": tau,
                    "tilt_obs": tilt,
                    "mass_true": true_mass,
                })
                pub.publish(msg)
                rclpy.spin_once(node, timeout_sec=0.0)
                time.sleep(period)
        node.get_logger().info(f"cycle {cycle_id+1}/{cycles} done")

    elapsed = time.time() - t_start
    node.get_logger().info(f"driver done — {cycles} cycle(s) in {elapsed:.1f} s")

    # Brief idle so the kpi_logger sees the SETTLE end and closes the
    # final cycle row before we shut down.
    time.sleep(1.5)
    try:
        node.destroy_node()
        rclpy.shutdown()
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
