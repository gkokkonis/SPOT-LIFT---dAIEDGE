"""Loopback test for the Brain over ROS 2.

Boots a brain_node subprocess (Isaac-vendored Python + Isaac-vendored
rclpy), then opens its own publisher/subscriber pair to fire a
canned LIFT-phase observation stream into `/spot/state/observation`
and asserts that the matching `BrainDecision` shows up on
`/spot/cmd/decision`.

Exercises the *same* ROS data plane the desktop loopback will use —
DDS discovery, FastDDS shared-memory transport (or UDP fallback),
JSON wire format, and the `Brain.tick()` schedule.

Skipped automatically when Isaac-vendored rclpy is missing (e.g.
running on a CI without Isaac Sim installed).
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_ISAAC_DIR = Path(os.environ.get(
    "ISAAC_DIR",
    "/home/spot/Desktop/isaac-sim-standalone-5.1.0-linux-x86_64",
))
_VENDORED_ROS = _ISAAC_DIR / "exts/isaacsim.ros2.bridge/humble"

def _rclpy_importable() -> bool:
    """Check whether `import rclpy` actually works in this process."""
    if not _VENDORED_ROS.exists():
        return False
    # Need the ctypes-mediated LD_LIBRARY_PATH dance from _ros_env. We do
    # that by importing it (the side effect prepares the env).
    sys.path.insert(0, str(_REPO_ROOT))
    try:
        from applications.ros2._ros_env import prepare_ros_env
        prepare_ros_env()
        import rclpy  # noqa: F401
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _rclpy_importable(),
    reason=(
        "rclpy not importable. To run: launch via\n"
        "  PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 "
        "PYTHONPATH=$ISAAC/exts/isaacsim.ros2.bridge/humble/rclpy:$PWD "
        "LD_LIBRARY_PATH=$ISAAC/exts/isaacsim.ros2.bridge/humble/lib "
        "$ISAAC/python.sh -m pytest tests/test_brain_ros_loopback.py"
    ),
)


def _ros_env() -> dict:
    env = os.environ.copy()
    env["PYTHONPATH"] = (
        f"{_VENDORED_ROS}/rclpy:{_REPO_ROOT}:" + env.get("PYTHONPATH", "")
    )
    env["LD_LIBRARY_PATH"] = (
        f"{_VENDORED_ROS}/lib:" + env.get("LD_LIBRARY_PATH", "")
    )
    return env


@pytest.fixture(scope="module")
def brain_proc():
    """Spawn brain_node.py in the background; tear down on test exit."""
    env = _ros_env()
    proc = subprocess.Popen(
        [str(_ISAAC_DIR / "python.sh"),
         str(_REPO_ROOT / "applications/ros2/brain_node.py")],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    # Give the node ~3 s to initialise + discover. ROS DDS discovery
    # is normally < 1 s on localhost but the first JAX import can stall.
    time.sleep(3.0)
    if proc.poll() is not None:
        # Capture diagnostics before failing
        out = proc.stdout.read().decode(errors="replace") if proc.stdout else ""
        pytest.fail(f"brain_node died before tests ran:\n{out}")
    yield proc
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def test_lift_observation_yields_ekf_state(brain_proc):
    """A LIFT-phase observation stream should produce ekf_state-populated
    decisions on the /spot/cmd/decision topic.

    This proves the full path: obs JSON → ROS → brain.tick() → decision
    JSON → ROS → back to us. If this works, the desktop loopback works.
    """
    # Import inside the test so the skip-marker fires before any import.
    sys.path.insert(0, str(_VENDORED_ROS / "rclpy"))
    # The LD_LIBRARY_PATH fix has to happen before rclpy's C extension loads.
    # In-process we lean on ctypes via the helper.
    sys.path.insert(0, str(_REPO_ROOT))
    from applications.ros2._ros_env import prepare_ros_env

    prepare_ros_env()

    import rclpy
    from std_msgs.msg import String

    from applications.ros2 import DEC_TOPIC, OBS_TOPIC

    if not rclpy.ok():
        rclpy.init()
    node = rclpy.create_node("loopback_driver")

    received: list[dict] = []

    def _on_dec(msg):
        try:
            received.append(json.loads(msg.data))
        except Exception:
            pass

    sub = node.create_subscription(String, DEC_TOPIC, _on_dec, 10)
    pub = node.create_publisher(String, OBS_TOPIC, 10)

    # Give pub/sub time to discover the brain_node endpoints on the
    # ROS graph. On localhost FastDDS this is typically < 500 ms; we
    # spin generously to absorb the first-time JAX/Dynamax JIT warm-up
    # in the remote brain process.
    deadline = time.time() + 5.0
    while time.time() < deadline:
        rclpy.spin_once(node, timeout_sec=0.1)
        if (pub.get_subscription_count() >= 1
                and node.count_publishers(DEC_TOPIC) >= 1):
            break

    # First publish a GRASP-phase obs so the remote brain runs reset().
    grasp_msg = String()
    grasp_msg.data = json.dumps({
        "phase": "GRASP", "step": 1, "cube_carry": True,
        "tau_obs": 0.0, "tilt_obs": 0.0, "mass_true": 0.1,
    })
    pub.publish(grasp_msg)
    time.sleep(0.2)

    # Stream LIFT observations at the brain's tick rate. Use a normal
    # nominal mass (0.1 kg) so the brain returns PROCEED, not ABORT.
    for step in range(0, 120, 10):
        m = String()
        m.data = json.dumps({
            "phase": "LIFT", "step": step, "cube_carry": True,
            "tau_obs": 0.55, "tilt_obs": 0.05, "mass_true": 0.1,
        })
        pub.publish(m)
        # Pump for ~150 ms per send so the brain has time to tick + reply.
        for _ in range(8):
            rclpy.spin_once(node, timeout_sec=0.02)

    # Drain any tail traffic.
    deadline = time.time() + 1.0
    while time.time() < deadline:
        rclpy.spin_once(node, timeout_sec=0.05)

    node.destroy_node()
    # Don't shutdown rclpy globally — other tests in the module may run.

    assert received, "no decisions came back from brain_node over ROS"
    populated = [d for d in received if d.get("ekf_state") is not None]
    assert populated, (
        f"brain_node never produced a populated ekf_state (got {len(received)} "
        f"empty decisions: {received[:3]})"
    )
    # No ABORT expected on a nominal 0.1 kg payload + mass_limit=100.
    aborts = [d for d in received if d.get("abort")]
    assert not aborts, f"unexpected ABORT decisions: {aborts}"
