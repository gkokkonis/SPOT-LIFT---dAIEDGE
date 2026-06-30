# SPOT-LIFT v6 — presenter timing plan

Target: **~41 min talk + ~10 min Q&A**. The KPIs (ACT 5) carry the weight — never compress them.
The deck is **44 slides** (incl. KPI 2.6 and a 3-slide video act with an embedded side-by-side clip).

| Act | Section | Slides | Time | The spine — what you say |
|----|---------|:--:|:--:|---|
| 0 | Opening | S1–S2 | **1.5 min** | Title + 20-sec agenda. Don't linger. |
| 1 | Problem & goal | S3–S5 | **3 min** | Mission + 3 frictions→3 pillars; the 6-KPI rubric; where the milestone sits. |
| 2 | Tools & platform | S6–S10 | **4 min** | Spot arm, Isaac Sim, Contact-GraspNet, EKF, ROS 2 + Jetson. ~45 s each. |
| 3 | State machine | S11–S14 | **3.5 min** | The 7 V-flow phases + how one grasp is planned/formed. |
| 4 | Architecture | S15–S19 | **4 min** | Desktop-only → edge split (brain on NX), how they talk, naive vs EKF. |
| 5 | **KPIs — the core** | S20–S35 | **14 min** | 2.1–2.6 (breakdown below). |
| 6 | Methodology | S36–S37 | **2.5 min** | The master measurement map + the harness. |
| 7 | **Demonstration (video)** | S38–S40 | **6 min** | Explain the dashboard → **play the side-by-side clip (a few min)** → clip-to-number. |
| 8 | Where we stand | S41–S44 | **2 min** | Scorecard + contributions + thank-you. |
| — | **Talk total** | 44 | **~41 min** | |
| — | Q&A | backup | **~10 min** | Backup slide for hard questions. |

### Inside ACT 5 (the 14 min)

| KPI | Time | Emphasis |
|-----|:--:|---|
| 2.1 Perception | 1.5 min | candidates + latency table |
| 2.2 Bayesian EKF | 2.5 min | the EKF maths + the false-positive evidence |
| 2.3 Edge deploy | 1.5 min | 2 containers, live ROS round-trips |
| 2.4 HW-opt | 2.5 min | *how we measured* + FP16 result + TensorRT wall |
| 2.5 Challenge A/B ⭐ | **5 min** | the 3 targets, energy methodology, 33.4%, robustness |
| 2.6 Software release | 1 min | release artifacts + clean-build verified |

### Inside ACT 7 — the video (6 min)

| Slide | Time | What you do |
|-------|:--:|---|
| S38 Explain | ~75 s | read the dashboard fields + what to watch (EKF first-try vs naive 1–4 retries) |
| S39 Video | **~3–4 min** | press play; **narrate over the clip** (it loops). EKF lifts first-try; naive retries; finger drifts 13→23→35 cm; each retry = energy |
| S40 Clip→number | ~45 s | tie what they saw to the −33.4% (attempts → motion time → joules) |

> The video is **embedded** in the .pptx (plays inline + fullscreen in **PowerPoint**). In **LibreOffice
> Impress** it may show only the poster — if so, double-click the file in `video/` to play it externally,
> or present from PowerPoint. The clip is a loop, so it is fine to talk over it and stop whenever ready.

### Pacing rules
- ~**45 s/slide** average; maths/data slides (2.2, 2.5 energy) get **60–75 s**, transitions **20–30 s**.
- Running long? Compress **ACT 2 and ACT 4** to bullets. **Never compress ACT 5 or the video.**
- Each section header in the analysis docx carries its per-slide time so you can rehearse to the clock.
