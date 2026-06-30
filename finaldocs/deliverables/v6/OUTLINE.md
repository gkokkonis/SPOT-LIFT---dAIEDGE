# Milestone 2.1 — v6 Deliverable OUTLINE (the committee deck)

> **Status: DRAFT FOR APPROVAL.** This is the agreed structure before any slide is built.
> Build order: approve this outline → build **act by act** (ACT 0–1 first, review, then ACT 2, …).
>
> **Decisions locked (2026-06-23):**
> - **Languages:** one **English** `.pptx` deck + **two** per-slide analysis docx (**EN + EL**). The professors present the EN deck; the EL docx is so we understand it (not native English).
> - **Math depth:** **full equations + measurement tables on the slides** (EKF predict/update, energy formula, Rayleigh miss model). Committee-grade rigor.
> - **No judgment colors.** No orange/red "partial/fail" coloring anywhere. We state *what we did* and show *numbers*; grading is the committee's job. Neutral palette only.
> - **Length:** ~46 slides, 30–40 min. 2.6 is mentioned but **not** a focus; the weight is on the story (problem → tools → state machine → architecture → KPIs) and the **measurement methodology + tables** so it reads as credible as possible.
> - **Videos:** naive-vs-EKF clips. The user picks the best 2–3 (some of the 20+20 look fake); we do **not** show all runs. We *always* state how energy was measured and show measurement tables.
> - **NO Spot stills/screenshots in the deck.** The phase frames have a visible ~10 cm jaw-to-cube gap (the IK limit) and look wrong. The robot appears **only** in the user-selected video clip (ACT 7). Everywhere else uses clean diagrams/tables; *how the grasp works* is written out in the analysis docx, not shown as a bad screenshot.

---

## Output files (target tree)

```
finaldocs/deliverables/v6/
  SPOT_dAIEDGE_M2.1_v6.pptx              # the ~46-slide English deck
  SPOT_dAIEDGE_M2.1_v6_analysis_EN.docx  # per-slide analysis (English)
  SPOT_dAIEDGE_M2.1_v6_analysis_EL.docx  # per-slide analysis (Greek)
  SPOT_dAIEDGE_M2.1_v6.pdf               # PDF export of the deck
  OUTLINE.md                             # this file
  video/                                 # naive_vs_EKF clips the user drops in
  assets/                                # generated figures used by the deck
```

Build via a new `tools/build_v6_*.py` family (mirrors the existing `build_demo_*` /
`build_m21_*` tooling: python-pptx + python-docx in `venv/`, matplotlib for figures,
libreoffice headless for the PDF).

**Design language:** neutral, data-forward. Dark-text-on-light, one accent color (blue),
one neutral gray for "open items". No red/green/orange status fills. Every data slide
carries a small source caption (e.g. `source: nx_fp16_ab.csv, N=25`).

---

## The companion docx (per-slide analysis)

For **every** slide the docx has a section:
- **Slide N — <title>**
- *On the slide:* the bullets/table/figure that appear.
- *Talking points:* 1–3 paragraphs the presenter reads (30–40 min total).
- *The detail behind it:* the math derivation, the measurement program, the caveat — the
  stuff too heavy for the slide but needed to answer committee questions.

---

# THE SLIDES

Legend: **[T]** = table on slide, **[EQ]** = equation on slide, **[FIG]** = figure/chart,
**[DIAG]** = diagram, **[IMG]** = screenshot/photo, **[VID]** = video placeholder.

## ACT 0 — Opening (2)

**S1 · Title.** "SPOT-LIFT: Bayesian Grasping on the Edge" · dAIEDGE Open Call —
Milestone 2.1 · institution / team · date. [IMG] hero render of Spot+arm+cube.

**S2 · Agenda.** The 8 acts as a roadmap. Sets the 30–40 min expectation.

## ACT 1 — The problem & the goal (4)

**S3 · The challenge.** A robot must grasp reliably *under uncertainty*, and the whole
pipeline must run on an *embedded* device, not a workstation. One-line problem statement.

