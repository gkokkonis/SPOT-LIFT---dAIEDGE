#!/usr/bin/env bash
# Watch the repo for changes and rsync them to the Jetson in ~200 ms.
#
# Replaces VSCode Remote-SSH (which has glibc fights on JP5 ARM) and
# sshfs (too slow for grep across the project). With this running,
# saving a file on the desktop pushes it to the NX before you've
# alt-tabbed to the SSH terminal.
#
# Usage:
#   ./scripts/dev_sync.sh                       # uses defaults below
#   ./scripts/dev_sync.sh jetson@192.168.2.140  # override target
#
# Once-only setup:
#   sudo apt install inotify-tools
#   ssh-copy-id jetson@192.168.2.140   # passwordless rsync
set -euo pipefail

TARGET="${1:-jetson@192.168.1.5}"   # Jetson wired eth0 (WiFi fallback: jetson@192.168.2.140)
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REMOTE_DIR="${REMOTE_DIR:-/home/jetson/SPOT-ARM-REPOSITORY}"

EXCLUDES=(
  # Heavy build outputs / external deps
  --exclude='venv'
  --exclude='.cgn_venv'
  --exclude='.venv'
  --exclude='node_modules'
  --exclude='__pycache__'
  --exclude='*.pyc'
  --exclude='.pytest_cache'
  --exclude='.mypy_cache'

  # Local logs and recordings (Jetson regenerates its own)
  --exclude='logs/'
  --exclude='snapshots/'
  --exclude='**/*.mp4'
  --exclude='**/*.mov'
  --exclude='**/*.anchor'

  # Assets — Spot URDF + bucket USD ship in-repo, but campus_2.usd is
  # multi-GB and only the desktop's Isaac uses it.
  --exclude='assets/campus_2.usd'

  # Docs binaries
  --exclude='docs/*.docx'
  --exclude='docs/*.pdf'
  --exclude='docs/*.pptx'

  # SCM internals (the NX doesn't need git history)
  --exclude='.git/'

  # PointNet2 compiled custom ops: per-architecture artefacts. The desktop
  # ships x86_64 .so files in-tree; the Jetson compiles its own aarch64
  # via scripts/nx_compile_pointnet2_ops.sh. Excluding them keeps each
  # side's build from being clobbered by a sync from the other.
  --exclude='**/tf_ops/**/*.so'
  --exclude='**/tf_ops/**/*.cu.o'
)

ensure_remote_dir() {
  ssh -o BatchMode=yes "$TARGET" "mkdir -p '$REMOTE_DIR'"
}

push() {
  rsync -az --delete "${EXCLUDES[@]}" \
        "$REPO_ROOT/" "$TARGET:$REMOTE_DIR/" \
        2>&1 | grep -vE '^$|sending incremental|sent .* bytes|total size' || true
}

if ! command -v inotifywait >/dev/null 2>&1; then
  echo "[dev_sync] inotify-tools is missing. Install with:" >&2
  echo "  sudo apt install inotify-tools" >&2
  exit 1
fi

echo "[dev_sync] target=$TARGET remote_dir=$REMOTE_DIR"
ensure_remote_dir

echo "[dev_sync] initial sync…"
START=$(date +%s)
push
echo "[dev_sync] initial sync done in $(( $(date +%s) - START ))s"
echo "[dev_sync] watching $REPO_ROOT — Ctrl-C to stop"

# Coalesce rapid bursts of saves into one rsync. The 0.2 s timeout
# means a Save All in your editor produces one push, not N.
inotifywait -m -r -q \
  --exclude '(venv|\.cgn_venv|__pycache__|\.pyc|\.git/|logs/|snapshots/|\.mp4|\.mov|\.anchor)' \
  -e modify,create,delete,move \
  --format '%w%f' \
  "$REPO_ROOT" |
while read -r path; do
  # Debounce: drain any further events within 200 ms then push once.
  while read -r -t 0.2 _; do :; done
  printf '[dev_sync] %s  ->  ' "$(date '+%H:%M:%S')"
  TS=$(date +%s%N)
  push
  echo "synced in $(( ($(date +%s%N) - TS) / 1000000 )) ms"
done
