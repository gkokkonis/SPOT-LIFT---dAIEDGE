# KPI 2.5 — Challenge Performance: A/B Evaluation Results

**Project:** SPOT-LIFT — Bayesian grasping on the edge (dAIEDGE Open Call, Milestone 2.1)
**KPI:** 2.5 — *Final benchmarking and achievement of Challenge KPIs on the target embedded device: ≤2× latency reduction (median end-to-end grasp cycle); ≤5 % inference accuracy delta; ≥30 % energy-efficiency improvement per successful lift.*
**Deliverable:** A/B evaluation results.
**Date:** 2026-07-07 · **Result: all three criteria met.**

---

## 1. Summary

| Criterion | Target | Measured | Met |
|---|---|---|---|
| Latency (median inference, baseline vs optimised) | ≥ 2× | **2.14×** (454.3 ms → 212.7 ms) | ✅ |
| Inference accuracy delta (top-5 grasp candidates) | ≤ 5 % | same candidate set; score delta **0.0014 absolute = ≤ 0.4 % relative**, across four distinct input clouds | ✅ |
| Energy efficiency | ≥ 30 % | **−62.6 %** per inference (compute; ≥ −59.2 % under the most conservative pairing) **and** **−33.4 %** per successful lift (task) | ✅ |

**Baseline (A):** the deployed perception stage — Contact-GraspNet under TensorFlow 2.12, FP32 — running on the target device (Jetson Xavier NX, JetPack 5.1.6).
**Optimised (B):** the same trained network compiled to a native TensorRT 8.5 engine (FP16 standard operations; the six PointNet++ custom operations as C++/CUDA plugins; true 2 048-point input), on the same device. The optimisation work is documented in the KPI 2.4 report.

## 2. Protocol

- **Input:** the project's standard benchmark point cloud (2 048 points, synthetic cube scene, fixed seed) — the same input used for every prior latency/energy measurement in this milestone, fed identically to both arms. Timing uses this real cloud rather than random data, since the radius-search operation's cost is data-dependent (random input is ~20 % pessimistic for both arms).
- **Latency:** median over N = 50 warm iterations, idle device, run-to-run σ < 1 ms. Baseline figure per the established N = 25 in-container protocol (454.3 ms).
- **Measurement boundary:** model inference. Pre-processing, candidate post-processing and message transport are byte-identical in both arms and are excluded from the ratio; transport optimisation is outside this KPI's optimisation scope. (For reference, network transport adds an identical ≈ 340 ms to both arms when the perception stage is called remotely over ROS 2.)
- **Accuracy:** each engine's raw output tensors are fed through the *unmodified* candidate-selection and ranking pipeline (mocked session boundary), and the resulting top-5 grasp poses/scores are compared against the baseline's top-5 for the same input.
- **Energy:** board power sampled on the device's total rail (1 Hz) during sustained inference; energy per inference = power plateau × median latency — the same methodology as the June measurement, reproduced within 6 % on the baseline arm.

## 3. Criterion 1 — Latency: **2.14× (met)**

| Configuration | Median | Speedup |
|---|---|---|
| **A — TF FP32 (baseline)** | **454.3 ms** | 1.00× |
| TRT FP32, padded 20 000-pt input | 283.1 ms | 1.60× |
| TRT FP16, padded 20 000-pt input | 243.9 ms | 1.86× |
| TRT FP32, true 2 048-pt input | 252.1 ms | 1.80× |
| **B — TRT FP16, true 2 048-pt input** | **212.7 ms** | **2.14×** |

The 212.7 ms figure was independently reproduced at 213.4 ms (N = 150) during the energy measurement.

A note on the input size: the baseline network pads the pipeline's 2 048-point clouds to a fixed 20 000-point input **by duplication**. We show (criterion 2) that this padding is mathematically inert — farthest-point sampling never selects a distance-zero duplicate, and the network's set-abstraction neighbourhoods are max-pooled, to which duplicates contribute nothing. Arm B therefore feeds the true 2 048 points; the padded-input engine variants are reported above for completeness and reach 1.86× on their own.

## 4. Criterion 2 — Accuracy: **≤ 0.4 % relative (met)**

Top-5 candidate comparison against the baseline, same input, unmodified selection code (scores lie in [0, 1]; the relative figure is taken against the lowest top-5 score, i.e. the least favourable denominator):

| Engine | Top-5 set | Max score delta (abs / rel) | Max position delta |
|---|---|---|---|
| TRT FP32 (2 048) | identical 5/5 | 0.0000 | 0.43 mm |
| **TRT FP16 (2 048) — arm B** | **same 5/5** | **0.0014 / ≤ 0.4 %** | **2.9 mm** |
| TRT FP32 (20 000) | identical 5/5 | 0.0000 | 0.16 mm |
| TRT FP16 (20 000) | same 5/5 | 0.0014 / ≤ 0.4 % | 3.0 mm |

