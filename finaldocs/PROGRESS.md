# Project Progress — SPOT-LIFT (zero → today)

> **Purpose:** a step-by-step record of what we built, in order, with minimal text.
> Review/edit this, then we expand each step into a full DOCX section with figures.
> **Deliverable context:** dAIEDGE / NVIDIA Open Call, Milestone 2.1 (KPIs 2.1–2.5).
> _Draft — edit freely._

---

## At a glance — KPI scorecard

| KPI | What | Status |
|-----|------|--------|
| 2.1 Perception pipeline | Contact-GraspNet → ranked grasp candidates | ✅ Done |
| 2.2 Bayesian decision block | EKF mass+stability + decision gate | ✅ Done (minor caveats) |
| 2.3 Deployment on Jetson NX | Both containers live on NX, cross-machine ROS | ✅ Done |
| 2.4 Hardware-aware optimisation | FP16 measured; on-device TensorRT pending | 🟡 Partial |
| 2.5 Challenge performance KPIs | Accuracy ✅ · Energy −33.4% ✅ · 2× latency ❌ | 🟡 2 of 3 met |

---

## Phase 0 — Simulation foundation
- Boston Dynamics Spot **+ arm** stood up in **NVIDIA Isaac Sim 5.1** (`assets/spot_arm.usd`, `assets/campus_2.usd`).
- Scripted arm demo state machine: REACH → DESCEND → GRASP → LIFT → … → RELEASE.
- Core mechanics: Jacobian IK, joint-limit handling, depth camera via PhysX raycast, geometry tuning.
- _Result:_ a repeatable, key-triggered grab routine in sim.

## Phase 1 — Stable grasp + presentation layer
- Restored the best historical grasp (commit `2ab6c61`, wrist-flipped pose) + bucket throw.
- Added **HUD** (phase + timer), **dashboard** (telemetry + log), **viewport recorder**, **15 s watchdog**.
- _Result:_ a clean, watchable demo with on-screen state.

## Phase 2 — Bayesian "brain" (EKF) + first edge port
- Extracted the reasoning block: **EKF mass + stability estimation** with a PROCEED/WAIT/ABORT decision gate.
- Wired **ROS 2** transport (desktop loopback → cross-machine), ran the brain **on the Jetson NX**.
- _Result:_ decision block working locally and on-device (KPI 2.2 + first half of 2.3).

## Phase 3 — Perception (Contact-GraspNet) on the NX
- Containerised GraspNet + compile-ops scaffolding; brought the perception pipeline up **on the NX**.
- KPI 2.4: measured **FP16** graph rewrite (~7% desktop / ~16% NX); TF-TRT + XLA paths ruled out.
- _Result:_ GraspNet produces ranked candidates, local + on NX (KPI 2.1 + 2.3 complete).

## Phase 4 — Grasp reliability + closed-loop re-grasp
- New **"V" flow**: minimal detect → grasp → lift → hold → release using cube ground-truth approach.
- Fixed estimator backend (numpy default → fixed a 14× stall); fixed empty-lift false re-grasp.
- Wired the **grasp → EKF → re-grasp loop** (live-tunable) with telemetry.
- KPI validation pass; **docs reorganised → `finaldocs/` as single source of truth**.
- _Result:_ a perception→decision→action loop with recovery.

## Phase 5 — Demo-video polish
- EKF grasp fix (cube **stays in claws**, was flying off); cube-drop slip signal; f1x claw visibly grips.
- **Naive baseline** staged miss for the naive-vs-EKF contrast; NX-presentation dashboard.
- _Result:_ a presentable side-by-side naive vs EKF demo.

## Phase 6 — Energy KPI (2.5) — naive-vs-EKF A/B  ⭐ (today, 2026-06-13)
- **Method:** energy = active task time × avg arm power (time as a defensible energy proxy).
- **Naive** (no perception): blind-targets with random error → misses when error > gripper tolerance → **retries** (no artificial penalty). **Ours** (EKF/perception): targets correctly, succeeds first try.
- Built a pure, tested module (noise / energy / CSV / aggregation), batch driver, and chart.
- **Result (n=20 / n=10):** naive 1.70 attempts / 13.0 s / 314 J vs ours 1.0 / 8.7 s / 209 J → **−33.4% energy** (σ=0.04, cap 3, pinned seeds 0–19; parity-verified on the NX, 2026-06-22).
- Files: `finaldocs/metrics/naive_vs_ekf_timing.csv`, `…/naive_vs_ekf_energy.png`.

---

## Honesty notes (carry into the report)
- KPI 2.5 energy is measured as **task-execution energy** (active-time × avg-power, in sim), **not** compute-energy. The earlier compute A/B was only ~3.4%.
- The old **"38% energy"** (NX-vs-desktop) does **not** count toward KPI 2.5 (wrong comparison).
- **2× latency** is structurally hard: Contact-GraspNet is ~93% custom PointNet++ CUDA ops that generic optimisation can't speed up.
- Naive-vs-EKF gap is **emergent from real retries** (random miss roll vs a fixed tolerance), disclosed; results are reproducible with pinned seeds.

## Open / next
- KPI 2.4: on-device TensorRT + profiling report.
- Final energy figure locked at ~30–37% + recorded video of the runs.
- Regenerate the deliverable deck (next vN).
