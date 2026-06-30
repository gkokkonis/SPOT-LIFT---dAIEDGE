#!/usr/bin/env bash
# Build the brain container image on the Jetson.
#
# Layers JAX-free brain deps on top of dustynv/ros:humble-ros-base.
# Idempotent — re-run after editing docker/Dockerfile.nx_brain.
#
# Run from inside the synced repo on the Jetson:
#   ssh jetson@192.168.2.140 'cd ~/SPOT-ARM-REPOSITORY && bash scripts/nx_build_brain.sh'
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${IMAGE:-spot_brain:latest}"

cd "$REPO_ROOT"

if [[ ! -f docker/Dockerfile.nx_brain ]]; then
  echo "[nx_build_brain] docker/Dockerfile.nx_brain not found in $REPO_ROOT" >&2
  exit 1
fi

echo "[nx_build_brain] building $IMAGE from docker/Dockerfile.nx_brain"
START=$(date +%s)
docker build -t "$IMAGE" -f docker/Dockerfile.nx_brain .
echo "[nx_build_brain] built $IMAGE in $(( $(date +%s) - START ))s"

echo "[nx_build_brain] image info:"
docker images "$IMAGE"

echo
echo "Next: run the brain container with"
echo "  bash scripts/nx_run_brain.sh"
