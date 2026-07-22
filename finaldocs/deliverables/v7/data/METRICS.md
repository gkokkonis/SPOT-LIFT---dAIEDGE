# SPOT-LIFT — Headline metrics (every number cites its source)

Real, measured artifacts only. Where a value was never measured, the cell
says **not measured** rather than guessing.

> **Update 2026-06-03:** the on-device rows (§1b NX FP16 A/B, §7 TF-TRT) were
> **measured live this session** by `docker exec` into the running `spot_graspnet`
> container on the Jetson NX (gentle: no restart, `/tmp` only). Earlier sections
> are read back from committed CSVs/docs.
>
> **Honesty note on "38 %":** the NX-vs-desktop energy figure in §4 is a
> *two-different-devices* comparison and does **NOT** satisfy the official KPI 2.5
> energy target, which is an **A/B on the same device** (baseline vs optimised).
> The on-device A/B (naive vs EKF, §5; FP16 §1b) is energy-neutral / ~16 % on
> inference — far from 30 %. See `KPI_VALIDATION_REPORT.md` §2.5.

Source files (copied into this folder):

- `cgn_bench_1779963674.csv` — N=3 smoke bench (baseline only)
- `cgn_bench_1779963695.csv` — N=20 bench, 4 combos (the authoritative CGN-latency artifact)
- `kpi_desktop_20260519T153542.csv` — desktop brain energy, 39 cycles (steady band = 27)
- `kpi_desktop_20260519T161412.csv` — header-only, **empty (no data rows)**
- `kpi_ablation_ekf_clean.csv` / `kpi_ablation_ekf_slip.csv` /
  `kpi_ablation_naive_clean.csv` / `kpi_ablation_naive_slip.csv` — EKF-vs-naive ablation (NX)

Doc sources referenced (not copied):
`docs/journal.md` (2026-06-02 NX entry, 2026-05-19 entry),
`docs/kpi_math_summary.md`, `docs/jetson_ekf_ablation.md`.

---

## 1 · Contact-GraspNet inference latency

| Configuration | Metric | Value | Source |
|---|---|---|---|
| Desktop RTX 5080, FP32 (baseline) | mean over N=20 | **129.07 ms** | `cgn_bench_1779963695.csv` (row `baseline`, `mean_ms`) |
| Desktop RTX 5080, FP32 (baseline) | p50 / p95 | 127.38 / 136.74 ms | `cgn_bench_1779963695.csv` (row `baseline`) |
| Desktop RTX 5080, FP16 rewrite | mean over N=20 | **119.67 ms** | `cgn_bench_1779963695.csv` (row `fp16`, `mean_ms`) |
| Desktop RTX 5080, FP16 rewrite | p50 / p95 | 118.81 / 129.20 ms | `cgn_bench_1779963695.csv` (row `fp16`) |
| FP16 speedup vs FP32 | Δ | **−7.3 %** | `docs/kpi_math_summary.md:165`; derived from the two `mean_ms` above |
| Desktop FP32 (smoke confirm) | mean over N=3 | 129.74 ms | `cgn_bench_1779963674.csv` (row `baseline`) |
| Jetson Xavier NX (Tegra, 15 W) | steady-state inference | **476 ms** | `docs/journal.md:166-167` (2026-06-02 NX entry) |
| NX vs RTX 5080 | slowdown | 3.7× | `docs/journal.md:166-167` |
| NX cold model load / first inference (PTX JIT) | one-time | 33 s / ~16 s | `docs/journal.md:163-164` |

Notes:
- XLA and FP16+XLA combos in `cgn_bench_1779963695.csv` returned **0** candidates
  (`candidates_returned_first=0`) — broken on Blackwell sm_120 ptxas; their `mean_ms`
  (2095.86 / 1341.25 ms) are failure artifacts, **not** valid latencies. Excluded.
- All CGN benches used a 2048-point synthetic cloud; baseline + fp16 returned 5/5 candidates.

---

## 1b · On-device (Jetson NX) FP16 A/B — latency + memory (LIVE 2026-06-03)

Measured by `docker exec` into the running `spot_graspnet` container,
`finaldocs/tools/nx_fp16_probe.py`, N=25 warm inferences, same synthetic 2048-pt
cloud, idle node (uncontended). Source: `nx_fp16_ab.csv`.