**S4 · Why it's hard.** Perception is noisy (point clouds, occlusion); the payload mass
is unknown; the embedded GPU is ~3.7× slower than the desktop. Three concrete frictions.

**S5 · What success means — the KPI contract.** [T] the 6 KPIs verbatim (number, title,
weight, deliverable, due date). Neutral — no status column yet. This is the rubric the
whole talk answers.

**S6 · Where this sits.** dAIEDGE Open Call → Milestone 2.1 is the "achieve & benchmark
on the target device" milestone. One-paragraph framing.

## ACT 2 — Tools, libraries, platform (5)

**S7 · The robot.** Boston Dynamics Spot + 7-DoF arm + gripper. [T] arm joint limits
(sh0…f1x, from the SDK spec). [IMG] arm render. Note: simulated arm, real kinematics.

**S8 · The simulator.** NVIDIA Isaac Sim 5.1 on PhysX. Why simulate (repeatable A/B,
no hardware risk, ground-truth available). [IMG] viewport.

**S9 · Perception stack.** Contact-GraspNet → PointNet++ → ranked top-5 6-DoF grasps,
from a 2048-point PhysX raycast cloud. [DIAG] cloud → PointNet++ → candidates.

**S10 · Reasoning stack.** A 2-D **EKF** Bayesian filter (state = payload mass + grasp
stability). Math libs: numpy (production), JAX/Dynamax (explored, parity-verified). One
line on why EKF not UKF (low-D, mildly nonlinear).

**S11 · Edge & middleware — the full stack.** [DIAG] one architecture diagram: Isaac Sim
(desktop) — ROS 2 CycloneDDS (domain 42) — Docker containers — Jetson Orin NX. Lists every
tool in one place.

## ACT 3 — The grasp state machine (4)

**S12 · The demo task + V-flow.** Spawn cube → grasp → lift. The phase list:
V_REACH → V_PRE_GRASP → V_DESCEND → V_GRASP → V_LIFT → V_HOLD → V_RELEASE.

**S13 · State-machine diagram.** [DIAG] the 7 phases as a flow with the per-phase trigger
(settle gate, proximity gate, contact). Durations/rates noted.

**S14 · Planning one grasp.** [DIAG] perception candidate → IK retarget to the
`arm0_arm_link_fngr` frame (top-down) → joint targets → execute. The REACH-only IK gate.

