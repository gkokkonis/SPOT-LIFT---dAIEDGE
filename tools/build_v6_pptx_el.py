#!/usr/bin/env python3
"""Greek deck = a faithful TRANSLATION of the official English deck.

Runs the exact same build_v6_pptx.py slide code, but every visible string is passed
through an EN→EL translation dictionary (tools/v6_el_translations.py). The result is
visually identical to the English deck (same layout, tables, charts, equations) with
Greek text. Data/units/filenames/equations that are not in the dictionary fall through
unchanged (which is correct — '454.3 ms', 'nx_fp16_ab.csv', 'x=[mass,stability]ᵀ').

The English deck stays the official version; this is its Greek twin.

Output:  finaldocs/deliverables/v6_final/SPOT_dAIEDGE_M2.1_EL.pptx
Run:     ./venv/bin/python tools/build_v6_pptx_el.py
"""
from __future__ import annotations
from pathlib import Path

import build_demo_pptx as D
import build_v6_pptx as V6

try:
    from v6_el_translations import TR
except Exception:
    TR = {}

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "finaldocs" / "deliverables" / "v6_final" / "SPOT_dAIEDGE_M2.1_EL.pptx"


def _t(s):
    """Translate s via TR, preserving its leading/trailing spaces."""
    if not isinstance(s, str) or not s.strip():
        return s
    el = TR.get(s)
    if el is None:
        el = TR.get(s.strip())
        if el is None:
            return s
    lead = s[:len(s) - len(s.lstrip(" "))]
    trail = s[len(s.rstrip(" ")):]
    return lead + el.strip(" ") + trail


def _tr_runs(runs):
    if not runs:
        return runs
    if isinstance(runs[0], dict):
        return [({**r, "text": _t(r["text"])} if "text" in r else r) for r in runs]
    return [[({**r, "text": _t(r["text"])} if "text" in r else r) for r in para] for para in runs]


def _tr_rows(rows):
    out = []
    for row in rows:
        nr = []
        for cell in row:
            if isinstance(cell, str):
                nr.append(_t(cell))
            elif isinstance(cell, tuple):
                nr.append((_t(cell[0]),) + tuple(cell[1:]))
            else:
                nr.append(cell)
        out.append(nr)
    return out


def main():
    _orig_text = D.text
    _orig_table = D.add_table

    def patched_text(slide, l, t, w, h, runs, **kw):
        return _orig_text(slide, l, t, w, h, _tr_runs(runs), **kw)

    def patched_table(slide, l, t, w, rows, col_w, **kw):
        return _orig_table(slide, l, t, w, _tr_rows(rows), col_w, **kw)

    # patch both the defining module (used by header/stat/chip/footer internals)
    # and the build_v6 namespace (its direct calls + local helpers like _kpi_quote)
    D.text = patched_text
    D.add_table = patched_table
    V6.text = patched_text
    V6.add_table = patched_table

    V6.OUT = OUT
    if not TR:
        print("[v6-el-deck] WARNING: empty translation table — output will be English.")
    V6.main()
    print(f"[v6-el-deck] wrote {OUT}  (translated strings available: {len(TR)})")


if __name__ == "__main__":
    main()
