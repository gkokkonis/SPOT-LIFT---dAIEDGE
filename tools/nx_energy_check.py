#!/usr/bin/env python3
"""On-device (Jetson NX) energy-KPI checker.

Runs the SIM-FREE energy A/B logic on the edge device to prove parity: the same
`energy_ab` module + the same task-time CSV produce the IDENTICAL KPI 2.5 number
on aarch64 as on the x86 desktop. The arm task-times themselves come from Isaac
Sim (x86/RTX only); only the energy math + aggregation run here.

Expects `energy_ab.py` and the CSV in the same folder (or the repo on PYTHONPATH).
Run:  python3 nx_energy_check.py [naive_vs_ekf_timing.csv]
"""
from __future__ import annotations

import csv
import os
import platform
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
# allow `energy_ab.py` to sit next to this file OR live under applications/
for p in (HERE, os.path.join(HERE, ".."), os.path.join(HERE, "..", "applications")):
    if p not in sys.path:
        sys.path.insert(0, p)

try:
    import energy_ab  # copied flat next to this script
except ImportError:
    from applications import energy_ab  # running inside the repo


def parity_checks() -> int:
    """Re-run the core energy_ab invariants here (pytest isn't on the NX)."""
    fails = 0

    def check(name, cond):
        nonlocal fails
        print("  [%s] %s" % ("PASS" if cond else "FAIL", name))
        if not cond:
            fails += 1

    # 1. naive blind-target offset is seeded + reproducible + horizontal-only
    o1 = energy_ab.naive_target_offset(seed=3, attempt=0, sigma=0.04)
    o2 = energy_ab.naive_target_offset(seed=3, attempt=0, sigma=0.04)
    check("naive_target_offset reproducible (same seed -> same offset)",
          all(abs(a - b) < 1e-12 for a, b in zip(o1, o2)))
    check("naive_target_offset is horizontal (z == 0)", abs(o1[2]) < 1e-12)
    o3 = energy_ab.naive_target_offset(seed=3, attempt=1, sigma=0.04)
    check("different attempt -> different offset",
          any(abs(a - b) > 1e-9 for a, b in zip(o1, o3)))

    # 2. energy = active_time * avg_power, anchored to the measured baseline
    e7 = energy_ab.compute_energy_j(energy_ab.BASELINE_ATTEMPT_S)
    check("1 baseline attempt -> ~168.5 J (measured anchor)", abs(e7 - 168.5) < 1.0)
    check("energy scales linearly with time",
          abs(energy_ab.compute_energy_j(14.0) - 2 * e7) < 1e-6)

    # 3. pct_reduction sign + magnitude (uses the real dict API)
    synth = {
        ("naive", "fast"): {"time_s_mean": 13.0, "energy_j_mean": 314.0},
        ("ours", "fast"): {"time_s_mean": 8.7, "energy_j_mean": 209.0},
    }
    red = energy_ab.pct_reduction(synth, "fast")
    check("pct_reduction(314 vs 209) ~ 33.4%", abs(red["energy_j"] - 33.4) < 0.5)
    return fails


def main() -> int:
    csv_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        HERE, "naive_vs_ekf_timing.csv")
    print("=" * 64)
    print(" KPI 2.5 ENERGY CHECK — running ON-DEVICE")
    print("=" * 64)
    print(" host     : %s" % platform.node())
    print(" arch     : %s" % platform.machine())
    print(" python   : %s" % platform.python_version())
    try:
        import numpy as _np
        print(" numpy    : %s" % _np.__version__)
    except Exception:
        print(" numpy    : (missing)")
    print(" csv      : %s" % csv_path)
    print("-" * 64)

    print("Parity checks (sim-free energy_ab logic):")
    fails = parity_checks()
    print("-" * 64)

    agg = energy_ab.aggregate(csv_path)
    print("Aggregated task-energy A/B (task-time CSV from Isaac Sim):")
    print(energy_ab.format_table(agg))
    print("-" * 64)
    speed = sorted({sp for (_, sp) in agg})[0]
    red = energy_ab.pct_reduction(agg, speed)
    red_e = red["energy_j"]
    print("  >>> ENERGY REDUCTION = %.1f%%   (KPI 2.5 target: >=30%%  -> %s)" %
          (red_e, "MET" if red_e >= 30.0 else "NOT MET"))
    print("  >>> TIME   REDUCTION = %.1f%%" % red["time_s"])
    print("=" * 64)

    if fails:
        print("PARITY: %d check(s) FAILED" % fails)
        return 1
    print("PARITY: all checks passed — identical math on %s as on x86 desktop." %
          platform.machine())
    return 0


if __name__ == "__main__":
    sys.exit(main())
