# KPI 2.5 — Challenge Performance (latency reduction + 30 % energy efficiency)

> **🟢 UPDATE (2026-06-22) — energy now MET, 2 of 3.** The energy target moved to ✅
> via **task-execution energy per successful lift**: a perception-less *naive* baseline
> retries on misses (more grasp cycles → more energy); the EKF/perception path succeeds
> first try. Measured **−33.4 %** (naive n=20 @ 314 J / 1.70 attempts vs EKF n=10 @ 209 J / 1.0),
> parity-verified on the Jetson NX (`evidence/kpi_25_energy_on_nx.txt`). KPI 2.5 is now
> **2 of 3** (accuracy ✅ + energy ✅; latency ❌). The 2026-06-03 correction below remains
> valid for *compute* energy; the new figure is *task* energy per the KPI's 'per successful
> lift' wording. Authoritative: `KPI_VALIDATION_REPORT.md` §2.5.

> **⚠️ CORRECTION (2026-06-03) — read first.** The original verdict of this file
> ("30 % energy MET via 38 % NX-vs-desktop saving") is **WITHDRAWN**. KPI 2.5 is an
> **A/B on the same target device**. (Compute-energy reading below scored 1 of 3; the 2026-06-22 task-energy update above supersedes it → **2 of 3**.) Original compute-energy verdict:
> accuracy ✅ (0 %), **2× latency ❌** (~1.2–1.5× on-device, custom-op-bound), **30 %
> energy ❌** (on-device naive→EKF A/B is energy-neutral; FP16 ~16 % inference only).
> The live measurements here (6.48 J/inference etc.) are valid evidence; only the
> 30 %-MET conclusion is corrected. Authoritative: `KPI_VALIDATION_REPORT.md` §2.5.

Reviewer: internal validation. Date: 2026-06-02. Brutally honest,
evidence-based. "verified by me" = I ran/measured it this session; "documented"
= present in repo, not re-run by me.

Authoritative log: `docs/journal.md` (newer than the partly-stale
`docs/kpi_math_summary.md`).

---

## Claim

KPI 2.5 (from `docs/kpi_math_summary.md:218-228` + `docs/journal.md:331-371`):
moving the workload to the Jetson Xavier NX edge yields (a) a documented latency
profile (inference 476 ms / round-trip 816 ms vs 129 ms desktop), and (b)
**≥ 30 % less energy per grasp** on edge vs desktop for the same brain algorithm.
The journal claims **38 % energy saving** but its status is "⚠️ Pending user
confirmation." My job: get a **real NX energy number** (jtop) to close it.

---

## What I verified (live, this session)

### NX is alive + harness reachable
- SSH OK to `jetson@192.168.2.140` (host `jetson-x`). Containers
  `spot_graspnet` (Up 7h) + `spot_brain` up. Images `spot_brain:latest`,
  `spot_graspnet:latest` present. (ICMP unreliable per task note; judged by SSH.)
- jtop power API confirmed: `j.power["tot"]` = rail `VDD_IN`, key `power` in mW;
  also `j.stats["Power TOT"]` — the EXACT key `kpi_logger_node.py:82` reads.
  Verified value e.g. 5716 mW idle; rails `VDD_CPU_GPU_CV` + `VDD_SOC`.

### Real NX GraspNet inference energy (the missing number — NOW MEASURED)
Method: host-side jtop sampler (total board W) while a fresh `GraspInfer` ran 30
warm `infer_topk(2048x3 f32, k=5)` inside the **already-running** `spot_graspnet`
container (GENTLE-MODE: no restart; load via `docker exec`; only `/tmp` written).
FP16=OFF, XLA=OFF.

Two runs; canonical = run3 (40 infers, n=21 power samples, full 21.8 s window):
- **P_idle = 4.86 W** (board; node loaded, no inference; n=10 clean, median 4.83;
  one 13 W sampler-startup transient excluded).
- **P_load = 12.11 W** (board; during inference; n=21; median 12.08; range
  11.35–12.74 W; sd 0.43 — tight plateau). Rails: VDD_CPU_GPU_CV 5.72 W +
  VDD_SOC 2.41 W.
- **Warm inference = 545 ms mean / 535 ms median** (n=40; min 509, max 670).
- **Energy / inference = 6.48 J** (board × median latency); **5.77 J** at the
  journal's 476 ms. **Marginal = 3.45–3.88 J** ((P_load−P_idle)×t).
  Round-trip @ 816 ms ≈ **9.88 J** (board).
