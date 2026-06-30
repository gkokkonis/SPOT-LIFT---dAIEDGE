#!/usr/bin/env bash
# Run the brain container on the Jetson.
#
# Bind-mounts the synced repo so `dev_sync.sh` pushes from the desktop
# take effect without rebuilding. `--network host` is required so the
# container sees the WiFi interface directly (no Docker NAT in the
# CycloneDDS unicast path).
#
# Usage:
#   ssh jetson@192.168.2.140 'cd ~/SPOT-ARM-REPOSITORY && bash scripts/nx_run_brain.sh'
#
# After it's running, restart with:
#   ssh jetson@192.168.2.140 'docker restart spot_brain && docker logs -f spot_brain'
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${IMAGE:-spot_brain:latest}"
CONTAINER="${CONTAINER:-spot_brain}"
CYCLONEDDS_FILE="${CYCLONEDDS_FILE:-$REPO_ROOT/config/cyclonedds.xml}"

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "[nx_run_brain] image $IMAGE not found — build it first:" >&2
  echo "  bash scripts/nx_build_brain.sh" >&2
  exit 1
fi

if [[ ! -f "$CYCLONEDDS_FILE" ]]; then
  echo "[nx_run_brain] $CYCLONEDDS_FILE missing — needed for cross-machine ROS" >&2
  exit 1
fi

# Stop + remove any previous instance — `docker run --rm` would just
# error out if a container with this name already exists.
if docker ps -a --format '{{.Names}}' | grep -qx "$CONTAINER"; then
  echo "[nx_run_brain] removing previous container $CONTAINER"
  docker rm -f "$CONTAINER" >/dev/null
fi

echo "[nx_run_brain] starting $CONTAINER (image: $IMAGE)"
echo "[nx_run_brain] mounting $REPO_ROOT -> /workspace (read-only)"
echo "[nx_run_brain] cyclonedds config: $CYCLONEDDS_FILE"

docker run \
  --name "$CONTAINER" \
  -d \
  --restart unless-stopped \
  --network host \
  -v "$REPO_ROOT:/workspace:ro" \
  -e RMW_IMPLEMENTATION=rmw_cyclonedds_cpp \
  -e ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-42}" \
  -e CYCLONEDDS_URI="file:///workspace/config/cyclonedds.xml" \
  -e ESTIMATOR_BACKEND=numpy \
  "$IMAGE"

echo
echo "[nx_run_brain] container started. Follow logs with:"
echo "  docker logs -f $CONTAINER"
echo
echo "First few lines of output:"
sleep 2
docker logs --tail 20 "$CONTAINER" 2>&1 || true
