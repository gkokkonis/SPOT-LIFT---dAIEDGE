"""Extract a still PNG from the most recent sim recording at a given sim_step.

Replaces the per-frame PNG capture we used to do inside spot_setup.py.
Cheaper to record once with NVENC and slice frames out on demand than to
stall the renderer per frame.

Usage:
    python tools/extract_frame.py <sim_step> [out.png]

Example:
    python tools/extract_frame.py 600
    # -> /tmp/frame_s000600.png pulled from logs/snapshots/debug/sim_*.mp4

Lookup chain:
    sim_step -> nearest "[s=NNNNNN] [WALL] <unix_t>" line in
                logs/demo_session.log
             -> seek = wall_t - start_unix (from sim_*.anchor)
             -> ffmpeg -ss <seek> -frames:v 1
"""
import re
import sys
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SNAP_DIR = ROOT / "logs/snapshots/debug"
LOG = ROOT / "logs/demo_session.log"


def load_anchor():
    anchors = sorted(SNAP_DIR.glob("sim_*.anchor"), key=lambda p: p.stat().st_mtime)
    if not anchors:
        sys.exit("No sim_*.anchor in logs/snapshots/debug/ — was the sim "
                 "launched via scripts/start_isaac_sim_with_mcp.sh?")
    meta = {}
    for line in anchors[-1].read_text().splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            meta[k.strip()] = v.strip()
    return float(meta["start_unix"]), meta["mp4"]


def find_nearest_wall(target_step):
    if not LOG.exists():
        sys.exit(f"{LOG} missing — start the demo at least once before extracting.")
    pat = re.compile(r"\[s=(\d+)\]\s+\[WALL\]\s+([\d.]+)")
    best = None
    for line in LOG.read_text(errors="ignore").splitlines():
        m = pat.search(line)
        if not m:
            continue
        step = int(m.group(1))
        wall = float(m.group(2))
        if best is None or abs(step - target_step) < abs(best[0] - target_step):
            best = (step, wall)
    if best is None:
        sys.exit("No [WALL] anchor lines in logs/demo_session.log. Has a "
                 "demo run completed since the recorder code was added?")
    return best


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: extract_frame.py <sim_step> [out.png]")
    target = int(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(f"/tmp/frame_s{target:06d}.png")

    start_unix, mp4 = load_anchor()
    step, wall = find_nearest_wall(target)
    offset = max(0.0, wall - start_unix)
    print(f"[extract] target=s{target:06d} nearest=s{step:06d}  "
          f"offset={offset:.2f}s  mp4={mp4}")

    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "warning",
           "-y", "-ss", f"{offset:.3f}", "-i", mp4,
           "-frames:v", "1", str(out)]
    subprocess.run(cmd, check=True)
    print(f"[extract] saved {out}")


if __name__ == "__main__":
    main()
