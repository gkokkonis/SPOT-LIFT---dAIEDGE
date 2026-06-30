#!/usr/bin/env python3
"""Build a versioned deliverable bundle: figures + deck + EL/EN speaker scripts.

Each run creates the NEXT folder finaldocs/deliverables/v<N>/ (self-contained):

    finaldocs/deliverables/v1/
        SPOT_dAIEDGE_M2.1.pptx
        SPOT_dAIEDGE_M2.1_script_EN.docx
        SPOT_dAIEDGE_M2.1_script_EL.docx
        assets/fig_opt.png  fig_energy.png  fig_ekf_arc.png  fig_loop.png
        manifest.txt

Versions are ordered v1, v2, v3, ... so every iteration is archived in sequence
(nothing is overwritten). Run this instead of the three sub-scripts directly.

Run: python3 tools/build_deliverables.py
"""
from __future__ import annotations

import datetime
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
BASE = ROOT / "finaldocs" / "deliverables"
SUBSCRIPTS = ("build_demo_figures.py", "build_demo_pptx.py", "build_demo_scripts.py")


def next_version() -> int:
    BASE.mkdir(parents=True, exist_ok=True)
    used = []
    for d in BASE.iterdir():
        if d.is_dir():
            m = re.fullmatch(r"v(\d+)", d.name)
            if m:
                used.append(int(m.group(1)))
    return max(used, default=0) + 1


def main() -> None:
    n = next_version()
    vdir = BASE / f"v{n}"
    assets = vdir / "assets"
    assets.mkdir(parents=True, exist_ok=True)

    env = dict(os.environ, DELIVER_DIR=str(vdir), DELIVER_ASSETS=str(assets))
    for script in SUBSCRIPTS:
        print(f"=== {script}  ->  v{n} ===")
        subprocess.run([sys.executable, str(TOOLS / script)], env=env, check=True)

    try:
        sha = subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"]).decode().strip()
    except Exception:
        sha = "unknown"
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    (vdir / "manifest.txt").write_text(
        "dAIEDGE Open Call - Milestone 2.1 - deliverable bundle\n"
        f"version : v{n}\n"
        f"built   : {ts}\n"
        f"git     : {sha}\n"
        "contents: SPOT_dAIEDGE_M2.1.pptx (15 slides; +energy-A/B +demo-video),\n"
        "          SPOT_dAIEDGE_M2.1_script_EN.docx, SPOT_dAIEDGE_M2.1_script_EL.docx,\n"
        "          assets/fig_opt.png, fig_energy.png, fig_energy_ab.png, fig_ekf_arc.png,\n"
        "          fig_loop.png, fig_dashboard.png\n",
        encoding="utf-8",
    )

    print(f"\n[deliverables] wrote {vdir.relative_to(ROOT)}")
    for p in sorted(vdir.rglob("*")):
        if p.is_file():
            print(f"  {p.relative_to(BASE)}  ({p.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
