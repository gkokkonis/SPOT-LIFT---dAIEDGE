#!/usr/bin/env bash
# Obscured-safe Isaac Sim window capture.
#
# x11grab records a SCREEN REGION, so whatever is on top there gets captured
# (e.g. VSCode while you code). This uses `xwd -id <window>`, which reads the
# window's COMPOSITOR-BACKED pixmap (gnome-shell) — it records the Isaac sim's
# real content even when it is buried under another window and not focused.
#
# Captures numbered XWD frames into /dev/shm (RAM), then assembles them with
# ffmpeg/NVENC at the MEASURED capture rate (so playback is real-time). Runs
# until SIGINT/SIGTERM (the caller stops it at end-of-run); assembly happens on
# stop, so the resulting clip IS the captured window over that interval.
#
# Usage:  record_xwd.sh <out.mp4>
set -uo pipefail
export LC_ALL=C   # force '.' decimal separator (awk/printf -> ffmpeg framerate)
OUT="${1:?usage: record_xwd.sh <out.mp4>}"

WID=$(xwininfo -root -tree 2>/dev/null | grep -iE '"Isaac Sim|Omniverse Kit' | head -1 | awk '{print $1}')
if [[ -z "$WID" ]]; then echo "[xwd] ERROR: Isaac Sim window not found" >&2; exit 1; fi
mkdir -p "$(dirname "$OUT")"
FRAMEDIR=$(mktemp -d /dev/shm/xwdcap.XXXXXX)
echo "[xwd] obscured-safe capture: window=$WID -> $OUT  (frames in $FRAMEDIR)"

STOPFILE="/tmp/xwd.stop"; MAXS="${2:-45}"; rm -f "$STOPFILE"
n=0; stop=0; SECONDS=0
trap 'stop=1' INT TERM       # also stops on `touch /tmp/xwd.stop` or after MAXS seconds
t0=$(date +%s.%N)
while [[ $stop -eq 0 && ! -f "$STOPFILE" && $SECONDS -lt $MAXS ]]; do
    n=$((n + 1))
    xwd -id "$WID" -silent -out "$(printf '%s/f%06d.xwd' "$FRAMEDIR" "$n")" 2>/dev/null || break
    sleep 0.04
done
t1=$(date +%s.%N)
rm -f "$STOPFILE"

FPS=$(awk "BEGIN{d=$t1-$t0; r=(d>0)?($n/d):12; if(r<1)r=12; printf \"%.3f\", r}")
echo "[xwd] captured $n frames in $(awk "BEGIN{printf \"%.1f\", $t1-$t0}")s -> ${FPS} fps; assembling"
ffmpeg -hide_banner -loglevel error -framerate "$FPS" -i "$FRAMEDIR/f%06d.xwd" \
    -c:v h264_nvenc -preset p4 -cq 23 -pix_fmt yuv420p \
    -vf "scale=trunc(iw/2)*2:trunc(ih/2)*2" -movflags +faststart -y "$OUT"
rm -rf "$FRAMEDIR"
echo "[xwd] done -> $OUT ($(du -h "$OUT" 2>/dev/null | cut -f1), ${n} frames @ ${FPS}fps)"
