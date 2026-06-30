#!/usr/bin/env bash
# Desktop baseline for the brain energy KPI.
#
# Runs the same Brain class + same demo cycles on the DESKTOP and
# measures CPU package power with turbostat (RAPL). Output is the
# direct apples-to-apples counterpart to the NX run, so the HTML
# dashboard can compute J_desktop / J_NX.
#
# Procedure:
#   1. Spawn brain_node.py in the background (uses Isaac-vendored
#      rclpy, RosBrainIO, the numpy backend via ESTIMATOR_BACKEND=numpy
#      so the math is identical to what the Jetson runs).
#   2. Spawn kpi_logger_node.py (desktop backend — CPU%×TDP estimate,
#      written into the CSV as a sidecar).
#   3. Spawn turbostat for the real measurement of package power.
#   4. Run demo_driver.py in the foreground for N cycles.
#   5. Tear everything down, leave both CSVs (kpi_logger) and the
#      turbostat log behind.
#
# Usage:
#   DRIVER_CYCLES=10 ./scripts/measure_desktop_brain_kpi.sh
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ISAAC_DIR="${ISAAC_DIR:-/home/spot/Desktop/isaac-sim-standalone-5.1.0-linux-x86_64}"
VENDORED_ROS="$ISAAC_DIR/exts/isaacsim.ros2.bridge/humble"
PY="$ISAAC_DIR/python.sh"

if [[ ! -d "$VENDORED_ROS" ]]; then
  echo "[desktop_kpi] Isaac-vendored ROS not at $VENDORED_ROS" >&2
  exit 1
fi
if ! command -v turbostat >/dev/null 2>&1; then
  echo "[desktop_kpi] turbostat not installed — apt install linux-tools-common" >&2
  exit 1
fi

DRIVER_CYCLES="${DRIVER_CYCLES:-10}"
DRIVER_RATE_HZ="${DRIVER_RATE_HZ:-30}"
DRIVER_TRUE_MASS_KG="${DRIVER_TRUE_MASS_KG:-0.10}"

TS=$(date +%Y%m%dT%H%M%S)
LOGDIR="$REPO_ROOT/logs"
KPI_CSV="$LOGDIR/kpi_desktop_${TS}.csv"
TURBOSTAT_LOG="$LOGDIR/turbostat_desktop_${TS}.log"
BRAIN_LOG="$LOGDIR/brain_desktop_${TS}.log"
mkdir -p "$LOGDIR"

# Shared env for both the brain and kpi_logger so they speak ROS the
# same way the Jetson container does. We stay on the SAME CycloneDDS
# unicast config so DDS doesn't go searching the wrong network.
export RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
export ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-42}"
export CYCLONEDDS_URI="file://$REPO_ROOT/config/cyclonedds.xml"
# Backend: defaults to "numpy" for an apples-to-apples comparison with
# the NX (which has no JAX wheel). Set ESTIMATOR_BACKEND=dynamax (or
# unset, since dynamax is the default when JAX is importable) to
# benchmark the desktop's natural setup against the edge.
export ESTIMATOR_BACKEND="${ESTIMATOR_BACKEND:-numpy}"
export PYTHONPATH="$VENDORED_ROS/rclpy:$REPO_ROOT:${PYTHONPATH:-}"
export LD_LIBRARY_PATH="$VENDORED_ROS/lib:${LD_LIBRARY_PATH:-}"
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1

# IMPORTANT: if the Jetson brain is still running, BOTH brains will
# respond to the driver's observations. The kpi_logger only counts
# decisions, but the desktop's measured CPU power will be polluted by
# nothing on its end — Jetson keeps its own clock. For a clean read,
# stop the Jetson brain first.
echo "[desktop_kpi] tip: stop the Jetson brain for a cleaner CPU measurement:"
echo "  ssh jetson@192.168.2.140 'docker stop spot_brain'"
echo

cleanup() {
  echo "[desktop_kpi] tearing down…"
  [[ -n "${BRAIN_PID:-}" ]] && kill "$BRAIN_PID" 2>/dev/null || true
  [[ -n "${KPI_PID:-}" ]]   && kill "$KPI_PID"   2>/dev/null || true
  [[ -n "${TURB_PID:-}" ]]  && sudo kill "$TURB_PID" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT

# 1. Start the brain.
echo "[desktop_kpi] starting brain_node (logs: $BRAIN_LOG)"
"$PY" "$REPO_ROOT/applications/ros2/brain_node.py" >"$BRAIN_LOG" 2>&1 &
BRAIN_PID=$!
sleep 2

# 2. Start the kpi_logger (desktop backend — CPU%×TDP sidecar).
echo "[desktop_kpi] starting kpi_logger (csv: $KPI_CSV)"
KPI_BACKEND=desktop KPI_CSV="$KPI_CSV" KPI_CPU_TDP_W="${KPI_CPU_TDP_W:-55}" \
  "$PY" "$REPO_ROOT/applications/ros2/kpi_logger_node.py" >>"$BRAIN_LOG" 2>&1 &
KPI_PID=$!
sleep 1

# 3. Start turbostat. RAPL needs root.
echo "[desktop_kpi] starting turbostat (log: $TURBOSTAT_LOG)"
sudo -n -- sh -c "turbostat --quiet --hide POLL,IRQ,SMI,POLL%,Bzy_MHz,TSC_MHz,c1,c1%,c3,c3%,c6,c6%,c7,c7%,CPU%c1,CPU%c3,CPU%c6,CPU%c7,CoreTmp,PkgTmp,GFXMHz,GFXWatt,Totl%C0,Any%C0,GFX%C0,CPUGFX%,Pkg%pc2,Pkg%pc3,Pkg%pc6,Pkg%pc7,Pkg%pc8,Pkg%pc9,Pk%pc10 --interval 1 > $TURBOSTAT_LOG" &
TURB_PID=$!
sleep 1

# 4. Drive the cycles in the foreground.
echo "[desktop_kpi] running driver: $DRIVER_CYCLES cycles @ $DRIVER_RATE_HZ Hz"
DRIVER_CYCLES="$DRIVER_CYCLES" \
DRIVER_RATE_HZ="$DRIVER_RATE_HZ" \
DRIVER_TRUE_MASS_KG="$DRIVER_TRUE_MASS_KG" \
  "$PY" "$REPO_ROOT/applications/ros2/demo_driver.py"

sleep 2   # let kpi_logger flush final cycle
cleanup
trap - EXIT

echo
echo "[desktop_kpi] artefacts:"
ls -lh "$KPI_CSV" "$TURBOSTAT_LOG" "$BRAIN_LOG" 2>&1

echo
echo "[desktop_kpi] CSV preview:"
head -1 "$KPI_CSV" 2>/dev/null
tail -n +2 "$KPI_CSV" 2>/dev/null | head -5

echo
echo "[desktop_kpi] turbostat preview (last 5 sec):"
tail -10 "$TURBOSTAT_LOG"
