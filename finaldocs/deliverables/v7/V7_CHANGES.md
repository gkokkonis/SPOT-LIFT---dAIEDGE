# v7 — what changed vs v6 (for the presenter)

**Date:** 2026-07-07 · **Decks:** `SPOT_dAIEDGE_M2.1_v7.pptx` (EN, official) +
`SPOT_dAIEDGE_M2.1_v7_EL.pptx` (Greek twin) · **52 slides** (v6 was 48).

## The one-line story
Since v6, the open KPI 2.5 latency target was **met**: the six PointNet++
custom ops were implemented as TensorRT plugins (the reviewer-suggested
route) → native engine on the Jetson → **2.14×** (454.3 → 212.7 ms) with the
**same top-5 grasps** (≤0.4% rel.) and **−62.6% energy per inference**.
KPI 2.5 is now **all three criteria met**; KPI 2.4's named gap (on-device
TensorRT custom plugins) is closed.

## New slides (4)
| # | Slide | Key message |
|---|---|---|
| 30 | KPI 2.4 — six TensorRT custom plugins, implemented | 4 kernels verbatim (parity by construction) + 2 CUDA ports |
| 33 | KPI 2.5 — the ×10 padding is inert | duplicates invisible to FPS & max-pool → true 2 048-pt input, mathematically equivalent |
| 37 | KPI 2.5 — energy, second reading: compute A/B | 6.07 → 2.27 J = −62.6%; engine draws *less* power |
| 51 | Data appendix — TensorRT A/B tables | latency/parity + energy rows, from the bundled CSVs |

## Updated slides (facts corrected)
- **Perception cost preview:** "~93% custom ops" → **measured 50.4%** (device profiling).
- **KPI 2.4 TF-TRT slide:** reframed — the automatic path fails, the plugin path (next slide) succeeds; "future work" wording removed.
- **KPI 2.5 targets table:** all three results filled in with ✓.
- **KPI 2.5 latency slide:** full rewrite — engine table, 2.14× stat.
- **KPI 2.5 accuracy slide:** candidate parity for the TRT engines (strictest check: unmodified selection code).
- **Measurement map:** +3 TRT rows (latency / parity / energy), edge baseline row now cites `nx_fp16_ab.csv`.
- **Scorecard + contributions + Q&A backup:** all-three-met language; new Q&A entries ("how was 2× reached", "does it include transport — no, boundary stated").

## Presenter notes
- The v6 presenter guides remain valid for the unchanged 44 slides; the four
  new slides are self-explanatory tables (this file is the delta note).
- New bundled data: `data/trt_ab_20260707.csv`, `data/trt_energy_ab_20260707.csv`.
- Honesty lines to keep if asked: 2.14× is the model-inference A/B (transport
  identical in both arms, boundary stated on the Q&A slide); FP16 tensor-level
  drift exists but the candidate-level delta is ≤0.4% relative (0.0014 absolute) vs the 5% budget.
