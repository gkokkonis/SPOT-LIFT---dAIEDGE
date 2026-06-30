#!/usr/bin/env bash
# Run the spot_graspnet container on the Jetson.
#
# Sibling to spot_brain — both run concurrently, both use the same
# CycloneDDS unicast config, neither talks to the other directly. The
# graspnet container subscribes to /spot/perception/cloud (PointCloud2)
# from the desktop's Isaac Sim, runs Contact-GraspNet, publishes
# /spot/perception/candidates (JSON over std_msgs/String) back.
#
# Prereqs:
#   1. bash scripts/nx_build_graspnet.sh        (~30-45 min, once)
#   2. bash scripts/nx_compile_pointnet2_ops.sh (~5-10 min, once)
#
# Usage:
#   ssh jetson@192.168.2.140 'cd ~/SPOT-ARM-REPOSITORY && bash scripts/nx_run_graspnet.sh'
#
# Restart with:
#   ssh jetson@192.168.2.140 'docker restart spot_graspnet && docker logs -f spot_graspnet'
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${IMAGE:-spot_graspnet:latest}"
CONTAINER="${CONTAINER:-spot_graspnet}"
CYCLONEDDS_FILE="${CYCLONEDDS_FILE:-$REPO_ROOT/config/cyclonedds.xml}"

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "[nx_run_graspnet] image $IMAGE not found — build it first:" >&2
  echo "  bash scripts/nx_build_graspnet.sh" >&2
  exit 1
fi

if [[ ! -f "$CYCLONEDDS_FILE" ]]; then
  echo "[nx_run_graspnet] $CYCLONEDDS_FILE missing — needed for cross-machine ROS" >&2
  exit 1
fi

# Verify the PointNet2 .so files are present + aarch64 — if they were
# left as x86_64 from a stale dev_sync, GraspInfer will crash on first
# inference. Quick file(1) sniff.
SO=("$REPO_ROOT/applications/perception/contact_graspnet/pointnet2/tf_ops/sampling/tf_sampling_so.so"
    "$REPO_ROOT/applications/perception/contact_graspnet/pointnet2/tf_ops/grouping/tf_grouping_so.so"
    "$REPO_ROOT/applications/perception/contact_graspnet/pointnet2/tf_ops/3d_interpolation/tf_interpolate_so.so")
for f in "${SO[@]}"; do
  if [[ ! -f "$f" ]]; then
    echo "[nx_run_graspnet] missing $f — run scripts/nx_compile_pointnet2_ops.sh first" >&2
    exit 1
  fi
  if file "$f" 2>/dev/null | grep -q 'x86-64'; then
    echo "[nx_run_graspnet] $f is still x86_64 (probably from a stale dev_sync)." >&2
    echo "[nx_run_graspnet] run scripts/nx_compile_pointnet2_ops.sh to rebuild for aarch64." >&2
    exit 1
  fi
done

# Stop + remove any previous instance so `--name` is free.
if docker ps -a --format '{{.Names}}' | grep -qx "$CONTAINER"; then
  echo "[nx_run_graspnet] removing previous container $CONTAINER"
  docker rm -f "$CONTAINER" >/dev/null
fi

echo "[nx_run_graspnet] starting $CONTAINER (image: $IMAGE)"
echo "[nx_run_graspnet] mounting $REPO_ROOT -> /workspace (rw — node writes nothing, but rw lets us rebuild .so via the compile script without docker cp)"
echo "[nx_run_graspnet] cyclonedds config: $CYCLONEDDS_FILE"

docker run \
  --name "$CONTAINER" \
  -d \
  --restart unless-stopped \
  --network host \
  --runtime nvidia \
  -v "$REPO_ROOT:/workspace:rw" \
  -v /run/jtop.sock:/run/jtop.sock \
  -e RMW_IMPLEMENTATION=rmw_cyclonedds_cpp \
  -e ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-42}" \
  -e CYCLONEDDS_URI="file:///workspace/config/cyclonedds.xml" \
  "$IMAGE"

echo
echo "[nx_run_graspnet] container started. Follow logs with:"
echo "  docker logs -f $CONTAINER"
echo
echo "First few lines of output:"
sleep 3
docker logs --tail 30 "$CONTAINER" 2>&1 || true