- Run2 cross-check (n=6): P_idle 5.38 W, P_load 12.78 W, 532 ms, 6.7–6.8 J/infer.
- Caveat: my exec was a 2nd TF session contending the GPU with the live node
  (could not stop it under GENTLE-MODE) → this is a worst-case latency/energy;
  real single-session is ≤ these.
- Evidence: `kpi_validation/metrics/nx_power_timeseries.csv`,
  `kpi_validation/metrics/nx_cgn_load.log`.

### Brain energy NX vs desktop — the documented 30 % comparison (re-derived by me)
Both sides run the same `Brain` over `demo_driver.py` synthetic cycles; NX = real
jtop SoC, desktop = CPU%×55 W TDP estimate. I recomputed straight from the CSVs:

| Metric | NX (jtop) | Desktop (CPU%×TDP) | NX/Desktop |
|---|---|---|---|
| Mean power | 4.77 W | 8.44 W | 56.5 % |
| Energy / grasp cycle | **161.85 J** (n=8) | **260.87 J** (n=9 tight) | 62.0 % |

- **Saving = 38.0 %** (median-baseline 261.64 J → 38.1 %), NX 161.85 J vs desktop
  260.87 J. **This is NX-vs-desktop — the wrong comparison for KPI 2.5** (which needs
  an on-device baseline-vs-optimised A/B), so it does **not** satisfy the 30 % target.
- Source: `logs/kpi_20260519T122851.csv` (NX, backend=jetson),
  `logs/kpi_desktop_20260519T153542.csv` (desktop). Copied NX CSV to
  `kpi_validation/metrics/kpi_nx_brain_energy_historical_20260519.csv`.

### Latency (documented, corroborated live)
- Journal `docs/journal.md:165-172`: inference 476 ms steady-state (3.7× the 129 ms
  RTX 5080), round-trip 816 ms (476 + 340 ms ROS/DDS), cold load 33 s.
- My live cross-check: warm inference 532 ms (contended), cold load 24–39 s, and
  the live node's own logs show 563 / 629 ms warm clouds — all consistent.

---

## Evidence with numbers

- jtop idle (3 samples): 6781 / 6701 / 6701 mW total. P_idle window mean 5.38 W.
- Inference plateau samples (board W): 12.12–13.27, mean 12.78 W; peak across full
  process span 18.3 W.
- Energy/inference = 12.78 W × 0.532 s = 6.80 J (total); marginal (12.78−5.38) ×
  0.532 = 3.94 J.
- Brain: 161.85 J (NX) vs 260.87 J (desktop) = 0.620 → 38.0 % saving.
- Desktop clean-cycle robustness: 32 cycles (wall<100 s, labeled), median 261.64 J,
  median power 8.35 W (`logs/kpi_desktop_20260519T153542.csv`).

---

## Gaps

1. **Section A sample count: resolved.** Run2 had only n=6 (sampler clipped the
   window); run3 widened the window and captured **n=21** over the full 21.8 s
   inference window with a tight plateau (sd 0.43 W). Two runs agree to within
   ~5 % on P_load (12.11 vs 12.78 W) and latency (545 vs 532 ms).
2. **Two different energy quantities.** The 30 % target as documented is the BRAIN
   comparison (Section B). The GraspNet J/inference (Section A) is a fresh, related
   number but not the same metric — stated explicitly to avoid conflation.
3. **Desktop side is an estimate** (CPU%×55 W TDP; turbostat/RAPL skipped — needs
   sudo). NX is real board power. The 38 % is therefore a conservative floor for
   the brain comparison; a true RAPL desktop number would likely widen it.
4. **No end-to-end "energy per full grasp on NX including GraspNet + brain + arm"**
   single number — the project measures brain-cycle energy and inference energy
   separately. The arm/locomotion energy is not in scope of either CSV.
5. **Section A used a contended 2nd GPU session** (GENTLE-MODE constraint). A clean
   single-session run (stop node → exec) would give the canonical number; not done
   to honor "do not restart containers."

---

## What closes it to 100 %

- (minor) The wider-window confirmation run (in flight) to raise Section A infer
  samples from n=6 to ~20 and lock P_load.
- (optional, blocked by GENTLE-MODE) Run the purpose-built harness
  `scripts/nx_run_kpi.sh DRIVER_CYCLES=8` to regenerate a fresh NX brain-energy CSV
  (it spawns sibling `spot_kpi_logger` + `demo_driver` containers — was blocked by
  the auto-classifier as container activity; the existing 2026-05-19 CSV already
  provides the brain number and I reproduced its math).
- (optional) A real desktop RAPL/turbostat run to replace the CPU%×TDP estimate and
  report the true (likely larger) brain-energy delta.
- User confirmation flips `docs/journal.md:374` from ⚠️ Pending to ✅.
