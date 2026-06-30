#!/usr/bin/env python3
"""Trim the most recent V/B run out of the continuous NVENC session recording.

The recorder writes ONE mp4 for the whole session; this slices just the last
run's wall-clock window into a standalone clip (for the deliverable videos).

Same anchor/-WALL mapping as the grasp-run frame extractor:
  - logs/snapshots/debug/sim_*.anchor  → mp4 path + start_unix
  - logs/demo_session.log [s=N] [WALL] <unix>  → step→wall anchors for THIS run
  (the log is truncated each run, so its [WALL] lines bound the latest run).

Run AFTER a run finishes and BEFORE the next run starts.

Usage:
  python3 tools/trim_last_run.py --out finaldocs/ekf_hero.mp4 [--lead 1.5] [--tail 3.5]
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

THIS = Path(__file__).resolve()
ROOT = THIS.parent.parent
SNAP = ROOT / "logs" / "snapshots" / "debug"
LOG = ROOT / "logs" / "demo_session.log"
WALL_RE = re.compile(r"\[s=(\d+)\]\s+\[WALL\]\s+([\d.]+)")


def die(m):
    print(f"[trim] ERROR: {m}", file=sys.stderr); sys.exit(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--lead", type=float, default=1.5, help="seconds before first [WALL]")
    ap.add_argument("--tail", type=float, default=3.5, help="seconds after last [WALL]")
    a = ap.parse_args()

    anchors = sorted(SNAP.glob("sim_*.anchor"), key=lambda p: p.stat().st_mtime)
    if not anchors:
        die(f"no sim_*.anchor in {SNAP} — launch via scripts/start_isaac_sim_with_mcp.sh")
    meta = {}
    for line in anchors[-1].read_text().splitlines():
        if "=" in line:
            k, v = line.split("=", 1); meta[k.strip()] = v.strip()
    mp4 = meta.get("mp4", "")
    if not mp4 or not Path(mp4).exists() or Path(mp4).stat().st_size == 0:
        die(f"anchor {anchors[-1].name} → missing/empty mp4: {mp4!r}")
    start_unix = float(meta["start_unix"])

    walls = [(int(m.group(1)), float(m.group(2)))
             for line in LOG.read_text(errors="ignore").splitlines()
             if (m := WALL_RE.search(line))]
    if len(walls) < 2:
        die("need ≥2 [WALL] anchors in demo_session.log — did a full run happen?")
    w0 = min(w for _, w in walls)
    w1 = max(w for _, w in walls)
    ss = max(0.0, (w0 - start_unix) - a.lead)
    to = (w1 - start_unix) + a.tail
    dur = max(0.5, to - ss)

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
           "-ss", f"{ss:.3f}", "-i", mp4, "-t", f"{dur:.3f}",
           "-c:v", "libx264", "-preset", "fast", "-crf", "20",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
    print(f"[trim] mp4={Path(mp4).name} window=[{ss:.2f}s +{dur:.2f}s] -> {out}")
    try:
        subprocess.run(cmd, check=True)
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        die(f"ffmpeg failed: {e}")
    if not out.exists() or out.stat().st_size == 0:
        die("ffmpeg produced no output")
    mb = out.stat().st_size / (1024 * 1024)
    print(f"[trim] OK -> {out}  ({mb:.1f} MB, {dur:.1f}s)")


if __name__ == "__main__":
    main()
