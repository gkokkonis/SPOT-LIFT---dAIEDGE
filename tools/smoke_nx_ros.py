#!/usr/bin/env python3
"""Standalone smoke test for brain-on-NX + graspnet-on-NX over ROS 2.

Runs from the desktop, talks to the spot_brain and spot_graspnet
containers running on the Jetson NX. No Isaac Sim needed. Verifies
both halves of the cross-machine ROS pipeline before we touch
spot_setup.py for the real B-press.

Two checks, both with 30 s timeout:

  1. graspnet  — calls `make_graspnet_client()` with
                 GRASPNET_TRANSPORT=ros (forced inside this script),
                 sends a 2048-point synthetic cube cloud, awaits
                 top-k candidates back from the NX. Reports
                 round-trip latency.

  2. brain     — publishes a synthetic LIFT-phase BrainObservation
                 to /spot/state/observation, awaits a BrainDecision
                 on /spot/cmd/decision. Reports round-trip latency
                 + the mass / stability the EKF returned.

Launch via the wrapper that loads Isaac-vendored rclpy:
    bash scripts/smoke_nx_ros.sh
"""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

import numpy as np


REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))


# ====================================================================
# CHECK 1 — graspnet via the ROS client we just wrote
# ====================================================================
def check_graspnet(timeout_s: float = 30.0) -> bool:
    print("\n────── CHECK 1: graspnet (NX) via cgn_client_ros ──────")
    # Force ROS transport regardless of caller's env.
    os.environ["GRASPNET_TRANSPORT"] = "ros"

    from applications.perception import make_graspnet_client
    client = make_graspnet_client(timeout_sec=timeout_s)

    # Synthetic cube cloud — same shape as bench_cgn_optim's
    rng = np.random.default_rng(42)
    cloud = (
        rng.normal(size=(2048, 3), scale=0.02).astype(np.float32)
        + np.array([0.4, 0.0, 0.0], dtype=np.float32)
    )

    print(f"  cloud: {cloud.shape}, mean=({cloud[:,0].mean():.2f},"
          f"{cloud[:,1].mean():.2f},{cloud[:,2].mean():.2f})")
    print(f"  publishing → /spot/perception/cloud, waiting up to {timeout_s:.0f}s …")

    t0 = time.perf_counter()
    candidates = client.infer_topk(cloud, k=5, min_score=0.05, nms_radius=0.02)
    dt = time.perf_counter() - t0

    if not candidates:
        print(f"  ✗ FAIL — got 0 candidates after {dt*1000:.0f} ms")
        client.close()
        return False

    print(f"  ✓ PASS — {len(candidates)} candidates in {dt*1000:.0f} ms")
    for pose, score in candidates[:3]:
        print(f"      pose=({pose[0]:.3f},{pose[1]:.3f},{pose[2]:.3f}) score={score:.3f}")
    client.close()
    return True


# ====================================================================
# CHECK 2 — brain via ROS pub/sub (skip if already covered by ablation)
# ====================================================================
def check_brain(timeout_s: float = 20.0) -> bool:
    print("\n────── CHECK 2: brain (NX) via /spot/state/observation ──────")
    import rclpy
    from std_msgs.msg import String

    from applications.brain.io import BrainObservation
    from applications.brain.io_ros import encode_observation, decode_decision
    from applications.ros2 import DEC_TOPIC, OBS_TOPIC, QOS_DEPTH

    if not rclpy.ok():
        rclpy.init()

    node = rclpy.create_node("spot_smoke_brain")
    obs_pub = node.create_publisher(String, OBS_TOPIC, QOS_DEPTH)

    received = []
    lock = threading.Lock()

    def on_decision(msg) -> None:
        try:
            dec = decode_decision(msg.data)
        except Exception as exc:
            node.get_logger().warn(f"bad decision: {exc!r}")
            return
        with lock:
            received.append((time.perf_counter(), dec))

    node.create_subscription(String, DEC_TOPIC, on_decision, QOS_DEPTH)

    # Spin in a thread so messages flow while we publish.
    from rclpy.executors import SingleThreadedExecutor
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    spin_thread = threading.Thread(target=executor.spin, daemon=True)
    spin_thread.start()

    # Wait for cross-subnet discovery (the loopback test reported ~6 s).
    time.sleep(3.0)

    # Synthetic LIFT observation — 0.1 kg cube, light tilt.
    obs = BrainObservation(
        phase="LIFT", step=110, cube_carry=True,
        tau_obs=0.55, tilt_obs=0.02, mass_true=0.10,
    )
    msg = String()
    msg.data = encode_observation(obs)
    print(f"  publishing observation seq #1 (phase={obs.phase} step={obs.step} tau={obs.tau_obs:.2f})")
    t0 = time.perf_counter()
    obs_pub.publish(msg)

    # Brain throttles to step%10==0; LIFT step 110 is a tick step.
    # Wait for the first populated ekf_state to come back.
    deadline = t0 + timeout_s
    populated = None
    while time.perf_counter() < deadline:
        with lock:
            for t_arrive, dec in received:
                if dec.ekf_state is not None:
                    populated = (t_arrive - t0, dec)
                    break
        if populated is not None:
            break
        time.sleep(0.05)

    if populated is None:
        print(f"  ✗ FAIL — no populated decision in {timeout_s:.0f}s")
        node.destroy_node()
        rclpy.shutdown()
        return False

    dt, dec = populated
    s = dec.ekf_state
    print(f"  ✓ PASS — populated decision in {dt*1000:.0f} ms")
    print(f"      state1d={s[0]:>8s} mass1d={s[2]:.3f} kg  σ²={s[3]:.4f}")
    print(f"      state2d={s[7]:>8s} mass2d={s[4]:.3f} stab={s[5]:.3f} ds/dt={s[6]:+.3f}")

    node.destroy_node()
    executor.shutdown(timeout_sec=1.0)
    if rclpy.ok():
        rclpy.shutdown()
    return True


# ====================================================================
def main() -> int:
    print(f"[smoke_nx_ros] start  (PYTHONPATH segment: {sys.path[0]})")

    # Isaac-vendored env path setup. Mirrors what the brain node does.
    from applications.ros2._ros_env import prepare_ros_env
    prepare_ros_env()

    g_ok = False
    b_ok = False

    try:
        g_ok = check_graspnet(timeout_s=30.0)
    except Exception as exc:
        import traceback
        print(f"\n[smoke_nx_ros] graspnet check raised {type(exc).__name__}: {exc}")
        traceback.print_exc()

    try:
        b_ok = check_brain(timeout_s=20.0)
    except Exception as exc:
        import traceback
        print(f"\n[smoke_nx_ros] brain check raised {type(exc).__name__}: {exc}")
        traceback.print_exc()

    print("\n══════════════════════════════════════════")
    print(f"  graspnet:  {'PASS' if g_ok else 'FAIL'}")
    print(f"  brain:     {'PASS' if b_ok else 'FAIL'}")
    print("══════════════════════════════════════════\n")
    return 0 if (g_ok and b_ok) else 1


if __name__ == "__main__":
    sys.exit(main())
