#!/usr/bin/env bash
# Launch the brain process (`applications/ros2/brain_node.py`).
#
# Sets up Isaac-vendored Python 3.11 + Isaac-vendored rclpy so the
# brain shares the exact runtime that Isaac uses on the other side
# of the ROS pipe. (Outside the Isaac dir, the system ROS install
# would only work with system Python 3.10 — pick one stack and stay
# in it for both halves of the loopback to dodge ABI fragility.)
#
# Usage:
#   ./scripts/run_brain_node.sh
#   ./scripts/run_brain_node.sh --debug    # extra rclpy logging
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ISAAC_DIR="${ISAAC_DIR:-/home/spot/Desktop/isaac-sim-standalone-5.1.0-linux-x86_64}"
VENDORED_ROS="$ISAAC_DIR/exts/isaacsim.ros2.bridge/humble"

if [[ ! -d "$VENDORED_ROS" ]]; then
  echo "[brain_node] Isaac-vendored ROS not found at $VENDORED_ROS" >&2
  echo "[brain_node] set ISAAC_DIR or use system ROS (python3 directly)" >&2
  exit 1
fi

export PYTHONPATH="$VENDORED_ROS/rclpy:$REPO_ROOT:${PYTHONPATH:-}"
export LD_LIBRARY_PATH="$VENDORED_ROS/lib:${LD_LIBRARY_PATH:-}"

EXTRA_ARGS=()
if [[ "${1:-}" == "--debug" ]]; then
  export RCUTILS_LOGGING_USE_STDOUT=1
  export RCUTILS_COLORIZED_OUTPUT=1
  EXTRA_ARGS+=("--ros-args" "--log-level" "DEBUG")
fi

cd "$REPO_ROOT"
exec "$ISAAC_DIR/python.sh" applications/ros2/brain_node.py "${EXTRA_ARGS[@]}"
