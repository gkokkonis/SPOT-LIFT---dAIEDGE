# Milestone 2.1 — v6 deliverable (the full-story committee deck)

**dAIEDGE Open Call · SPOT-LIFT: Bayesian Grasping on the Edge**

A 42-slide deck that explains the whole project from the ground up — goal → tools →
grasp state machine → desktop-to-edge architecture → the KPIs (the graded core) →
methodology → demo → scorecard. Built for professors to present to the committee.

## What to open

| File | What it is |
|------|-----------|
| **`SPOT_dAIEDGE_M2.1_v6.pptx`** | The deck to present (42 slides, English). |
| **`SPOT_dAIEDGE_M2.1_v6.pdf`** | PDF of the deck (for screen/handout). |
| **`SPOT_dAIEDGE_M2.1_v6_analysis_EN.docx`** | Per-slide analysis — what's on each slide, what to say, the detail behind it, and a time. **English.** |
| **`SPOT_dAIEDGE_M2.1_v6_analysis_EL.docx`** | The same analysis in **Greek** (Ελληνικά), so the team understands every slide. |
| `..._analysis_EN.pdf` / `..._analysis_EL.pdf` | PDF versions of the analysis. |
| `TIMING.md` | The ~37-minute timing plan (minutes per act, pacing rules). |
| `OUTLINE.md` | The full slide-by-slide outline + the design rules. |

## Before you present — add the demo clips
Drop your 2–3 chosen naive-vs-EKF clips into **`video/`** as `naive_on_NX.mp4` and
`ekf_on_NX.mp4` (or your names) and link them on **slide 37**. The deck shows clean
placeholders there until you do. The robot appears **only** in these clips — no other
slide uses a robot screenshot.

## How it's built (design rules)
- **English deck, EN + EL analysis** — the professors present the English deck; the
  Greek analysis is so the team understands every slide.
- **Full equations + data tables on the slides** — the EKF predict/update equations,
  the energy formula, the Rayleigh miss model, and a measurement table on every KPI
  with a *"Measured on / Program / Source"* column.
- **No pass/fail colours.** The deck states what we did and shows numbers; the grading
  is the committee's. Neutral palette only (blue accent; green is the brand strip).

## The arc (8 acts, ~37 min)
0. Opening (title + agenda)
1. The problem & the goal — the challenge, the KPI contract, where the milestone sits
2. Tools & platform — Spot, Isaac Sim, Contact-GraspNet, the EKF, the full stack
3. The grasp state machine — the 7 phases, planning, formation/release
4. Architecture evolution — desktop-only → edge split (brain on the Jetson)
5. **The KPIs (2.1–2.5)** — the graded core, with equations + measurement tables
6. Measurement methodology — the master "where every number comes from" table
7. Demonstration — naive vs EKF on video
8. Where we stand — scorecard, contributions, Q&A backup

## Headline results (all measured, all traceable)
- Full perception + EKF pipeline runs **live on the Jetson Orin NX** over ROS 2.
- **FP16:** −16% latency, −32% memory, **0%** accuracy delta (on the device).
- **Energy:** **−33.4%** per successful lift (naive 314 J / 1.70 attempts → ours
  209 J / 1.00), verified on-device, and stable — converges to ~35% over 10⁶ runs.
- **KPI 2.5:** accuracy + energy targets met; the 2× latency target is the open item
  (~93% custom PointNet++ ops, no TensorRT path).

## Rebuild (if you edit content)
```bash
./venv/bin/python tools/build_v6_pptx.py     # the deck
./venv/bin/python tools/build_v6_docx.py      # EN + EL analysis
# PDFs: soffice --headless --convert-to pdf <file>
```
