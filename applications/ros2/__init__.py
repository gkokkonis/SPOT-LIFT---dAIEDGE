"""ROS 2 transport for the brain.

Two halves of the same pipe:
  * `applications/ros2/isaac_bridge.py` runs inside Isaac Sim's Python
    process. Publishes a BrainObservation each tick on
    `OBS_TOPIC` and subscribes to `DEC_TOPIC` for incoming
    BrainDecision objects.
  * `applications/ros2/brain_node.py` runs in a *separate* Python
    process (today on the same desktop for the loopback test, on
    the Jetson NX later). Mirror image — subscribes to `OBS_TOPIC`,
    ticks the `Brain`, publishes the decision on `DEC_TOPIC`.

Wire format: `std_msgs/String` with a JSON payload. Pragmatic for
the loopback bring-up; can be promoted to typed messages later
without changing the `BrainIO` contract.

Activation: set `SPOT_BRAIN_TRANSPORT=ros` in the environment before
launching Isaac. Default = local in-process brain (unchanged).
"""

OBS_TOPIC = "/spot/state/observation"
DEC_TOPIC = "/spot/cmd/decision"

# Perception topics (added 2026-05-28). When Contact-GraspNet runs on
# the Jetson, the Isaac side publishes a PointCloud2 here, the
# graspnet_node on the NX runs inference and replies with a JSON list
# of (pose, score) candidates on CAND_TOPIC. Pattern mirrors
# OBS_TOPIC/DEC_TOPIC: typed input, JSON-over-String output. See
# `applications/ros2/graspnet_node.py`.
CLOUD_TOPIC = "/spot/perception/cloud"
CAND_TOPIC = "/spot/perception/candidates"

QOS_DEPTH = 10

__all__ = [
    "OBS_TOPIC", "DEC_TOPIC",
    "CLOUD_TOPIC", "CAND_TOPIC",
    "QOS_DEPTH",
]