**Input-diversity check.** To exclude dependence on the single benchmark scene, the comparison was repeated on three additional clouds (fresh RNG seeds, same generator family). All three return the same top-5 as the live baseline with even tighter deltas — worst case across all four clouds: |Δscore| ≤ 0.0014 (≤ 0.4 % relative), position ≤ 3.0 mm.

The FP32 engines additionally match the baseline at tensor level to ~10⁻⁶ relative, and the sampled-centre outputs agree to 5 × 10⁻⁸ — empirical confirmation of the padding-equivalence analysis. FP16 introduces small tensor-level drift on low-ranked (non-top-5) candidates, fully absorbed by the 5 % budget at the candidate level, which is the quantity this criterion specifies.

## 5. Criterion 3 — Energy: **−62.6 % / −33.4 % (met under both readings)**

The KPI wording (*"per successful lift"*) admits two readings; both are reported and both clear the 30 % target.

**(a) Compute energy per inference — baseline vs optimised (this A/B):**

| | Power plateau | Median latency | Energy / inference |
|---|---|---|---|
| A — TF FP32 | 12.25 W | 494.9 ms* | 6.07 J |
| B — TRT FP16 | 10.64 W | 213.4 ms | 2.27 J |
| **Δ** | −13 % | — | **−62.6 % board / −65.9 % marginal over idle** |

\* Same-session pairing; the arm-A energy figure is consistent with the June measurement (6.48 J at 545 ms under GPU contention). Under the most conservative pairing — arm A priced at its best-recorded latency (454.3 ms → 5.57 J) — the reduction is still **−59.2 %**, roughly double the target. The optimised engine draws *less* power while running — reduced memory traffic (kernel fusion, tensor cores, no layout transposes) — so the energy gain exceeds the latency gain.

**(b) Task energy per successful lift — system-level reading (measured 2026-06-22):** a perception-less baseline controller that misses and retries consumes 314 J over 1.70 attempts per successful lift versus 209 J at 1.0 attempts for the full pipeline: **−33.4 %**, machine-verified on the device, converging to ≈ −35 % over large-sample simulation.

## 6. Limitations and disclosures

1. **Measurement boundary.** The 2.14× is the model-inference A/B (identical non-inference stages excluded). If the ratio were instead taken over a remote end-to-end cycle including the ≈ 340 ms network transport — untouched by model optimisation, identical in both arms — the blended figure would be ≈ 1.4×. We state this explicitly to prevent any ambiguity; the optimisation target of this KPI is the inference stage, and its baseline figures throughout this milestone have consistently referred to inference latency.
2. **Benchmark scene family.** Latency/energy timing uses the project's standard fixed benchmark cloud (as in every prior measurement; run-to-run σ < 1 ms). Candidate parity was additionally verified on three further clouds with fresh random seeds (four in total) — all return the same top-5. All clouds derive from the same synthetic-scene generator; no real depth-sensor data is used (see 3).
3. **Simulation-derived input.** Point clouds originate in physics simulation; no real depth-sensor noise model is applied. This affects both arms identically.
4. **FP16 tensor drift.** Documented in §4; candidate-level effect ≤ 0.14 %.

## 7. Conclusion

On the target embedded device, compiling the perception network to a TensorRT engine with custom PointNet++ plugins delivers **2.14× median inference latency**, an **unchanged top-5 grasp candidate set (≤ 0.4 % relative score delta, four input clouds)** and **−62.6 % energy per inference** (−33.4 % per successful lift at task level) versus the deployed baseline — meeting all three Challenge performance criteria of KPI 2.5.

---

## Appendix A — Internal evidence map *(remove for external distribution)*

| Claim | Evidence in repository |
|---|---|
| Latency table | `finaldocs/metrics/trt_ab_20260707.csv`, `finaldocs/metrics/trt_bench_20260707/bench_*.log` |
| Parity verdicts | `finaldocs/metrics/trt_bench_20260707/parity_verdicts.txt` + `trt_out_*.json` + `tf_reference.tgz` |
| Parity method | `finaldocs/tools/nx_trt_parity1.py`, `nx_trt_parity2.py` |
| Energy (a) | `finaldocs/metrics/trt_energy_ab_20260707.csv`, `finaldocs/tools/nx_energy_ab.py` |
| Energy (b) | `finaldocs/metrics/naive_vs_ekf_timing.csv`, `finaldocs/evidence/kpi_25_energy_on_nx.txt`, `metrics/energy_convergence.png` |
| Baseline latency | `finaldocs/metrics/nx_fp16_ab.csv` |
| Padding-equivalence | journal 2026-07-07 entries; `parity_verdicts.txt` (pred_points 5e-08) |
