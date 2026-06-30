#!/usr/bin/env bash
# ==============================================================================
# run_kpi_benchmark.sh — one-command reproducible KPI benchmark (Milestone 2.1)
#
# Reruns the measurements behind finaldocs/KPI_VALIDATION_REPORT.md and writes
# fresh artifacts under finaldocs/metrics/. Each stage is independent and skips
# gracefully if its prerequisite (desktop .cgn_venv / reachable NX) is absent,
# so the script is safe to run anywhere.
#
#   bash scripts/run_kpi_benchmark.sh            # run every available stage
#   STAGES="ekf ablation" bash scripts/run_kpi_benchmark.sh   # subset
#
# Stages: cgn_desktop  (KPI 2.1/2.4 desktop FP32+FP16 latency)
#         ekf          (KPI 2.2 offline test suite)
#         ablation     (KPI 2.5 EKF-vs-naive energy A/B, recompute from CSVs)
#         nx_fp16       (KPI 2.4 on-device FP16 latency+memory A/B over SSH)
# ==============================================================================
set -u
cd "$(dirname "$0")/.."
REPO="$(pwd)"
OUT="finaldocs/metrics"
STAMP="$(date +%Y%m%dT%H%M%S 2>/dev/null || echo run)"
STAGES="${STAGES:-cgn_desktop ekf ablation nx_fp16}"
NX="${NX_HOST:-jetson@192.168.1.5}"   # Jetson wired eth0 (WiFi fallback: jetson@192.168.2.140)
mkdir -p "$OUT"
say() { printf '\n=== %s ===\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }

run_cgn_desktop() {
  say "KPI 2.1/2.4 — desktop Contact-GraspNet FP32 vs FP16 (N=20)"
  if [ ! -x .cgn_venv/bin/python ]; then echo "skip: .cgn_venv missing"; return; fi
  local csv="$OUT/cgn_bench_${STAMP}.csv"
  for combo in baseline fp16; do
    .cgn_venv/bin/python tools/bench_cgn_optim.py --combo "$combo" --n 20 --out "$csv" || true
  done
  echo "-> $csv"; cat "$csv" 2>/dev/null
}

run_ekf() {
  say "KPI 2.2 — EKF decision-block offline test suite"
  local py; py="$(have python3 && echo python3 || echo python)"
  $py -m pytest -q tests/test_ekf_mass_stability.py tests/test_brain.py 2>&1 \
    | tee "$OUT/pytest_${STAMP}.txt" | tail -5 || true
  echo "-> $OUT/pytest_${STAMP}.txt"
}

run_ablation() {
  say "KPI 2.5 — EKF-vs-naive energy A/B (recompute from committed NX CSVs)"
  python3 - "$OUT" <<'PY'
import csv, sys, statistics as st
base=sys.argv[1]+"/"
def summ(f):
    r=list(csv.DictReader(open(base+f)))
    s=[x for x in r if float(x["wall_ms"])<36000]
    return (len(r), st.mean(float(x["energy_J"]) for x in r),
            len(s), st.mean(float(x["energy_J"]) for x in s),
            st.mean(float(x["mean_power_W"]) for x in s))
for tag,f in [("EKF_clean","kpi_ablation_ekf_clean.csv"),("EKF_slip","kpi_ablation_ekf_slip.csv"),
              ("naive_clean","kpi_ablation_naive_clean.csv"),("naive_slip","kpi_ablation_naive_slip.csv")]:
    try:
        n,aE,sn,sE,sW=summ(f)
        print(f"  {tag:12s} n={n} all={aE:6.1f}J | steady(n={sn}) {sE:6.1f}J {sW:.2f}W")
    except FileNotFoundError:
        print(f"  {tag:12s} skip: {f} not found")
PY
}

run_nx_fp16() {
  say "KPI 2.4 — on-device (Jetson NX) FP16 latency+memory A/B"
  if ! ssh -o BatchMode=yes -o ConnectTimeout=8 "$NX" 'docker ps --format "{{.Names}}"' 2>/dev/null | grep -q spot_graspnet; then
    echo "skip: NX ($NX) unreachable or spot_graspnet not running"; return
  fi
  scp -o BatchMode=yes -o ConnectTimeout=8 finaldocs/tools/nx_fp16_probe.py "$NX:/tmp/nx_fp16_probe.py" >/dev/null 2>&1
  ssh -o BatchMode=yes -o ConnectTimeout=8 "$NX" '
    docker cp /tmp/nx_fp16_probe.py spot_graspnet:/tmp/nx_fp16_probe.py >/dev/null
    for fp in 0 1; do
      docker exec -e GRASPNET_FP16=$fp -e PYTHONPATH=/workspace -w /workspace spot_graspnet \
        python3 /tmp/nx_fp16_probe.py 25 2>/dev/null | grep -E "^FP16 |^MEM |^RESULT"
    done'
}

for s in $STAGES; do
  case "$s" in
    cgn_desktop) run_cgn_desktop ;;
    ekf)         run_ekf ;;
    ablation)    run_ablation ;;
    nx_fp16)     run_nx_fp16 ;;
    *) echo "unknown stage: $s" ;;
  esac
done
say "DONE — see finaldocs/metrics/ and finaldocs/KPI_VALIDATION_REPORT.md"
