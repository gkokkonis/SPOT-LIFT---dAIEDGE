import os
import sys

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

import numpy as np
from applications import energy_ab


# --- Task 1: seeded naive blind-targeting noise -------------------------------

def test_naive_offset_is_reproducible_for_same_seed_and_attempt():
    a = energy_ab.naive_target_offset(seed=7, attempt=0, sigma=0.05)
    b = energy_ab.naive_target_offset(seed=7, attempt=0, sigma=0.05)
    assert np.allclose(a, b)


def test_naive_offset_differs_across_attempts():
    a = energy_ab.naive_target_offset(seed=7, attempt=0, sigma=0.05)
    b = energy_ab.naive_target_offset(seed=7, attempt=1, sigma=0.05)
    assert not np.allclose(a, b)


def test_naive_offset_is_horizontal_only():
    off = energy_ab.naive_target_offset(seed=3, attempt=2, sigma=0.05)
    assert off.shape == (3,)
    assert off[2] == 0.0  # no vertical error — naive misses laterally, not in Z


def test_naive_offset_scales_with_sigma():
    rng_small = [energy_ab.naive_target_offset(seed=s, attempt=0, sigma=0.01)
                 for s in range(200)]
    rng_big = [energy_ab.naive_target_offset(seed=s, attempt=0, sigma=0.10)
               for s in range(200)]
    std_small = np.std([o[0] for o in rng_small])
    std_big = np.std([o[0] for o in rng_big])
    assert std_big > std_small * 3


# --- Task 2: energy = time x avg-power ----------------------------------------

def test_energy_is_time_times_avg_power():
    e = energy_ab.compute_energy_j(active_time_s=10.0, avg_power_w=24.0)
    assert e == 240.0


def test_energy_uses_default_power_constant():
    # default avg power derived from the measured ~168.5 J single-attempt baseline
    e = energy_ab.compute_energy_j(active_time_s=energy_ab.BASELINE_ATTEMPT_S)
    assert abs(e - 168.5) < 1.0


# --- Task 3: CSV row writer ---------------------------------------------------

def test_write_run_row_creates_header_then_appends(tmp_path):
    path = tmp_path / "runs.csv"
    energy_ab.write_run_row(str(path), {
        "mode": "naive", "speed": "fast", "seed": 1,
        "attempts": 3, "time_s": 21.0, "energy_j": 504.0, "success": True,
    })
    energy_ab.write_run_row(str(path), {
        "mode": "ours", "speed": "fast", "seed": 1,
        "attempts": 1, "time_s": 7.0, "energy_j": 168.5, "success": True,
    })
    lines = path.read_text().strip().splitlines()
    assert lines[0] == "mode,speed,seed,attempts,time_s,energy_j,success"
    assert len(lines) == 3            # header + 2 rows
    assert lines[1].startswith("naive,fast,1,3,")


# --- Task 4: aggregation + % reduction ----------------------------------------

def test_aggregate_means_and_pct_reduction(tmp_path):
    path = tmp_path / "runs.csv"
    for t in (20.0, 22.0):   # naive/fast: mean 21
        energy_ab.write_run_row(str(path), {
            "mode": "naive", "speed": "fast", "seed": 0, "attempts": 3,
            "time_s": t, "energy_j": energy_ab.compute_energy_j(t), "success": True})
    for t in (6.0, 8.0):     # ours/fast: mean 7
        energy_ab.write_run_row(str(path), {
            "mode": "ours", "speed": "fast", "seed": 0, "attempts": 1,
            "time_s": t, "energy_j": energy_ab.compute_energy_j(t), "success": True})

    agg = energy_ab.aggregate(str(path))
    naive = agg[("naive", "fast")]
    ours = agg[("ours", "fast")]
    assert abs(naive["time_s_mean"] - 21.0) < 1e-6
    assert abs(ours["time_s_mean"] - 7.0) < 1e-6
    # energy reduction ours vs naive = (21-7)/21 = 66.7%
    red = energy_ab.pct_reduction(agg, speed="fast")
    assert abs(red["energy_j"] - 66.666) < 0.1
    assert abs(red["time_s"] - 66.666) < 0.1


# --- Task 11: report text table -----------------------------------------------

def test_format_table_has_a_row_per_condition(tmp_path):
    path = tmp_path / "runs.csv"
    for t in (20.0, 22.0):
        energy_ab.write_run_row(str(path), {"mode": "naive", "speed": "fast",
            "seed": 0, "attempts": 3, "time_s": t,
            "energy_j": energy_ab.compute_energy_j(t), "success": True})
    for t in (6.0, 8.0):
        energy_ab.write_run_row(str(path), {"mode": "ours", "speed": "fast",
            "seed": 0, "attempts": 1, "time_s": t,
            "energy_j": energy_ab.compute_energy_j(t), "success": True})
    agg = energy_ab.aggregate(str(path))
    txt = energy_ab.format_table(agg)
    assert "naive" in txt and "ours" in txt
    assert "66.7" in txt or "66.6" in txt   # reduction printed
