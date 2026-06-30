#!/usr/bin/env bash
# Record the Isaac Sim viewport to mp4 via x11grab + NVENC.
#
# Started in the background by start_isaac_sim_with_mcp.sh. Waits for the
# Isaac Sim window to appear, grabs its geometry, captures with x11grab,
# encodes via h264_nvenc (hardware encoder on RTX 5080 — does NOT compete
# with the renderer). On SIGTERM/SIGINT, sends 'q' to ffmpeg via SIGINT
# for a clean moov-atom write, so the mp4 is always playable.
#
# Output:
#   logs/snapshots/debug/sim_<unix_ts>.mp4    — the recording
#   logs/snapshots/debug/sim_<unix_ts>.anchor — start_unix + mp4 path
#     (read by tools/extract_frame.py to map sim_step → video timestamp)
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="$REPO_ROOT/logs/snapshots/debug"
mkdir -p "$OUT_DIR"

DISPLAY_NUM="${DISPLAY:-:1}"

# Wait up to 90 s for the Isaac window (load is slow on cold cache).
WINDOW_ID=""
for i in $(seq 1 90); do
    LINE=$(xwininfo -root -tree 2>/dev/null \
            | grep -iE '"Isaac Sim|Omniverse Kit' \
            | head -1 || true)
    if [[ -n "$LINE" ]]; then
        WINDOW_ID=$(echo "$LINE" | awk '{print $1}')
        break
    fi
    sleep 1
done

if [[ -z "$WINDOW_ID" ]]; then
    echo "[rec] ERROR: Isaac Sim window not found within 90s — exiting" >&2
    exit 1
fi

# ── Window-targeted capture ────────────────────────────────────────────────
# Capture the FULL Isaac Sim window via its LIVE xwininfo geometry — no fixed
# screen rectangle, no stale viewport_geom.txt (which previously cropped a
# maximised-session region out of a smaller window and clipped the panel). We
# wait for the geometry to STABILISE first, so if you maximise the window after
# launch we capture the maximised size (x11grab's region is fixed once ffmpeg
# starts). Tip: to keep Isaac's docked panels out of frame, enlarge the VIEWPORT
# inside Isaac (the telemetry overlay then sits over a full-bleed viewport).
get_geom() {
    local g x y w h
    g=$(xwininfo -id "$WINDOW_ID" 2>/dev/null) || return 1
    x=$(echo "$g" | awk '/Absolute upper-left X/ {print $4}')
    y=$(echo "$g" | awk '/Absolute upper-left Y/ {print $4}')
    w=$(echo "$g" | awk '/Width:/ {print $2}')
    h=$(echo "$g" | awk '/Height:/ {print $2}')
    [[ -z "$x" || -z "$w" ]] && return 1
    echo "$(( w - w % 2 )) $(( h - h % 2 )) $x $y"
}

PREV=""; STABLE=0
for i in $(seq 1 90); do
    CUR="$(get_geom)" || { sleep 1; continue; }
    if [[ "$CUR" == "$PREV" ]]; then STABLE=$(( STABLE + 1 )); else STABLE=0; fi
    PREV="$CUR"
    [[ $STABLE -ge 3 ]] && break        # ~6 s unchanged = window settled (e.g. maximised)
    sleep 2
done
read -r W H X Y <<< "$PREV"
if [[ -z "${W:-}" || -z "${X:-}" ]]; then
    echo "[rec] ERROR: could not read Isaac window geometry — exiting" >&2; exit 1
fi
echo "[rec] window-targeted capture: window=$WINDOW_ID geom=${W}x${H}+${X}+${Y}"

TS=$(date +%s)
OUT="$OUT_DIR/sim_${TS}.mp4"
ANCHOR="$OUT_DIR/sim_${TS}.anchor"

cat > "$ANCHOR" <<EOF
start_unix=$TS
mp4=$OUT
window_id=$WINDOW_ID
geom=${W}x${H}+${X}+${Y}
EOF

echo "[rec] window=$WINDOW_ID geom=${W}x${H}+${X}+${Y} -> $OUT"

FFMPEG_PID=""
cleanup() {
    if [[ -n "$FFMPEG_PID" ]] && kill -0 "$FFMPEG_PID" 2>/dev/null; then
        echo "[rec] stopping ffmpeg (SIGINT) for clean mp4 finalize"
        kill -INT "$FFMPEG_PID" 2>/dev/null || true
        # Wait up to 5 s for ffmpeg to write moov.
        for _ in $(seq 1 10); do
            if ! kill -0 "$FFMPEG_PID" 2>/dev/null; then break; fi
            sleep 0.5
        done
        kill -KILL "$FFMPEG_PID" 2>/dev/null || true
    fi
    if [[ -f "$OUT" ]]; then
        SIZE=$(du -h "$OUT" | awk '{print $1}')
        echo "[rec] done size=$SIZE -> $OUT"
    fi
}
trap cleanup EXIT INT TERM

# h264_nvenc with preset p4 (medium). NVENC uses the dedicated encoder
# block on the GPU, so encode time is essentially free vs the renderer.
# -cq 23 = visually-lossless-ish quality.
#
# Fragmented mp4 flags so the file is ALWAYS playable, even if ffmpeg is
# killed mid-stream:
#   +frag_keyframe       — close a fragment at every keyframe
#   +empty_moov          — write moov atom at start with no samples (so
#                          headers are present from frame 0, not at end)
#   +default_base_moof   — broader player compatibility
# -g 30 = keyframe interval matches framerate (one keyframe per second).
ffmpeg -hide_banner -loglevel warning \
    -f x11grab -framerate 30 -video_size "${W}x${H}" \
    -i "${DISPLAY_NUM}+${X},${Y}" \
    -c:v h264_nvenc -preset p4 -cq 23 -pix_fmt yuv420p \
    -g 30 -profile:v high \
    -movflags +frag_keyframe+empty_moov+default_base_moof \
    -y "$OUT" &
FFMPEG_PID=$!

wait "$FFMPEG_PID"
