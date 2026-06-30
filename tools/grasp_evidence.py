#!/usr/bin/env python3
"""Pair V-flow grasp FRAMES with their LOG lines into one evidence bundle.

Why: logs alone leave us guessing ("does a clean lift actually carry the
cube?"); a frame alone has no numbers. This pairs both at every decision-
critical moment so a frame is never naked and a number never pictureless.

Zero runtime cost — heeds the EKF lesson (do NOT capture inside the physics
loop). It runs POST-run: reads logs/demo_session.log for the key moments of the
last V press, pulls the matching viewport frame from the already-running NVENC
recording via tools/extract_frame.py, names each frame by its numbers, and
writes a manifest.md pairing every frame to its log slice into
logs/grasp_runs/<ts>/ (kept per-run so runs can be diffed).

Key moments captured (from the log markers, no guessing):
  END V_DESCEND · grab instant (FixedJoint) · END V_GRASP · mid+END V_LIFT ·
  END V_HOLD · any [FORCED_SLIP]/[V][REGRASP] event · any had_cube=False miss.

Usage:
    python3 tools/grasp_evidence.py                 # -> logs/grasp_runs/<ts>/
    python3 tools/grasp_evidence.py --ts mylabel
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "logs" / "demo_session.log"
EXTRACT = ROOT / "tools" / "extract_frame.py"

_STEP = r"\[s=(\d+)\]"


def parse(lines):
    phase_start, ends = {}, {}
    grabs, events = [], []
    had, had_step = None, None
    end_pat = re.compile(
        _STEP + r"\s+\[END (V_\w+)\s*\].*?dist=([\d.]+)m\s+hxy=([\d.]+)\s+"
        r"finger_above_cube=([+-][\d.]+)")
    for ln in lines:
        m = re.search(_STEP + r"\s+\[DEMO\] -> (V_\w+)", ln)
        if m:
            phase_start.setdefault(m.group(2), int(m.group(1)))  # first entry
        m = end_pat.search(ln)
        if m:
            ends[m.group(2)] = dict(step=int(m.group(1)), dist=float(m.group(3)),
                                    hxy=float(m.group(4)), above=float(m.group(5)))
        m = re.search(_STEP + r"\s+\[GRIP\] FixedJoint formed.*?offset \(local\) = \(([^)]*)\)", ln)
        if m:
            grabs.append(dict(step=int(m.group(1)), offset=m.group(2)))
        m = re.search(_STEP + r".*had_cube=(True|False)", ln)
        if m:
            had, had_step = (m.group(2) == "True"), int(m.group(1))
        m = re.search(_STEP + r"\s+(\[FORCED_SLIP\].*|\[V\]\[REGRASP\].*|.*GRASP MISSED.*)", ln)
        if m:
            events.append(dict(step=int(m.group(1)), text=m.group(2).strip()))
    return phase_start, ends, grabs, events, had, had_step


def log_slice(lines, step, span=45):
    """All log lines whose [s=N] is within +/-span steps of `step`."""
    out = []
    for ln in lines:
        m = re.search(_STEP, ln)
        if m and abs(int(m.group(1)) - step) <= span and "[WALL]" not in ln:
            out.append(ln.rstrip())
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ts", default=None, help="run label (default: timestamp)")
    ap.add_argument("--frames-dir", default=None,
                    help="dir of CLEAN viewport-render frames (s<step>_<phase>.png) "
                         "captured by the demo via RUNNER._evidence_dir. Preferred "
                         "over slicing the x11grab recording (which catches overlay "
                         "windows like the editor).")
    args = ap.parse_args()
    frames_dir = Path(args.frames_dir) if args.frames_dir else None
    if not LOG.exists():
        sys.exit(f"{LOG} missing — run a V demo first.")
    lines = LOG.read_text(errors="ignore").splitlines()
    phase_start, ends, grabs, events, had, had_step = parse(lines)
    had_str = "?" if had is None else ("True" if had else "False")

    moments = []
    for ph in ("V_DESCEND", "V_GRASP", "V_LIFT", "V_HOLD"):
        if ph in ends:
            e = ends[ph]
            moments.append(dict(key=f"END_{ph}", step=e["step"],
                                tags={"dist": e["dist"], "above": e["above"]},
                                desc=f"END {ph}  (dist={e['dist']:.3f}m, "
                                     f"finger_above_cube={e['above']:+.3f}m)"))
    if "V_LIFT" in phase_start and "V_LIFT" in ends:
        mid = (phase_start["V_LIFT"] + ends["V_LIFT"]["step"]) // 2
        moments.append(dict(key="MID_V_LIFT", step=mid, tags={},
                            desc="mid V_LIFT — did the cube rise WITH the finger?"))
    for i, g in enumerate(grabs):
        moments.append(dict(key=f"GRAB{i+1}", step=g["step"], tags={},
                            desc=f"grab instant — FixedJoint formed, "
                                 f"fngr-cube offset(local)=({g['offset']})"))
    for i, ev in enumerate(events):
        moments.append(dict(key=f"EVENT{i+1}", step=ev["step"], tags={},
                            desc=f"event — {ev['text']}"))

    ts = args.ts or time.strftime("%Y%m%dT%H%M%S")
    outdir = ROOT / "logs" / "grasp_runs" / ts
    outdir.mkdir(parents=True, exist_ok=True)

    man = [f"# Grasp evidence — run `{ts}`", "",
           f"**Outcome: had_cube={had_str}**"
           + (f" (set at s={had_step:06d})" if had_step is not None else ""),
           "",
           "Each moment below pairs the viewport FRAME with its LOG slice. "
           "Frames are sliced post-run from the NVENC recording (free).", ""]
    made = 0
    for mo in sorted(moments, key=lambda x: x["step"]):
        fname = f"s{mo['step']:06d}_{mo['key']}"
        for k, v in mo["tags"].items():
            fname += f"_{k}{v:+.3f}" if k == "above" else f"_{k}{v:.3f}"
        fname += f"_hadcube{had_str}.png"
        out = outdir / fname
        ok, src, err = False, "", ""
        # Prefer a CLEAN viewport-render frame (sim only, no editor overlay).
        if frames_dir and frames_dir.is_dir():
            cand = sorted(frames_dir.glob(f"s{mo['step']:06d}_*.png"))
            if cand:
                shutil.copy(cand[0], out)
                ok, src = out.exists(), "clean viewport render"
        # Fall back to slicing the x11grab recording (may show overlay windows).
        if not ok:
            r = subprocess.run([sys.executable, str(EXTRACT), str(mo["step"]), str(out)],
                               capture_output=True, text=True)
            ok, src, err = out.exists(), "x11grab recording", (r.stderr or r.stdout)
        made += int(ok)
        man.append(f"## {mo['desc']}")
        man.append(f"step **s{mo['step']:06d}**  ·  source: {src or 'n/a'}")
        man.append(f"![{fname}]({fname})" if ok
                   else f"_frame FAILED: {err.strip()[:160]}_")
        man.append("")
        man.append("```log")
        man.extend(log_slice(lines, mo["step"]) or ["(no log lines near this step)"])
        man.append("```")
        man.append("")
    (outdir / "manifest.md").write_text("\n".join(man))
    print(f"[evidence] {outdir}/manifest.md  ({made}/{len(moments)} frames)")
    for mo in sorted(moments, key=lambda x: x["step"]):
        print(f"  s{mo['step']:06d}  {mo['key']:14s} {mo['desc'][:70]}")


if __name__ == "__main__":
    main()