| Precision | Median latency | Mean latency | Peak process RSS | Board RAM peak | Candidates |
|---|---|---|---|---|---|
| FP32 | **454.3 ms** | 455.4 ms | 3730 MB | 8121 MB | 5/5 |
| FP16 | **381.9 ms** | 382.4 ms | **2540 MB** | 7855 MB | 5/5 |
| **Δ (FP16 vs FP32)** | **−15.9 %** | **−16.0 %** | **−32 %** (−1190 MB) | −266 MB | identical |

Notes: FP16 = TF auto-mixed-precision graph rewrite (`GRASPNET_FP16=1`); weights stay
fp32, compute is fp16 on the Volta Tensor Cores. Candidate set identical (0 % accuracy
delta). The on-device FP16 speedup (−16 %) is **larger** than the desktop's (−7.3 %);
the memory footprint drops a third. Derived energy/inference at P_load≈12.1 W (§ energy_nx):
FP32 ≈ 5.50 J, FP16 ≈ 4.62 J (≈ −16 %, proportional to latency).

---

## 2 · End-to-end NX grasp round-trip (over ROS 2)

| Metric | Value | Source |
|---|---|---|
| GraspNet round-trip (publish cloud → receive top-k) | **816 ms** steady-state | `docs/journal.md:170-171` |
| └ breakdown | 476 ms inference + 340 ms ROS + serialization + DDS | `docs/journal.md:170-171` |
| Per-cloud inference observed on NX (live B-press) | 629 ms (`cloud #3`) | `docs/journal.md:180` |

(Measured via `scripts/smoke_nx_ros.sh`, standalone, no Isaac.)

---

## 3 · Brain (EKF decision block) round-trip on NX

| Metric | Value | Source |
|---|---|---|
| Brain round-trip (observation → decision over ROS) | **50 ms** | `docs/journal.md:170-171` |
| Mass estimate | **0.102 kg** vs 0.10 kg truth | `docs/journal.md:170-171` |
| Mass error | **2 %** | `docs/journal.md:170-171` |

Cross-machine loopback corroboration (2026-05-19): final mass estimate
**0.10 kg** vs 0.1 kg truth, no drift, label `PROCEED` — `docs/journal.md:424-426`.

---

## 4 · Desktop brain energy (per grasp cycle)

From `kpi_desktop_20260519T153542.csv` (`backend=desktop_tdp55`; desktop power =
CPU% × 55 W TDP estimate, **not** RAPL). 39 cycles logged; 27 fall in the normal
28–40 s wall band, the rest are stalled/backgrounded cycles (wall 65 s … 34 min,
one row with empty mass/label) that inflate `energy_J` and are excluded from the
steady-state figure.

| Metric | Value | Source |
|---|---|---|
| Mean power (steady-state, n=27) | **8.05 W** | computed from `kpi_desktop_20260519T153542.csv` `mean_power_W` |
| Mean energy / cycle (steady-state, n=27) | **267.8 J** | computed from `kpi_desktop_20260519T153542.csv` `energy_J` |
| Energy / cycle range (steady-state) | 229 – 333 J | `kpi_desktop_20260519T153542.csv` `energy_J` |
| Peak power (max across cycles) | 39.5 W | `kpi_desktop_20260519T153542.csv` `peak_power_W` |
| Reported desktop figure (journal, 10-cycle run) | 8.44 W / 260.9 J | `docs/journal.md:360-362` (2026-05-19 entry) |
| Reported Jetson NX figure (journal, 10-cycle run) | 4.77 W / 161.8 J | `docs/journal.md:360-362` |
| Edge energy saving (NX vs desktop) | **38.0 % less / grasp** | `docs/journal.md:366` |

Note: the journal's headline 8.44 W / 260.9 J comes from a separate 10-cycle run;
the per-row CSV here (this file) independently lands at 8.05 W / 267.8 J over its
clean cycles — same envelope. **This 38 % is NX-vs-desktop (two devices) — it is
NOT the official KPI 2.5 metric** (an A/B on the *same* device). The on-device A/B
(naive vs EKF, §5) is energy-neutral; the on-device FP16 compute saving (§1b) is
~16 % on inference but ~0 % on the overhead-bound full cycle. KPI 2.5's 30 % energy
target is therefore **not met** — see `KPI_VALIDATION_REPORT.md` §2.5.

---

## 5 · EKF-vs-naive ablation (Jetson Xavier NX, jtop SoC power, truth = 0.10 kg)

