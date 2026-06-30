"""Pure (sim-free) logic for the naive-vs-EKF energy A/B experiment.

Kept free of Isaac Sim imports so it is unit-testable with plain pytest.
See docs/superpowers/specs/2026-06-13-naive-vs-ekf-energy-ab-design.md
"""
from __future__ import annotations

import csv
import os
import numpy as np


# --- naive blind-targeting noise ---------------------------------------------

def naive_target_offset(seed: int, attempt: int, sigma: float) -> np.ndarray:
    """Random horizontal blind-targeting error for the naive grasp.

    A perception-less controller guesses the cube pose; the guess is off by a
    fresh random amount each attempt. Error is horizontal only (x, y) — the
    floor height is known, the lateral position is what's uncertain.

    Reproducible: same (seed, attempt) -> same offset, so a whole batch can be
    replayed. Returns a body-frame (3,) array in metres, z always 0.
    """
    rng = np.random.default_rng((int(seed), int(attempt)))
    dx, dy = rng.normal(0.0, float(sigma), size=2)
    return np.array([dx, dy, 0.0])


# --- energy = time x avg-power ------------------------------------------------

# Average arm power (W) during motion. Derived ONCE from the measured steady-
# state single-attempt energy (~168.5 J, finaldocs/metrics/ekf_vs_naive_
# ablation_summary.csv) over the measured single-attempt active time below.
# Refined in the calibration task (Task 9) from a real ours/fast baseline run.
BASELINE_ATTEMPT_S = 7.0          # measured single-attempt active time (placeholder until Task 9)
AVG_ARM_POWER_W = 168.5 / BASELINE_ATTEMPT_S   # ~24.07 W


def compute_energy_j(active_time_s: float, avg_power_w: float = AVG_ARM_POWER_W) -> float:
    """Task-execution energy as active_time x average arm power.

    Energy = Power x Time. Arm power in motion is ~constant, so total active
    time (across ALL retries) x avg power is a defensible mechanical-energy
    proxy. Disclosed as an approximation in the deck.
    """
    return float(active_time_s) * float(avg_power_w)


# --- per-run CSV I/O ----------------------------------------------------------

CSV_COLUMNS = ["mode", "speed", "seed", "attempts", "time_s", "energy_j", "success"]


def write_run_row(csv_path: str, row: dict) -> None:
    """Append one run's result, writing the header if the file is new."""
    new = not os.path.exists(csv_path) or os.path.getsize(csv_path) == 0
    os.makedirs(os.path.dirname(os.path.abspath(csv_path)), exist_ok=True)
    with open(csv_path, "a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        if new:
            w.writeheader()
        w.writerow({k: row[k] for k in CSV_COLUMNS})


def _read_rows(csv_path: str) -> list[dict]:
    with open(csv_path, newline="") as fh:
        return list(csv.DictReader(fh))


# --- aggregation --------------------------------------------------------------

def aggregate(csv_path: str) -> dict:
    """Group rows by (mode, speed); return mean/std of numeric fields + n + success rate."""
    rows = _read_rows(csv_path)
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault((r["mode"], r["speed"]), []).append(r)

    out: dict[tuple, dict] = {}
    for key, rs in groups.items():
        def col(name):
            return np.array([float(r[name]) for r in rs])
        succ = np.array([str(r["success"]).lower() == "true" for r in rs])
        out[key] = {
            "n": len(rs),
            "success_rate": float(succ.mean()),
            "attempts_mean": float(col("attempts").mean()),
            "time_s_mean": float(col("time_s").mean()),
            "time_s_std": float(col("time_s").std()),
            "energy_j_mean": float(col("energy_j").mean()),
            "energy_j_std": float(col("energy_j").std()),
        }
    return out


def pct_reduction(agg: dict, speed: str) -> dict:
    """Percent reduction of ours vs naive at a given speed, for time_s and energy_j."""
    naive = agg[("naive", speed)]
    ours = agg[("ours", speed)]
    out = {}
    for field in ("time_s", "energy_j"):
        n = naive[f"{field}_mean"]
        o = ours[f"{field}_mean"]
        out[field] = (n - o) / n * 100.0 if n else 0.0
    return out


def format_table(agg: dict) -> str:
    """Human-readable summary table + ours-vs-naive reduction per speed."""
    lines = [f"{'mode/speed':<12} {'n':>3} {'succ':>5} {'att':>5} "
             f"{'time_s':>8} {'energy_J':>9}"]
    for (mode, speed), s in sorted(agg.items()):
        lines.append(f"{mode+'/'+speed:<12} {s['n']:>3} {s['success_rate']*100:>4.0f}% "
                     f"{s['attempts_mean']:>5.1f} {s['time_s_mean']:>8.2f} "
                     f"{s['energy_j_mean']:>9.0f}")
    for speed in sorted({sp for (_, sp) in agg}):
        if ("naive", speed) in agg and ("ours", speed) in agg:
            red = pct_reduction(agg, speed)
            lines.append(f"-> {speed}: ours vs naive  time -{red['time_s']:.1f}%  "
                         f"energy -{red['energy_j']:.1f}%")
    return "\n".join(lines)
