# KPI 2.4 — Hardware-aware optimisation (FP16 / TensorRT / model compression)

> **UPDATE 2026-06-03 — now measured ON THE TARGET DEVICE (closes the biggest gap).**
> The original verdict below was "PARTIAL: optimisation measured on the DESKTOP, not
> the Jetson." This session ran the optimisation **on the NX** (gentle `docker exec`):
>
> - **FP16 on the Jetson NX:** median inference **454.3 → 381.9 ms (−15.9 %)**, peak
>   process RSS **3730 → 2540 MB (−32 %)**, candidate set **identical (5/5, 0 % accuracy
>   delta)**. N=25 warm. Bigger speedup than the desktop's −7.3 % (Volta Tensor Cores).
>   Source: `metrics/nx_fp16_ab.csv`, probe `finaldocs/tools/nx_fp16_probe.py`.
> - **TF-TRT on the Jetson NX (the one timeboxed attempt):** TRT 8.5.2.2 binds the TF
>   2.12 bridge (the desktop's TRT-10 version blocker is **absent** here) and the
>   converter constructs — but `convert()` **stalls >7.2 min, 0 TRTEngineOp emitted**
>   on the 912-node graph fragmented by **36** non-convertible PointNet++ custom ops.
>   No usable engine. Source: `metrics/nx_tftrt_attempt.log`, `finaldocs/tools/nx_tftrt_probe.py`.
>
> So 2.4's deliverable — *profiling logs (latency + memory) + optimisation report on
> the target device* — is now **substantially complete**. The headline speedup stays
> hardware/custom-op-bound (no 2×), but that's the ceiling, not missing work.
> Authoritative: `KPI_VALIDATION_REPORT.md` §2.4.

**Validator verdict: PARTIAL (deliverable substantially complete; speedup small but honestly bounded).**
**Confidence: HIGH** for every numeric/version claim (all reproduced live on this box from the raw CSV);
**MEDIUM** only on whether the committee accepts a 7% speedup as a "complete" optimisation deliverable.

Reviewer note on prior expectation: the brief said *"Speedup PARTIAL but deliverable arguably complete."*
This is **confirmed**. The engineering deliverable (optimise + measure + document the ceiling + rule out
alternatives by experiment) is essentially done and honestly framed. The headline *number* is weak (7.3%),
and there are real **bookkeeping gaps** (raw CSV is gitignored, XLA error not captured to a committed log,
journal status still Pending, stale slide decks). None of those gaps touch the technical correctness.

---

## Claim (as stated in repo)

From `docs/journal.md:271-326` and `docs/kpi_math_summary.md:142-201`:

1. FP16 TF1 auto-mixed-precision graph rewrite measured: **FP32 129.1 ms → FP16 119.7 ms, −7.3%**,
   N=20 timed inferences, **identical top-5 candidate set** (top score 0.456 both), no quality regression.
2. Speedup is **capped** because Contact-GraspNet is dominated by PointNet++ custom CUDA `.so` ops
   (`FarthestPointSample`, `GroupingOp`, `ThreeNN`, `ThreeInterpolate`) that FP16 graph rewrite does not touch.
3. **TF-TRT ruled out**: TF 2.12 ships a TF-TRT 8.x bridge; installed TensorRT is 10.16 (Blackwell-only);
   the bridge cannot link to TRT 10, and TRT 8 itself does not support sm_120. Dead end.
4. **XLA ruled out**: `ptxas` from the bundled CUDA 11.x toolkit does not target Blackwell sm_120 and fails
   with `INTERNAL: Failed to launch ptxas`. Same Blackwell-vs-TF2.12 compat family as TF-TRT.

---

## What I verified (just now, on this box)

### A. The measured FP16 result — VERIFIED from raw CSV + recomputed by hand

Raw bench file located and read: `/home/spot/Desktop/SPOT-ARM-REPOSITORY/logs/cgn_bench_1779963695.csv`
(file mtime / embedded unix ts `1779963695` = **2026-05-28 13:21:35**, matches journal "measured 2026-05-28").

Full N=20 table (verbatim from the CSV):

| combo    | n  | mean_ms | p50_ms | p95_ms | min_ms | max_ms   | warmup_ms | cloud_points | candidates_first |
|----------|----|---------|--------|--------|--------|----------|-----------|--------------|------------------|
| baseline | 20 | 129.07  | 127.38 | 136.74 | 120.71 | 144.52   | 640.96    | 2048         | **5**            |
| fp16     | 20 | 119.67  | 118.81 | 129.20 | 113.48 | 136.60   | 9370.24   | 2048         | **5**            |
| xla      | 20 | 2095.86 | 2.63   | 3.42   | 2.53   | 41866.0  | 34753.5   | 2048         | **0**            |
| fp16_xla | 20 | 1341.25 | 2.71   | 6.09   | 2.39   | 26762.87 | 785.97    | 2048         | **0**            |

Recomputed delta from the raw means (not trusting the doc):
- (119.67 − 129.07) / 129.07 = **−7.28%** → rounds to the journal's **−7.3%**. CONFIRMED.
- p50 delta: (118.81 − 127.38) / 127.38 = **−6.73%** (consistent; doc only headlines the mean).

Candidate-set identity: `candidates_returned_first` = **5 for both baseline and fp16**. CONFIRMED.
(The CSV only stores the *count*, not the score 0.456 — see Gaps. The count-equality is real evidence;
the exact "0.456 top score both" number is documented, not re-derivable from this CSV.)

A second, smaller CSV also exists: `/home/spot/Desktop/SPOT-ARM-REPOSITORY/logs/cgn_bench_1779963674.csv`
(ts 2026-05-28 13:21:14) — a baseline-only N=3 warmup/smoke run (mean 129.74 ms). Consistent with the N=20 baseline.

### B. PointNet++ custom-op ceiling claim — VERIFIED (the .so files exist)

The three compiled custom ops the docs blame for the ceiling are physically present:
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/applications/perception/contact_graspnet/pointnet2/tf_ops/sampling/tf_sampling_so.so`
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/applications/perception/contact_graspnet/pointnet2/tf_ops/3d_interpolation/tf_interpolate_so.so`
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/applications/perception/contact_graspnet/pointnet2/tf_ops/grouping/tf_grouping_so.so`

The mechanism is also correct in code: `_tf_vram_guard.py:39-42` sets `TF_ENABLE_AUTO_MIXED_PRECISION=1`
and `grasp_infer.py:138-143` flips `graph_options.rewrite_options.auto_mixed_precision = ON`. Auto-mixed-precision
is a *graph rewrite* over TF ops only; a precompiled `.so` custom op is opaque to it, so TF inserts cast
boundaries around it and runs it at native precision. The "only the 1D convs + dense layers benefit; ~93% of
latency is PointNet++ at original precision" framing is mechanically sound. The 93% is an inference from the
7% gain, not an independently profiled per-op breakdown (see Gaps).

### C. TF-TRT ruled-out path — VERIFIED on versions; conversion was never coded

- TensorFlow in `.cgn_venv`: **2.12.0** (`.cgn_venv/bin/python -c "import tensorflow"`). CONFIRMED.
- TensorRT in `.cgn_venv`: **10.16.1.11** (`import tensorrt; tensorrt.__version__`). Doc says "10.16" — CONFIRMED
  (libs ship as `tensorrt_cu13_libs-10.16.1.11`, `libnvinfer.so.10`).
- GPU: **NVIDIA GeForce RTX 5080 Laptop GPU, driver 570.211.01, compute_cap 12.0** (`nvidia-smi`). sm_120 = CONFIRMED.
- No TF-TRT *conversion* code anywhere in `applications/`, `tools/`, `scripts/` (grep for
  `TrtGraphConverter`/`trt_convert`/`from_saved_model` returned nothing). Consistent with the journal's
  "killed before writing the conversion" — the team rejected it on a research pass, did not implement-then-fail.
  This is defensible engineering: the TF2.12↔TRT8 bridge genuinely cannot bind TRT10, and TRT8 has no sm_120.

### D. XLA ruled-out path — corroborated by the CSV's own shape; raw error NOT in a committed log

- Bundled CUDA toolkit in `.cgn_venv` is the **CUDA 11.x** wheel set: `nvidia_cuda_nvrtc_cu11-11.8.89`,
  `nvidia_cuda_runtime_cu11-11.8.89`, `nvidia_cublas_cu11-11.11.3.6`, `nvidia_cudnn_cu11-8.6.0.163`.
  A CUDA 11.8 ptxas predates Blackwell, so "ptxas cannot emit sm_120 SASS" is entirely plausible. CONFIRMED env.
- The XLA rows in the CSV are *self-evidently broken*: both `xla` and `fp16_xla` returned **0 candidates**
  with a bimodal profile — p50 ≈ 2.6 ms (instant empty return) but max = 41866 ms / 26763 ms (one inference
  paying a huge failed-compile stall). That is exactly the signature of "XLA cluster compile fails at first
  inference, model then produces nothing." Strong corroboration of the documented failure.
- HOWEVER: I could not find the literal `nvptx_compiler.cc:504 ... INTERNAL: Failed to launch ptxas` string
  in any committed log under `logs/`. It exists only as prose in `docs/journal.md:308-310` and
  `docs/kpi_math_summary.md:189-191`. No standalone `ptxas` binary is present in the venv to re-probe arch
  support directly (the nvrtc wheel doesn't ship it). So the *error message itself* is documented-not-reproduced;
  the *broken-ness* of XLA is verified from the CSV.

### E. Reproducer + wiring — VERIFIED present and coherent

- `scripts/bench_cgn_optim.sh` + `tools/bench_cgn_optim.py`: fresh-subprocess-per-combo bench (necessary —
  env vars must precede TF import), synthesizes a deterministic 2048-pt cube cloud (seed=42) at (0.4,0,0),
  drops the first inference as warmup. Methodology is sound.
- `applications/perception/cgn_client.py:103-105` forwards `GRASPNET_FP16` / `GRASPNET_XLA` into the server
  subprocess env. The toggle plumbing is real end-to-end.
- `.cgn_venv/bin/python` exists, so the bench is in principle re-runnable on this box.
- Landed in commit `acc0863` ("perf(cgn): FP16 + XLA toggles, fresh-subprocess bench, measured 7% speedup").
  Note: that commit touched the *code + docs* but NOT the CSVs (see Gaps).

---

## Evidence with numbers (one-line summary)

- FP32 129.07 ms → FP16 119.67 ms = **−7.28% mean** (raw CSV, recomputed). p50 −6.73%.
- FP16 candidate count = **5/5**, identical to baseline; XLA/fp16_xla = **0** (broken).
- TF **2.12.0**, TRT **10.16.1.11**, CUDA **11.8** wheels, RTX 5080 **sm_120 / cc 12.0** — all live-verified.
- 3 PointNet++ `.so` custom ops physically present → FP16-graph-rewrite ceiling claim is mechanically valid.
- 0 lines of TF-TRT conversion code in the tree → "ruled out by research, not implemented" is accurate.

---

## Gaps (what stops this from being a clean 100%)

1. **The headline raw CSV is GITIGNORED / untracked.** `.gitignore:14` ignores `logs/`, and
   `git ls-files logs/cgn_bench_*.csv` returns nothing; `git check-ignore` confirms `cgn_bench_1779963695.csv`
   is IGNORED. The single artifact the whole KPI cites (`logs/cgn_bench_1779963695.csv`) **exists only on this
   machine** and is not in the repo history. A reviewer cloning the repo cannot see it. This is the biggest gap:
   the *claim is true on this box* but *not independently auditable from the committed repo*.

2. **XLA failure is narrative-only.** The `ptxas`/`nvptx_compiler.cc:504` error string is in prose
   (`journal.md:308`, `kpi_math_summary.md:190`) but **not** captured in any committed log file. The CSV proves
   XLA returns 0 candidates with a giant-max profile, but the specific root-cause line is unreproduced here
   (no ptxas binary in the venv to re-probe).

3. **The "93% of latency = PointNet++" figure is inferred, not profiled.** It is derived from the 7% gain, not
   from a per-op TF timeline / nvprof breakdown. The *direction* is certainly right (3 custom .so ops dominate),
   but the exact 93% is an estimate dressed as a measurement.

4. **Candidate-set identity is partly documented, not fully in the CSV.** The CSV stores candidate *count*
   (5==5, real evidence) but the "top score 0.456 for both" equality lives only in the prose. No per-candidate
   score dump was committed.

5. **Journal status is still ⚠️ Pending.** `journal.md:316-318`: "User feedback: (to come — bench just landed)"
   and "Status: ⚠️ Pending user confirmation." Per our validation rule, this entry has NOT flipped to ✅.

6. **Stale committee artifacts contradict the final framing.** The slide/doc *builders* (all dated
   2026-05-20, i.e. BEFORE the 2026-05-28 measurement) still describe KPI 2.4 as "4/5 sub-claims —
   TF-TRT FP16 still pending": `tools/build_progress_pptx.py:383,933`, `tools/build_progress_docx.py:225,421,636`,
   `tools/build_committee_pptx.py:692,720`. The authoritative journal/kpi_math_summary correctly say TF-TRT is
   *ruled out*. If the committee sees an old deck, the messaging conflicts.

7. **`kpi_math_summary.md` is partly STALE (as warned in the brief).** It still labels KPI 2.4
   "(in-progress)" at line 142 and frames the EKF/JAX "backend selection" as the lead Done item, which is a
   different sub-claim. The FP16 section itself (157-201) is accurate; the surrounding scaffolding is dated.

8. **N=20, single cloud, single machine, simulation-only.** No batching, one synthetic 2048-pt cube, desktop
   RTX 5080 only. The Jetson NX edge measurement (the real point of "hardware-aware") is KPI 2.5, still in flight —
   so "hardware-aware optimisation" is, as the docs admit, currently a *desktop* FP16 result, not an edge result.

---

## What closes it to 100%

- **Commit the raw CSV(s)** (or copy them under a tracked path, e.g. `docs/kpi_evidence/`, since `logs/` is
  gitignored). This single step removes the most serious auditability gap.
- **Capture the XLA failure to a committed log** — re-run `COMBOS="xla" bash scripts/bench_cgn_optim.sh
  2> docs/kpi_evidence/xla_ptxas_failure.txt` and commit it, so the `nvptx_compiler.cc:504` line is reproducible.
- **Dump per-candidate scores for baseline vs fp16** (top-5 with scores) to back the "identical 0.456" claim
  with data, not prose.
- **(Optional, to defend the 93%)** Emit a TF op-level timeline (`tf.profiler` / `RunMetadata`) once, showing
  the 3 PointNet++ ops' share of wall-time. Converts the inference into a measurement.
- **Regenerate the committee deck/docx** so they say "TF-TRT ruled out (TRT8 bridge ≠ TRT10, no sm_120)"
  instead of "pending", matching the journal.
- **Flip the journal status** to ✅/❌ on explicit user confirmation (currently ⚠️ Pending).
- **Refresh `kpi_math_summary.md`** header from "(in-progress)" to reflect the FP16 result as landed.

---

## Bottom line

The *engineering* is honest and correct: a real (if small) FP16 speedup was measured with a sound
fresh-subprocess methodology, the ceiling is correctly attributed to opaque PointNet++ custom ops, and **both**
alternative paths (TF-TRT, XLA) were ruled out by genuine version/hardware constraints I independently confirmed
on the box (TF 2.12.0, TRT 10.16.1.11, CUDA 11.8 wheels, sm_120). The deliverable "optimise + measure + document
the ceiling" is **substantially complete**. It falls short of "100%" purely on **evidence hygiene** (the cited
CSV is gitignored and lives only locally, the XLA error is unlogged, the journal is still Pending, and old decks
contradict the final framing) — not on technical substance. Verdict: **PARTIAL**.
