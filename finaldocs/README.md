# finaldocs/ — Single Source of Truth

**Read ONLY from this folder.** The project's docs had become a mess of dated
progress reports, handoffs, and stale/wrong numbers. That sprawl is archived in
**`old_docs/`** (historical only — may contain wrong figures, e.g. the retired
"38% energy" NX-vs-desktop claim). This folder holds the **current, correct**
picture. Last reorganised: 2026-06-03.

## Start here
| File | What it is |
|------|------------|
| **[`STATUS.md`](STATUS.md)** / [`STATUS_EL.md`](STATUS_EL.md) | Where every KPI stands: what works + real numbers, problems, fixes (EN + GR) |
| **[`NEXT_STEPS.md`](NEXT_STEPS.md)** / [`NEXT_STEPS_EL.md`](NEXT_STEPS_EL.md) | Prioritised roadmap (EN + GR) |
| [`KPI_VALIDATION_REPORT.md`](KPI_VALIDATION_REPORT.md) | The reviewer-facing validation report (per-KPI verdicts) |
| [`journal.md`](journal.md) | **The strict live log** — what we tried, confirmed working/broken. Append here; status flips to ✅/❌ only on explicit user confirmation |
| [`goals/`](goals/) | **Official KPI definitions** (dAIEDGE Milestone 2.1) — `goals/goals` + `goals/image.jpeg`. The authority for what each KPI requires |
| [`jetson_setup.md`](jetson_setup.md) | NX deployment runbook (specs, Docker, networking, daily commands) |
| [`jetson_ekf_ablation.md`](jetson_ekf_ablation.md) | EKF-vs-naive ablation (real data) |
| [`HOW_TO_RUN.md`](HOW_TO_RUN.md) | Run/present the demo offline |
| [`evidence/`](evidence/) | Per-KPI evidence write-ups (file:line + numbers) |
| [`metrics/`](metrics/) | Raw numbers: CSVs, pytest logs, energy timeseries, downsample probe |
| [`tools/`](tools/) | Measurement scripts (`analyze_nx_energy.py`, `nx_downsample_probe.py`) |
| [`thesis_title_options.md`](thesis_title_options.md) | Thesis framing / title options |

## KPI status at a glance (official Milestone 2.1 definitions)
| KPI | Status |
|-----|--------|
| 2.1 Perception pipeline | ✅ done |
| 2.2 Bayesian decision block | ✅ done (caveats: UKF-vs-EKF naming, synthetic torque, re-grasp action gated) |
| 2.3 Deployment on Jetson NX | ✅ done (live-confirmed) |
| 2.4 Hardware-aware optimisation | 🟡 partial (FP16 on desktop; on-device TensorRT + profiling pending) |
| 2.5 Challenge performance KPIs | 🟡 2 of 3 (accuracy ✅; **energy ✅ −33.4%** task-energy/lift, parity-verified on NX; 2× latency ❌ structurally hard) |

Full detail + the honest reasoning in `STATUS.md`.

## What's NOT here (on purpose)
- **`old_docs/`** — archive of all superseded docs. Don't trust its numbers.