**S15 · Grasp formation + contact.** The FixedJoint "magnet" forms when the jaw is within
a proximity tolerance of the cube (natural-pose, no teleport; seat-glide draw-in). How
release works (down-nudge + velocity damp so the cube doesn't fling).

## ACT 4 — Architecture evolution (5)

**S16 · v1 — Desktop-only.** [DIAG] sim + perception + brain all on the RTX 5080
workstation. The starting point. Everything in one process space.

**S17 · v2 — Edge split.** [DIAG] sim stays on the desktop; the **brain (EKF) + perception
run on the Jetson NX**; they talk over ROS 2. This is the deployment the KPIs demand.

**S18 · How the two machines talk.** ROS 2 topics (point cloud out, candidates back,
observations → decision), CycloneDDS domain 42, cross-subnet routing. [T] the round-trip
budget: graspnet 816 ms (476 inference + 340 ROS), brain 50 ms.

**S19 · Naive vs EKF — the conceptual difference.** Naive = blind targeting, retries on
miss (no state estimate). EKF = estimates mass+stability, commits first try, gates
PROCEED/WAIT/ABORT. [DIAG] side-by-side decision flow.

**S20 · Why the split is the point.** The edge split is *what KPI 2.3/2.4/2.5 measure*.
Bridges into the KPI act.

## ACT 5 — KPIs, the core (18) — tables + equations on every slide

### KPI 2.1 — Perception pipeline (15%)
**S21 · What it asks + what we built.** Verbatim KPI text. CGN → logged top-5 6-DoF
candidates, desktop **and** NX.
**S22 · Evidence + latency.** [T] CGN latency: desktop FP32 **129.07 ms** (p50 127.38 /
p95 136.74, N=20), FP16 **119.67 ms**; NX steady **476 ms** (3.7×); cold load 33 s / ~16 s.
Source: `cgn_bench_1779963695.csv`, journal NX entry.

### KPI 2.2 — Bayesian decision block (15%)
**S23 · What it asks + the EKF.** Verbatim text. State x = [mass m, stability s]ᵀ;
torque observation → mass via arm dynamics; gate PROCEED/WAIT/ABORT.
**S24 · The math.** [EQ] EKF predict: x̂ₖ|ₖ₋₁ = F x̂ₖ₋₁, Pₖ|ₖ₋₁ = F Pₖ₋₁Fᵀ + Q.
[EQ] update: K = P Hᵀ(H P Hᵀ + R)⁻¹, x̂ = x̂ + K(z − h(x̂)), P = (I − K H)P. Note F≈I
(slowly varying), the gate threshold on the stability posterior.
**S25 · Evidence.** [T] mass estimate **0.102 kg vs 0.10 truth (2% err)**; 26/27 offline
tests pass; EKF-vs-naive false positives: **naive 1/6 spurious abort, EKF 0/12**; mass
range EKF 0.11–0.20 vs naive 0.01–0.29 (unusable). Source: `kpi_ablation_*.csv`.

### KPI 2.3 — Edge deployment (20%)
**S26 · What it asks + the 2 containers.** Verbatim text. `spot_graspnet` + `spot_brain`
live on the Orin NX, real inference, cross-machine ROS 2.
**S27 · Evidence — functional equivalence + readiness.** [T] live ROS round-trips
(graspnet 816 ms, brain 50 ms), 5/5 candidates over ROS, EKF on-device, mass 2% err.
[IMG] dashboard showing the live NX link.

### KPI 2.4 — Hardware-aware optimisation (15%)
**S28 · What it asks + FP16.** Verbatim text. Mixed precision (TF auto-mixed-precision,
fp16 compute on Volta Tensor Cores, fp32 weights).
**S29 · How we measured.** The program: `nx_fp16_probe.py`, `docker exec` into the running
container, N=25 warm inferences, same synthetic 2048-pt cloud, idle node. Reproducible.
**S30 · Results + the TensorRT wall.** [T] FP16 vs FP32 on NX: median **454.3 → 381.9 ms
(−15.9%)**, peak RSS **3730 → 2540 MB (−32%)**, candidates **identical (0% accuracy
delta)**. Then the honest wall: TF-TRT stalls — **36 PointNet++ custom ops, no TRT
converter exists**, >7.2 min, 0 engines. Source: `nx_fp16_ab.csv`, `nx_tftrt_attempt.log`.

### KPI 2.5 — Challenge A/B (25%) ⭐ centerpiece
**S31 · The three targets.** [T] verbatim: ≤2× latency reduction; ≤5% accuracy delta;
≥30% energy/successful-lift. The deliverable = A/B results.
**S32 · Latency result (honest).** ~1.3–1.5× — capped because ~93% of inference time is
custom PointNet++ CUDA ops generic optimisation can't touch. Stated plainly as the open
target, neutral (no red).
**S33 · Accuracy result.** **0% delta** — FP16 candidate set bit-identical to FP32 (top-5).
**S34 · Energy — methodology.** [EQ] E_lift = active_task_time × P_arm (P_arm ≈ 24 W).
Naive retries on misses → more cycles → more energy; EKF commits first try. Measured per
**successful lift** (the KPI's wording). Seeded reproducible RNG (`np.random.default_rng`),
σ=0.04, tol=0.05, retry cap=3, pinned seeds 0–19. The program: `energy_ab.py`.
**S35 · Energy — result.** [T] naive **314 J / 1.7 attempts** vs EKF **209 J / 1.0** →
**−33.4%**. [FIG] `naive_vs_ekf_energy.png` bar chart. Verified machine-independent
(identical 33% recomputed on the NX). Honesty line: this is *task-execution* energy per
successful lift, not compute energy (compute ≈ −7–16%).
**S36 · Energy — would it hold over a million runs?** [FIG] `energy_convergence.png`:
reduction vs #runs converges to **~35%** with a tight **95% CI**; our 20-run 33.4% is a
slightly conservative sample. [EQ] per-attempt miss prob (Rayleigh): p = exp(−tol²/2σ²)
= exp(−0.781) ≈ **0.46**. Monte-Carlo over 1,000,000 runs.

### Scorecard bridge
**S37 · KPI 2.6 + status snapshot.** One line on 2.6 (software release — packaging stage,
later deadline 15-08). [T] all 6 KPIs with weight + a *neutral factual* status (e.g.
"A/B results delivered; 2 of 3 targets met") — **no color fills**.
**S38 · Weighted snapshot.** [T] weighted completion by KPI → overall figure, stated as a
fact. No grade, no color.

## ACT 6 — Measurement methodology deep-dive (2)

**S39 · The harness — "with what program".** `energy_ab.py` (pure module), seeded RNG for
reproducibility, the A/B CSV pipeline (`naive_vs_ekf_timing.csv`), on-device parity runner
(`nx_energy_check.py`). How anyone can re-run and get the same 33.4%.

**S40 · The statistics.** [EQ] the Rayleigh miss model end-to-end; expected attempts under
the retry cap; Monte-Carlo → confidence interval. [FIG] convergence again, annotated. This
is the "math behind everything" slide.

## ACT 7 — Videos (2)

**S41 · Naive vs EKF — see it.** [VID] the 2–3 best clips (user-selected). What to watch:
naive retries/fumbles, EKF commits clean. One caption tying it to the −33.4%.

**S42 · From video to number.** [T] how the clip maps to the measured energy (active task
time × arm power), so the video isn't anecdotal — it's the same quantity we tabulated.

## ACT 8 — Where we stand & close (3)

**S43 · Scorecard, all six.** [T] the full neutral scorecard (facts + numbers, no colors).
What's delivered, what's open (TensorRT, 2.6) stated plainly.

**S44 · Contributions.** Bullet the concrete artifacts: live edge pipeline on NX, the EKF
brain, FP16 profiling, the reproducible energy A/B + statistical robustness, the deck.

**S45 · Thank you / Q&A.** Backup-slide pointer.

**S46 · (Backup) Hard-question answers.** Hidden/appendix: the honest answers (compute vs
task energy, why not 2× latency, UKF vs EKF, the 38% retired claim). For Q&A only.

---

## Data sources every table cites (no invented numbers)
- `finaldocs/metrics/METRICS.md` — the master metrics file (every number cites its CSV).
- `finaldocs/metrics/naive_vs_ekf_timing.csv` + `naive_vs_ekf_energy.png` — energy A/B.
- `finaldocs/metrics/energy_convergence.png` — 1M-run robustness.
- `finaldocs/metrics/nx_fp16_ab.csv` — FP16 A/B.
- `finaldocs/metrics/cgn_bench_1779963695.csv` — CGN latency.
- `finaldocs/metrics/kpi_ablation_*.csv` — EKF-vs-naive ablation.
- `finaldocs/metrics/nx_tftrt_attempt.log` — TensorRT wall.
- `finaldocs/goals/KPIS_EXPLAINED.md` + `image.jpeg` — KPI verbatim text + weights.
- `finaldocs/evidence/kpi_2*.md` — per-KPI evidence narratives.

## Build sequence (act by act, each ends with a user review)
1. **ACT 0–1** (S1–S6) — opening + problem/goal. Establish the visual template.
2. **ACT 2** (S7–S11) — tools/platform.
3. **ACT 3** (S12–S15) — state machine.
4. **ACT 4** (S16–S20) — architecture evolution.
5. **ACT 5** (S21–S38) — KPIs (the bulk; sub-review per KPI if needed).
6. **ACT 6–7** (S39–S42) — methodology + videos.
7. **ACT 8** (S43–S46) — close.
8. **Assemble** — per-slide analysis docx (EN+EL), PDF export, README.
