#!/usr/bin/env bash
# Probe the REAL Jetson NX version stack + connection for the dashboard EDGE strip.
#
# automated tooling is blocked from SSH-ing the NX (safety classifier), so RUN THIS
# YOURSELF from the terminal:
#     !bash tools/nx_probe.sh
# (or `bash tools/nx_probe.sh 192.168.2.140` to probe the WiFi address instead.)
#
# Read-only on the NX (uname / dpkg-query / docker ps / one docker exec for the
# TF+Python versions). Writes logs/nx_status.json, which spot_setup's dashboard
# EDGE strip reads. If the NX is unreachable it writes reachable:false (honest —
# the strip then shows DISCONNECTED, never a fake "connected").
set -u
NX_IP="${1:-192.168.1.5}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/logs/nx_status.json"
TS=$(date -u +%Y-%m-%dT%H:%M:%SZ)
mkdir -p "$ROOT/logs"

# Remote one-shot: emit KEY=VALUE lines (one SSH session — kind to a flaky link).
REMOTE='
echo "HOST=$(uname -n)"
echo "L4T=$(head -1 /etc/nv_tegra_release 2>/dev/null | sed -E "s/.*R([0-9]+).*REVISION: ([0-9.]+).*/R\1.\2 (JetPack)/")"
echo "CUDA=$(ls -d /usr/local/cuda-*.* 2>/dev/null | sed "s#.*/cuda-##" | sort -V | tail -1)"
echo "TRT=$(dpkg-query -W -f="\${Version}" tensorrt 2>/dev/null | sed -E "s/-1\+cuda.*//" || dpkg -l 2>/dev/null | awk "/tensorrt/{print \$3; exit}")"
echo "CUDNN=$(dpkg -l 2>/dev/null | awk "/libcudnn[0-9]/{print \$3; exit}" | sed -E "s/-1\+cuda.*//")"
echo "ROS=$(docker exec spot_graspnet printenv ROS_DISTRO 2>/dev/null | tr -d "\r\n")"
echo "CONTAINERS=$(docker ps --format "{{.Names}}" 2>/dev/null | tr "\n" "," )"
echo "TFPY=$(docker exec spot_graspnet python3 -c "import sys,tensorflow as tf;print(sys.version.split()[0]+chr(124)+tf.__version__)" 2>/dev/null)"
'

echo "[nx_probe] probing jetson@${NX_IP} (single SSH session) ..."
RESP=$(ssh -o BatchMode=yes -o ConnectTimeout=8 -o StrictHostKeyChecking=accept-new \
          "jetson@${NX_IP}" "bash -s" <<<"$REMOTE" 2>/dev/null)
RC=$?
if [ $RC -ne 0 ] || [ -z "$RESP" ]; then
  echo "[nx_probe] NX UNREACHABLE (rc=$RC) — writing reachable:false (honest DISCONNECTED)"
  printf '{"probed_at":"%s","nx_ip":"%s","reachable":false}\n' "$TS" "$NX_IP" > "$OUT"
  cat "$OUT"; exit 1
fi
echo "$RESP"

RESP="$RESP" OUT="$OUT" TS="$TS" NX_IP="$NX_IP" python3 - <<'PY'
import json, os
kv = {}
for line in os.environ["RESP"].splitlines():
    if "=" in line:
        k, v = line.split("=", 1)
        kv[k.strip()] = v.strip()
tfpy = kv.get("TFPY", "")
py, tf = (tfpy.split("|", 1) + ["", ""])[:2] if "|" in tfpy else ("", "")
data = {
    "probed_at": os.environ["TS"], "nx_ip": os.environ["NX_IP"], "reachable": True,
    "host": kv.get("HOST", ""), "l4t": kv.get("L4T", ""), "cuda": kv.get("CUDA", ""),
    "tensorrt": kv.get("TRT", ""), "cudnn": kv.get("CUDNN", ""), "ros": kv.get("ROS", ""),
    "python": py, "tensorflow": tf,
    "containers": [c for c in kv.get("CONTAINERS", "").split(",") if c],
}
json.dump(data, open(os.environ["OUT"], "w"), indent=2)
print("[nx_probe] wrote", os.environ["OUT"])
PY
cat "$OUT"
