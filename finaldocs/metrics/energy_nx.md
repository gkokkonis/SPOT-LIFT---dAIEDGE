# KPI 2.5 — Real NX Energy Measurement

> **⚠️ CORRECTION (2026-06-03) — read first.** This file's original conclusion
> ("30 % energy target MET via 38 % saving") is **WITHDRAWN**. The 38 % is a
> **NX-vs-desktop** number (two different devices); the official KPI 2.5 energy
> target is an **A/B on the *same* target device** (baseline vs optimised). Under
> that definition the energy target is **NOT met**: the on-device naive→EKF A/B is
> energy-neutral (±3.4 %) and FP16 trims only ~16 % of inference energy (≈0 % of the
> overhead-bound full cycle). The *measurements* below (6.48 J/inference, P_idle/
> P_load, the brain CSVs) are valid and retained as evidence; only the **30 %-MET
> verdict** is wrong. Authoritative: `KPI_VALIDATION_REPORT.md` §2.5.

Measured live on Jetson Xavier NX (host `jetson-x`, 192.168.2.140) on 2026-06-02
via `jtop` total-board power (`j.power["tot"]["power"]`, rail name `VDD_IN`, mW).
Same power key the project KPI harness (`applications/ros2/kpi_logger_node.py`,
`Power TOT`) reads. GENTLE-MODE: no containers restarted/rebuilt; inference load
was driven inside the **already-running** `spot_graspnet` container via
`docker exec`; only `/tmp` written on the NX.

## Two distinct energy quantities (do not conflate)

KPI 2.5 as documented (`docs/kpi_math_summary.md:218-228`) is the **same-brain SoC
power comparison: NX vs desktop**. There is also a **GraspNet inference energy**
number, which this run adds fresh. Both reported below.

---

## A. GraspNet inference energy on NX (NEW — measured by me, live)

Method: host jtop sampler (total board W, ~1 Hz effective — jtop daemon updates
~1/s) running while a fresh `GraspInfer` ran warm `infer_topk(2048x3 float32,
k=5)` calls inside the live `spot_graspnet` container. FP16=OFF, XLA=OFF
(`[tf_vram_guard] fp16=False xla=False`). NOTE: a *second* TF session sharing the
GPU with the already-running node — a worst-case (contended) condition, not
best-case. Two runs: run2 (30 infers, n=6 power samples) and run3 (40 infers,
**n=21 power samples, wide window** — canonical). Numbers below are run3.

| Quantity | Value (run3, n=21) | (run2 cross-check) |
|---|---|---|
| P_idle (board, node loaded, no inference) | **4.86 W** (median 4.83, range 4.52–5.31; n=10) | 5.38 W |
| P_load (board, during inference) | **12.11 W** (median 12.08, range 11.35–12.74, sd 0.43) | 12.78 W |
| Rail VDD_CPU_GPU_CV during load | 5.72 W | 6.48 W |
| Rail VDD_SOC during load | 2.41 W | 2.37 W |
| Inference latency (warm, in-container) | mean **545 ms**, median 535 ms, min 509, max 670 (n=40) | 532 ms (n=30) |
| Energy / inference (total board × t) | **6.48 J** @ median 535 ms; **5.77 J** @ journal 476 ms | 6.7–6.8 J |
| Marginal energy / inference ((P_load−P_idle)×t) | **3.45–3.88 J** | ~3.9 J |
| Round-trip energy @ 816 ms (total board) | **~9.88 J** | — |

Cross-checks vs journal (`docs/journal.md:160-175`):
- Cold GraspInfer load measured 24–39 s (ctor 23.8 s) ≈ journal "33 s". ✓
- Warm inference 532 ms (contended) ≈ journal "476 ms steady-state" (3.7× the
  129 ms RTX 5080). My number is slightly higher only because of the 2nd-session
  GPU contention. ✓
- Live `spot_graspnet` node's own logs this session: warm clouds at 563 ms /
  629 ms (`docker logs spot_graspnet`). ✓

Raw evidence:
- Power timeseries: `kpi_validation/metrics/nx_power_timeseries_run3.csv` (canonical),
  `kpi_validation/metrics/nx_power_timeseries.csv` (run2)
- Inference log + markers: `kpi_validation/metrics/nx_cgn_load_run3.log` (canonical),
  `kpi_validation/metrics/nx_cgn_load.log` (run2)
- Analyzer: `kpi_validation/tools/analyze_nx_energy.py`

---

## B. Brain (EKF decision) energy: NX vs desktop — the documented KPI 2.5

This is the apples-to-apples "same brain algorithm" comparison. Both sides run the
identical `Brain` class over synthetic `demo_driver.py` grasp cycles; NX power is
real jtop SoC, desktop is CPU%×55 W-TDP estimate.

Source CSVs (reproduced/verified by me):
- NX:      `logs/kpi_20260519T122851.csv` (backend=jetson, jtop) — copied to
  `kpi_validation/metrics/kpi_nx_brain_energy_historical_20260519.csv`
- Desktop: `logs/kpi_desktop_20260519T153542.csv` (backend=desktop_tdp55)

| Metric | NX (jtop SoC) | Desktop (CPU%×55 W) | NX / Desktop |
|---|---|---|---|
| Mean power | 4.77 W | 8.44 W | 56.5 % |
| Mean energy / grasp cycle | **161.85 J** (n=8 clean) | **260.87 J** (n=9 tight block) | 62.0 % |
| Wall / cycle | ~34 s | ~31 s | comparable |
| Decision label | PROCEED always | PROCEED always | identical |

**Energy saving per grasp = 38.0 %** (1 − 161.85/260.87). Desktop median over all
32 clean cycles = 261.64 J → 38.1 % saving (robust to outlier exclusion).

NX ≤ 0.70 × desktop → threshold = 0.70 × 260.87 = **182.6 J**; NX 161.85 J is below
it. **But this is the WRONG comparison for KPI 2.5** (it is NX-vs-desktop, not an
on-device baseline-vs-optimised A/B), so it does **not** satisfy the official 30 %
target. It reproduces the journal's retired "38 %" figure (`docs/journal.md:331-371`),
which is exactly why that figure was retired.

---

## Honest apples-to-apples caveats

1. **Desktop energy is an estimate, NX is real.** Desktop = CPU%×55 W TDP (RAPL/
   turbostat needed sudo, which the original run skipped — `docs/journal.md:368`).
   NX = real VDD_IN board power. A real desktop RAPL number would likely make the
   saving *larger* (single-thread brain on a 24-core CPU under-represents package
   power), so 38 % is a conservative floor for the brain comparison.
2. **Section A vs B measure different things.** B is the full ~30 s decision cycle
   energy. A is per single GraspNet forward pass. They are complementary, not the
   same quantity.
3. **Section A used a 2nd contended TF session** (GENTLE-MODE: could not stop the
   live node). Real single-session inference energy would be ≤ what is reported.

## Verdict

Obtained a **real NX energy number** (Section A: **6.48 J/inference**, P_idle
4.86 W, P_load 12.11 W, n=21 power samples over a 21.8 s inference window; Section
B: 161.85 J/grasp-cycle brain). The 30 % energy target is **NOT met** under the
official on-device A/B definition — the 38 % brain figure is NX-vs-desktop (wrong
comparison) and the on-device A/B (naive vs EKF) is energy-neutral. KPI 2.5
latency side independently corroborated (545 ms warm inference ≈ journal 476 ms;
round-trip 816 ms documented → ~9.88 J/round-trip on the NX board).
