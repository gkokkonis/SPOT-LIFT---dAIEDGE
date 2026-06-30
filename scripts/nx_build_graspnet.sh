#!/usr/bin/env bash
# Build the spot_graspnet container image on the Jetson.
#
# This is the first heavy step of Phase 1 — pulls the ~3 GB
# dustynv/ros:humble-l4t-r35.3.1 base, then installs the TF 2.12
# NVIDIA aarch64 wheel (+1.5 GB) and Contact-GraspNet Python deps.
# Expect ~30-45 min total on a Xavier NX (slower if the base image
# isn't cached). The next steps (compile + run) are fast.
#
# Run on the Jetson:
#   ssh jetson@192.168.2.140 'cd ~/SPOT-ARM-REPOSITORY && bash scripts/nx_build_graspnet.sh'
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${IMAGE:-spot_graspnet:latest}"

cd "$REPO_ROOT"

if [[ ! -f docker/Dockerfile.nx_graspnet ]]; then
  echo "[nx_build_graspnet] docker/Dockerfile.nx_graspnet not found in $REPO_ROOT" >&2
  exit 1
fi

# Friendly free-disk check — TF 2.12 + base eats ~6 GB.
AVAIL_KB=$(df -k --output=avail / | tail -1 | tr -d ' ')
AVAIL_GB=$(( AVAIL_KB / 1024 / 1024 ))
if (( AVAIL_GB < 8 )); then
  echo "[nx_build_graspnet] WARNING: only ${AVAIL_GB} GB free — build may fail" >&2
  echo "[nx_build_graspnet] need ~8 GB for the image + intermediate layers" >&2
fi

echo "[nx_build_graspnet] building $IMAGE from docker/Dockerfile.nx_graspnet"
echo "[nx_build_graspnet] expect 30-45 min on Xavier NX cold start"
START=$(date +%s)
docker build -t "$IMAGE" -f docker/Dockerfile.nx_graspnet .
echo "[nx_build_graspnet] built $IMAGE in $(( $(date +%s) - START ))s"

echo "[nx_build_graspnet] image info:"
docker images "$IMAGE"

echo
echo "Next steps:"
echo "  1. Compile the PointNet2 custom ops (inside the container):"
echo "       bash scripts/nx_compile_pointnet2_ops.sh"
echo "  2. Smoke-test inference:"
echo "       docker run --rm --runtime nvidia -v \$PWD:/workspace:rw $IMAGE \\"
echo "         -c 'python3 -c \"from applications.perception.grasp_infer import GraspInfer; GraspInfer()\"'"
echo "  3. Start the ROS perception node:"
echo "       bash scripts/nx_run_graspnet.sh"
