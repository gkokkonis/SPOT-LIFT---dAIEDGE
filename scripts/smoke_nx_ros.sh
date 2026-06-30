#!/usr/bin/env bash
# Standalone smoke test: brain-on-NX + graspnet-on-NX, via ROS 2.
#
# No Isaac Sim launch. Just verifies the cross-machine pipeline works
# end-to-end so we know B-press in `spot_setup.py` won't time out.
#
# Run from the desktop:
#   bash scripts/smoke_nx_ros.sh
#
# Prereq: spot_brain + spot_graspnet containers up on the NX.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ISAAC_DIR="${ISAAC_DIR:-/home/spot/Desktop/isaac-sim-standalone-5.1.0-linux-x86_64}"
VENDORED_ROS="$ISAAC_DIR/exts/isaacsim.ros2.bridge/humble"

if [[ ! -d "$VENDORED_ROS" ]]; then
  echo "[smoke_nx_ros] Isaac-vendored ROS not found at $VENDORED_ROS" >&2
  exit 1
fi

# Mirror the existing brain-loopback launcher so we share an identical
# runtime: Isaac's Python 3.11 + Isaac's rclpy build + CycloneDDS unicast.
export PYTHONPATH="$VENDORED_ROS/rclpy:$REPO_ROOT:${PYTHONPATH:-}"
export LD_LIBRARY_PATH="$VENDORED_ROS/lib:${LD_LIBRARY_PATH:-}"
export RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
export ROS_DOMAIN_ID=${ROS_DOMAIN_ID:-42}
export CYCLONEDDS_URI="file://$REPO_ROOT/config/cyclonedds.xml"

# Force ROS transport for the graspnet check.
export GRASPNET_TRANSPORT=ros

cd "$REPO_ROOT"
exec "$ISAAC_DIR/python.sh" tools/smoke_nx_ros.py "$@"
