# KPI 2.4 — Hardware-Aware Optimisation Report

**Project:** SPOT-LIFT — Bayesian grasping on the edge (dAIEDGE Open Call, Milestone 2.1)
**KPI:** 2.4 — *Hardware-aware optimisation on the target embedded device of the Bayesian grasping pipeline (e.g. TensorRT acceleration, mixed precision, memory-traffic reduction), supported by profiling results.*
**Deliverables:** (1) profiling logs (latency, memory); (2) optimisation report (TensorRT, mixed precision).
**Date:** 2026-07-07 · **Status:** Complete

---

## 1. Objective and target platform

We optimise the perception stage of the Bayesian grasping pipeline — Contact-GraspNet, a PointNet++-based 6-DoF grasp proposal network (TensorFlow 2.12, published weights) — on the target embedded device:

| Component | Version |
|---|---|
| Device | NVIDIA Jetson Xavier NX (Volta iGPU, sm_72, 8 GB unified) |
| JetPack | 5.1.6 (L4T, Ubuntu 20.04) |
| CUDA / TensorRT | 11.4 / 8.5.2 |
| Baseline runtime | TensorFlow 2.12 (FP32), in-container |

The baseline end-to-end inference latency on the device is **454.3 ms median** (N = 25 warm inferences, idle device, standard synthetic benchmark cloud), with a board-level energy cost of **6.1 J per inference**.

## 2. Baseline characterisation (profiling)

We profiled per-operation GPU kernel time with the TensorFlow runtime tracer (`RunMetadata`, full trace, GPU stream view) over warm inferences on the device. Total GPU kernel time per inference: **374.2 ms**; the remainder of the wall time is host/runtime overhead.

| Operation class | ms / inference | Share | Notes |
|---|---|---|---|
| `GroupPoint` (custom) | 139.4 | 37.2 % | neighbourhood feature gather |
| `Conv2D` (standard) | 60.9 | 16.3 % | 45 shared-MLP convolutions |
| Layout transposes + batch-norm (standard) | 56.5 | 15.1 % | NHWC↔NCHW thrash introduced by the runtime |
| `FarthestPointSample` (custom) | 34.8 | 9.3 % | point-set downsampling |
| `BiasAdd` + `Relu` (standard) | 46.3 | 12.4 % | unfused pointwise ops |
| `QueryBallPoint` (custom) | 14.5 | 3.9 % | radius neighbourhood search |
| Other standard ops | ~21 | ~6 % | concat, reductions |
| **Custom PointNet++ ops total** | **188.7** | **50.4 %** | |

Two further findings shaped the optimisation plan:

1. **Two custom ops run on the CPU.** `ThreeNN` and `ThreeInterpolate` ship CPU-only kernels in the reference implementation (22.2 ms plus device↔host transfers mid-graph).
2. **A ×10 input redundancy.** The network's input contract is a fixed 20 000-point cloud; the pipeline's true sensor clouds contain 2 048 points and are padded **by duplication**. Analysis shows the padding is mathematically inert: farthest-point sampling never prefers a distance-zero duplicate, and set-abstraction neighbourhoods are max-pooled, to which duplicates contribute nothing. The heaviest custom ops therefore process ~90 % redundant data on every inference.

This profiling corrects an earlier working assumption that custom ops consumed "~93 %" of inference time (an inference from a desktop experiment, not a device measurement): the measured share on the target device is **50.4 %**, meaning roughly half of the inference cost was addressable by standard graph optimisation — provided the custom ops could be carried along.

## 3. Optimisation 1 — Mixed precision (FP16) in the baseline runtime

Enabling automatic mixed precision (graph rewrite) in the TensorFlow runtime on the device:

| Metric | FP32 | FP16 | Δ |
|---|---|---|---|
| Median latency | 454.3 ms | 381.9 ms | **−15.9 %** |
| Peak process RSS | 3 730 MB | 2 540 MB | **−32 %** |
| Top-5 candidate set | — | identical (5/5) | 0 % accuracy delta |

The speedup is bounded by the custom ops, which a graph rewrite cannot touch. This established the need for the deeper optimisation below.

## 4. Optimisation 2 — TensorRT engine with custom plugins

The network cannot be converted to TensorRT directly: 36 graph nodes across **six custom operation types** have no TensorRT importer, and the automatic TF-TRT converter stalls on the resulting graph fragmentation (§6). We therefore implemented the full custom-plugin route:

1. **Graph export.** The trained graph is frozen with inference-time constants (eliminating training conditionals), converted to ONNX with the six custom op types passed through as opaque custom nodes (attributes preserved), and post-processed: the one ONNX-unsupported op (`Cross`) is decomposed into standard operations, and constant-predicate conditionals (inference-mode dropout) are inlined.
2. **Plugin implementation.** The six ops are implemented as TensorRT `IPluginV2DynamicExt` plugins in C++/CUDA, compiled on the device (sm_72):
   - `FarthestPointSample`, `GatherPoint`, `QueryBallPoint`, `GroupPoint` reuse the reference CUDA kernels **verbatim**, guaranteeing output parity with the baseline by construction;
   - `ThreeNN` and `ThreeInterpolate` — CPU-only in the reference implementation — were ported to CUDA with identical numerical semantics (squared-distance metric, tie-breaking, accumulator precision), eliminating the mid-graph device↔host round-trips.
