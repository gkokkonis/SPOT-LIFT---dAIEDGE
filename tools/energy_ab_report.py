#!/usr/bin/env python3
"""Aggregate the energy A/B CSV: print the table, write a bar-chart PNG."""
import argparse
import os
import sys

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO not in sys.path:
    sys.path.insert(0, _REPO)

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from applications import energy_ab


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=os.path.join(_REPO, "finaldocs", "metrics",
                                                  "naive_vs_ekf_timing.csv"))
    ap.add_argument("--out", default=os.path.join(_REPO, "finaldocs", "metrics",
                                                  "naive_vs_ekf_energy.png"))
    args = ap.parse_args()

    agg = energy_ab.aggregate(args.csv)
    print(energy_ab.format_table(agg))

    speeds = sorted({sp for (_, sp) in agg})
    fig, ax = plt.subplots(figsize=(7, 4))
    x = np.arange(len(speeds))
    w = 0.35
    naive = [agg.get(("naive", sp), {}).get("energy_j_mean", 0) for sp in speeds]
    ours = [agg.get(("ours", sp), {}).get("energy_j_mean", 0) for sp in speeds]
    ax.bar(x - w/2, naive, w, label="naive (blind + retries)", color="#c44")
    ax.bar(x + w/2, ours, w, label="ours (EKF/perception)", color="#4a4")
    ax.set_xticks(x); ax.set_xticklabels(speeds)
    ax.set_ylabel("energy per successful lift (J)")
    ax.set_title("Task-execution energy: naive vs ours")
    ax.legend()
    for sp in speeds:
        if ("naive", sp) in agg and ("ours", sp) in agg:
            red = energy_ab.pct_reduction(agg, sp)["energy_j"]
            i = speeds.index(sp)
            ax.text(i, max(naive[i], ours[i]) * 1.02, f"-{red:.0f}%",
                    ha="center", fontweight="bold")
    fig.tight_layout()
    fig.savefig(args.out, dpi=130)
    print(f"\nwrote {args.out}")


if __name__ == "__main__":
    main()
