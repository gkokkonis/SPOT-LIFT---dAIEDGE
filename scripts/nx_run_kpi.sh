#!/usr/bin/env bash
# Run a KPI batch on the Jetson.
#
# Spawns:
#   * kpi_logger_node — inside a fresh container, samples jtop power,
#     writes /workspace/logs/kpi_<ts>.csv (which maps to logs/kpi_*.csv
#     on the desktop via the bind mount).
#   * demo_driver — also inside a fresh container, publishes N synthetic
#     grasp cycles over /spot/state/observation.
#
# The existing `spot_brain` container is assumed to already be running
# and listening for observations. The KPI logger + driver are sibling
# containers using the same image and the same CycloneDDS unicast config.
#
# Usage:
#   ssh jetson@192.168.2.140 'cd ~/SPOT-ARM-REPOSITORY && DRIVER_CYCLES=10 bash scripts/nx_run_kpi.sh'
#
# Env passthrough:
#   DRIVER_CYCLES         (default 10) — number of grasp cycles
#   DRIVER_RATE_HZ        (default 30)
#   DRIVER_TRUE_MASS_KG   (default 0.10)
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${IMAGE:-spot_brain:latest}"

DRIVER_CYCLES="${DRIVER_CYCLES:-10}"
DRIVER_RATE_HZ="${DRIVER_RATE_HZ:-30}"
DRIVER_TRUE_MASS_KG="${DRIVER_TRUE_MASS_KG:-0.10}"

# Confirm brain container is up — otherwise no responder to the driver.
if ! docker ps --format '{{.Names}}' | grep -qx "spot_brain"; then
  echo "[nx_run_kpi] spot_brain container is not running. Start it with:" >&2
  echo "  bash scripts/nx_run_brain.sh" >&2
  exit 1
fi

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "[nx_run_kpi] image $IMAGE not found — build with scripts/nx_build_brain.sh" >&2
  exit 1
fi

# Spawn kpi_logger as a detached sibling container.
docker rm -f spot_kpi_logger >/dev/null 2>&1 || true
echo "[nx_run_kpi] starting spot_kpi_logger (writes /workspace/logs/kpi_*.csv)"
docker run \
  --name spot_kpi_logger \
  -d \
  --network host \
  -v "$REPO_ROOT:/workspace:rw" \
  -v /run/jtop.sock:/run/jtop.sock \
  -e RMW_IMPLEMENTATION=rmw_cyclonedds_cpp \
  -e ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-42}" \
  -e CYCLONEDDS_URI="file:///workspace/config/cyclonedds.xml" \
  -e KPI_BACKEND=jetson \
  --entrypoint /bin/bash \
  "$IMAGE" \
  -c "source /opt/ros/humble/install/setup.bash && pip install -q jetson-stats 2>/dev/null; python3 /workspace/applications/ros2/kpi_logger_node.py"

sleep 1
echo "[nx_run_kpi] kpi_logger status:"
docker logs --tail 5 spot_kpi_logger 2>&1 || true

# Run the driver in the foreground so we can see progress.
echo
echo "[nx_run_kpi] running driver: $DRIVER_CYCLES cycles @ $DRIVER_RATE_HZ Hz"
docker run --rm \
  --network host \
  -v "$REPO_ROOT:/workspace:ro" \
  -e RMW_IMPLEMENTATION=rmw_cyclonedds_cpp \
  -e ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-42}" \
  -e CYCLONEDDS_URI="file:///workspace/config/cyclonedds.xml" \
  -e DRIVER_CYCLES="$DRIVER_CYCLES" \
  -e DRIVER_RATE_HZ="$DRIVER_RATE_HZ" \
  -e DRIVER_TRUE_MASS_KG="$DRIVER_TRUE_MASS_KG" \
  --entrypoint /bin/bash \
  "$IMAGE" \
  -c "source /opt/ros/humble/install/setup.bash && python3 /workspace/applications/ros2/demo_driver.py"

# Give the logger a beat to flush the final cycle.
sleep 2
echo
echo "[nx_run_kpi] stopping kpi_logger…"
docker stop spot_kpi_logger >/dev/null
docker rm spot_kpi_logger >/dev/null

echo
echo "[nx_run_kpi] CSV(s):"
ls -lh "$REPO_ROOT/logs/"kpi_*.csv 2>&1 | tail -5
echo
echo "Newest rows:"
LATEST="$(ls -t "$REPO_ROOT/logs/"kpi_*.csv 2>/dev/null | head -1)"
if [[ -n "$LATEST" ]]; then
  head -1 "$LATEST"
  tail -n +2 "$LATEST" | tail -5
fi