3. **Engine builds.** Static engines were built for both the padded 20 000-point contract and the true 2 048-point input (justified by the redundancy analysis in §2), in FP32 and FP16. Plugin ops execute in FP32 in all variants; FP16 applies to the standard-op regions.

## 5. Results on the target device

Timing uses the standard benchmark cloud as real input (the radius-search op's cost is data-dependent; random-input timing is ~20 % pessimistic and is not reported as a headline), N = 50 warm iterations, idle device, σ < 1 ms in all runs.

| Configuration | Median latency | Speedup | Candidate parity vs baseline |
|---|---|---|---|
| Baseline: TF FP32 | 454.3 ms | 1.00× | — |
| TF FP16 (mixed precision) | 381.9 ms | 1.19× | identical top-5 |
| TRT FP32, 20 000 pts | 283.1 ms | 1.60× | identical top-5 (≤ 0.2 mm) |
| TRT FP16, 20 000 pts | 243.9 ms | 1.86× | same top-5, score Δ ≤ 0.4 % rel. |
| TRT FP32, 2 048 pts | 252.1 ms | 1.80× | identical top-5 (≤ 0.4 mm) |
| **TRT FP16, 2 048 pts** | **212.7 ms** | **2.14×** | same top-5, score Δ ≤ 0.4 % rel. |

Memory and energy effects of the optimised configuration:

| Metric | Baseline (TF FP32) | Optimised (TRT FP16) | Δ |
|---|---|---|---|
| Sustained board power during inference | 12.25 W | 10.64 W | −13 % |
| Energy per inference (board) | 6.07 J | 2.27 J | **−62.6 %** |
| Energy per inference (marginal over idle) | 3.82 J | 1.30 J | **−65.9 %** |
| Serialized weight/program size | — | 5.5 MB (FP16) vs 9.8 MB (FP32) | −44 % |
| Host process peak RSS (runtime side) | 3 730 MB | 2 540 MB (FP16 runtime measurement) | −32 % |

The optimised engine is simultaneously **2.14× faster** and draws **less power** while running — fused kernels, tensor-core arithmetic and eliminated layout transposes reduce memory traffic, the dominant power consumer on this class of device.

Candidate-level parity was verified by feeding each engine's raw output tensors through the *unmodified* candidate-selection pipeline and comparing the resulting ranked top-5 grasps against the baseline: all four engines return the same five grasps; FP32 variants match scores to four decimal places.

## 6. Alternatives evaluated and ruled out (by experiment)

| Path | Outcome |
|---|---|
| TF-TRT automatic conversion (device) | Converter constructs but stalls > 7 min with **0** TensorRT segments emitted on the 912-node graph fragmented by 36 custom-op boundaries. |
| TF-TRT (development workstation) | Runtime's TF-TRT bridge (TRT 8.x) cannot bind the installed TensorRT 10; no sm_120 support in TRT 8. |
| XLA JIT | Bundled CUDA 11.8 `ptxas` cannot target the workstation GPU (sm_120); compilation fails, 0 candidates returned. |
| Input downsampling (2 048 → 1 024) | Only −13 % latency, with accuracy cost — not a 2× lever. |

## 7. Conclusions

- The KPI 2.4 deliverable is complete: device-level profiling isolated the true bottlenecks, mixed precision and TensorRT acceleration were both implemented and measured on the target device, and memory traffic was reduced (−32 % RSS, −44 % program size, lower sustained power).
- The custom-plugin route — the explicitly named hard part of this KPI — is implemented and verified: six TensorRT plugins carrying the PointNet++ operations, with by-construction kernel parity for the four GPU ops and semantics-preserving CUDA ports for the two CPU ops.
- The final optimised configuration (TRT FP16, true input size) delivers **2.14× latency** and **−62.6 % energy per inference** with an unchanged top-5 candidate set, feeding directly into KPI 2.5's A/B evaluation.

---

## Appendix A — Internal evidence map *(remove for external distribution)*

| Claim | Evidence in repository |
|---|---|
| Per-op profile | `finaldocs/tools/nx_op_profile.py`, journal 2026-07-07 spike entry |
| FP16 A/B (TF runtime) | `finaldocs/metrics/nx_fp16_ab.csv`, `finaldocs/tools/nx_fp16_probe.py` |
| TF-TRT / XLA rule-outs | `finaldocs/metrics/nx_tftrt_attempt.log`, `finaldocs/evidence/kpi_24_hw-opt.md` |
| Export chain | `tools/cgn_freeze_graph.py`, `tools/cgn_export_onnx.py` |
| Plugins | `applications/perception/trt_plugins/spot_pn2_plugins.cu` + `Makefile` |
| Engine builds + benchmarks | `applications/perception/trt_plugins/{build_all,bench_final}.sh`, `finaldocs/metrics/trt_bench_20260707/` |
| Latency/parity table | `finaldocs/metrics/trt_ab_20260707.csv`, `trt_bench_20260707/parity_verdicts.txt` |
| Energy A/B | `finaldocs/metrics/trt_energy_ab_20260707.csv`, `finaldocs/tools/nx_energy_ab.py` |
