#!/usr/bin/env bash
# Run the 4 ablation batches (EKF vs naive × with vs without slip).
#
# Stops the always-on spot_brain temporarily; spawns one-shot brain
# containers with BRAIN_VARIANT={ekf|naive}; runs kpi_logger + driver
# per batch; restores spot_brain at the end.
#
# Output: 4 CSVs in logs/, named kpi_ablation_<variant>_<slip>.csv
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${IMAGE:-spot_brain:latest}"
DRIVER_CYCLES="${DRIVER_CYCLES:-6}"
DRIVER_RATE_HZ="${DRIVER_RATE_HZ:-30}"
SLIP_CYCLE_INDEX="${SLIP_CYCLE_INDEX:-2}"

cleanup_oneshot() {
  docker rm -f spot_brain_oneshot spot_kpi_oneshot >/dev/null 2>&1 || true
}

run_batch() {
  local variant="$1"      # ekf | naive
  local slip="$2"         # 0 = no slip, 1 = inject at SLIP_CYCLE_INDEX
  local label="${variant}_$([[ $slip -eq 1 ]] && echo "slip" || echo "clean")"
  local csv="/workspace/logs/kpi_ablation_${label}.csv"

  echo
  echo "================================================================"
  echo "[ablation] batch: variant=$variant, slip=$slip → $csv"
  echo "================================================================"
  cleanup_oneshot
  rm -f "$REPO_ROOT/logs/kpi_ablation_${label}.csv"

  echo "[ablation] starting brain (variant=$variant)..."
  docker run \
    --name spot_brain_oneshot \
    -d \
    --network host \
    -v "$REPO_ROOT:/workspace:ro" \
    -e RMW_IMPLEMENTATION=rmw_cyclonedds_cpp \
    -e ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-42}" \
    -e CYCLONEDDS_URI="file:///workspace/config/cyclonedds.xml" \
    -e ESTIMATOR_BACKEND=numpy \
    -e BRAIN_VARIANT="$variant" \
    "$IMAGE" >/dev/null
  sleep 3   # let brain init + DDS discovery

  echo "[ablation] starting kpi_logger..."
  docker run \
    --name spot_kpi_oneshot \
    -d \
    --network host \
    -v "$REPO_ROOT:/workspace:rw" \
    -v /run/jtop.sock:/run/jtop.sock \
    -e RMW_IMPLEMENTATION=rmw_cyclonedds_cpp \
    -e ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-42}" \
    -e CYCLONEDDS_URI="file:///workspace/config/cyclonedds.xml" \
    -e KPI_BACKEND=jetson \
    -e KPI_CSV="$csv" \
    --entrypoint /bin/bash \
    "$IMAGE" \
    -c "source /opt/ros/humble/install/setup.bash && python3 /workspace/applications/ros2/kpi_logger_node.py" >/dev/null
  sleep 2

  local slip_env="-1"
  [[ $slip -eq 1 ]] && slip_env="$SLIP_CYCLE_INDEX"
  echo "[ablation] running driver: $DRIVER_CYCLES cycles @ ${DRIVER_RATE_HZ}Hz, slip_at_cycle=$slip_env"
  docker run --rm \
    --network host \
    -v "$REPO_ROOT:/workspace:ro" \
    -e RMW_IMPLEMENTATION=rmw_cyclonedds_cpp \
    -e ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-42}" \
    -e CYCLONEDDS_URI="file:///workspace/config/cyclonedds.xml" \
    -e DRIVER_CYCLES="$DRIVER_CYCLES" \
    -e DRIVER_RATE_HZ="$DRIVER_RATE_HZ" \
    -e DRIVER_INJECT_SLIP_AT_CYCLE="$slip_env" \
    -e DRIVER_TRUE_MASS_KG=0.10 \
    --entrypoint /bin/bash \
    "$IMAGE" \
    -c "source /opt/ros/humble/install/setup.bash && python3 /workspace/applications/ros2/demo_driver.py"

  sleep 2
  echo "[ablation] flushing & tearing down..."
  docker stop spot_kpi_oneshot >/dev/null
  docker rm spot_kpi_oneshot >/dev/null
  docker stop spot_brain_oneshot >/dev/null
  docker rm spot_brain_oneshot >/dev/null

  echo "[ablation] CSV result:"
  if [[ -f "$REPO_ROOT/logs/kpi_ablation_${label}.csv" ]]; then
    head -1 "$REPO_ROOT/logs/kpi_ablation_${label}.csv"
    tail -n +2 "$REPO_ROOT/logs/kpi_ablation_${label}.csv"
  else
    echo "  (CSV missing!)"
  fi
}

# ---- main ----------------------------------------------------------------
echo "[ablation] stopping persistent spot_brain..."
docker stop spot_brain >/dev/null 2>&1 || true

run_batch ekf   0
run_batch ekf   1
run_batch naive 0
run_batch naive 1

echo
echo "[ablation] restoring persistent spot_brain..."
docker start spot_brain >/dev/null
docker ps --filter name=spot_brain --format "{{.Names}}: {{.Status}}"

echo
echo "[ablation] all 4 CSVs:"
ls -lh "$REPO_ROOT/logs/"kpi_ablation_*.csv 2>&1 | tail -5
