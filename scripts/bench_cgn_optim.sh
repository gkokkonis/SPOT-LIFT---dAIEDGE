#!/usr/bin/env bash
# Benchmark Contact-GraspNet inference latency across optimisation combos.
#
# Each combo runs in a FRESH cgn_server subprocess (cold start) — env
# vars must be set before TF imports, and that only happens at process
# launch. The Python helper spawns the subprocess via the existing
# ContactGraspNetClient so we use the same LD_LIBRARY_PATH + nvidia-*-cu11
# wheel-lib setup as the real demo.
#
# Output:
#   logs/cgn_bench_<unix_ts>.csv     one row per combo
#
# Usage:
#   bash scripts/bench_cgn_optim.sh                     # default N=20
#   N=50 bash scripts/bench_cgn_optim.sh                # 50 timed inferences per combo
#   COMBOS="baseline fp16" bash scripts/bench_cgn_optim.sh
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

VENV_PY="$REPO_ROOT/.cgn_venv/bin/python"
if [[ ! -x "$VENV_PY" ]]; then
  echo "[bench_cgn_optim] $VENV_PY missing — see SETUP.md to create .cgn_venv" >&2
  exit 1
fi

N="${N:-20}"
COMBOS="${COMBOS:-baseline fp16 xla fp16_xla}"
TS=$(date +%s)
OUT="$REPO_ROOT/logs/cgn_bench_${TS}.csv"
mkdir -p "$REPO_ROOT/logs"

echo "[bench_cgn_optim] N=$N per combo, combos: $COMBOS"
echo "[bench_cgn_optim] writing to $OUT"
echo

for combo in $COMBOS; do
  echo "── combo: $combo ──────────────────────────"
  "$VENV_PY" tools/bench_cgn_optim.py --combo "$combo" --n "$N" --out "$OUT"
  echo
done

echo "=========================================="
echo "Results: $OUT"
echo
column -t -s, "$OUT" 2>/dev/null || cat "$OUT"