Source: `kpi_ablation_*.csv` + `docs/jetson_ekf_ablation.md`. 6 grasp cycles per
batch (one batch has 5 valid rows), synthetic 30 Hz observations, brain throttled
to 6 Hz. Per-batch power/energy below were re-computed from the CSV `mean_power_W` /
`energy_J` columns and agree with `docs/jetson_ekf_ablation.md:11-14`.

| Batch | Mean power | Energy / cycle | Aborts | Source |
|---|---|---|---|---|
| EKF · clean | 4.85 W | 172 J | 0/6 | `kpi_ablation_ekf_clean.csv`; `docs/jetson_ekf_ablation.md:11` |
| EKF · slip | 4.86 W | 169 J | 0/5 | `kpi_ablation_ekf_slip.csv`; `docs/jetson_ekf_ablation.md:12` |
| Naive · clean | 4.84 W | 178 J | 0/6 | `kpi_ablation_naive_clean.csv`; `docs/jetson_ekf_ablation.md:13` |
| Naive · slip | 4.76 W | 175 J | 1/6 | `kpi_ablation_naive_slip.csv`; `docs/jetson_ekf_ablation.md:14` |

Headline findings (`docs/jetson_ekf_ablation.md:70-78`):

| Finding | Value | Source |
|---|---|---|
| Energy cost of EKF vs naive | ~equal (~4.8 W, ~168 J/cycle) — "EKF is free" | `docs/jetson_ekf_ablation.md:18-20, 78` |
| Naive false-positive rate (non-slip cycles) | **1 in 6** spurious abort | `docs/jetson_ekf_ablation.md:76` |
| EKF false positives over 12 cycles (6 clean + 6 slip) | **0** | `docs/jetson_ekf_ablation.md:53` |
| Mass-estimate range — EKF clean vs Naive slip | 0.11–0.20 kg (EKF) vs 0.01–0.29 kg (naive, unusable) | `docs/jetson_ekf_ablation.md:11,14,74` |
| EKF stability on slip cycle 2 | 0.86 (tracked the slip; gate needs <0.3 to abort) | `docs/jetson_ekf_ablation.md:34,53` |

---

## 6 · Values asked for but NOT measured

| Item | Status | Note |
|---|---|---|
| `kpi_desktop_20260519T161412.csv` | **not measured** — header-only, no data rows | second desktop run never wrote cycles |
| Desktop energy via real RAPL/turbostat | **not measured** | run used CPU%×55 W TDP fallback (sudo skipped) — `docs/journal.md:368-371` |
| NX brain energy from `kpi_ablation`-style desktop counterpart at FP16 | **not measured** | ablation batches are NX-only |
| Arm-torque energy delta from GraspNet REACH | **not measured / not defensible** | explicitly disclaimed — `docs/kpi_math_summary.md:222-228` |

---

## 7 · TF-TRT on-device feasibility (LIVE 2026-06-03)

The one timeboxed, no-custom-plugin TF-TRT attempt on the NX (where TensorRT is the
*compatible* 8.5.2.2, unlike the desktop's TRT 10.16). Source:
`finaldocs/tools/nx_tftrt_probe.py`, log `nx_tftrt_attempt.log`.

| Item | Value | Meaning |
|---|---|---|
| TensorRT package (NX) | **8.5.2.2** | compatible with TF 2.12's TF-TRT 8.x bridge (desktop blocker absent) |
| `TrtGraphConverter(FP16)` ctor | **OK** (`nodes_denylist`) | the bridge binds — version is **not** the wall here |
| Frozen inference graph | 912 nodes | outputs = `concat_2, Sigmoid, layer1/GatherPoint, GatherNd` |
| PointNet++ custom ops in graph | **36** (`FarthestPointSample`×3, `QueryBallPoint`×9, `GroupPoint`×15, `ThreeNN`×3, `ThreeInterpolate`×3, `GatherPoint`×3) | **no TRT converter exists** for any → hard segment boundaries |
| `convert()` outcome | **stalled >7.2 min, 3.9 GB RSS, 0 TRTEngineOp** (capped) | no usable fast engine produced on-device within the timebox |

Conclusion: on the compatible-TRT device the **version** blocker is gone, but the
**custom-op** blocker stands — TF-TRT yields no usable engine. Reproduces the
documented PointNet++/TF-TRT precedent (76/4243 nodes = 1.8 % converted). FP16
mixed precision (§1b) remains the only working optimisation lever.
