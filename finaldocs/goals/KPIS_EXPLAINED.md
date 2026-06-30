# dAIEDGE Open Call — Milestone 2.1 KPIs (explained)

> **Source:** the official milestone table — `finaldocs/goals/image.jpeg`
> (clean recreations: `milestone_2.1_kpis_clean.png`, `milestone_2.1_kpis_upscaled.png`).
> This file extracts every KPI's text verbatim and adds, per KPI, **what it asks**,
> **the deliverable**, **the deadline**, and **where we honestly stand**.
> Total weight = 100%. **Overall ≈ 70% done** (see the scorecard at the bottom).

---

## The table at a glance

| # | KPI | Wt | Deliverable | Due | Our status |
|---|-----|----|-------------|-----|------------|
| 2.1 | Perception pipeline | 15% | Logged 6-DoF grasp candidates | 15-03-2026 | ✅ Done |
| 2.2 | Bayesian decision block | 15% | Posterior confidence logs (lift/re-pose/re-grasp) | 15-04-2026 | ✅ Done* |
| 2.3 | Deployment on embedded device | 20% | On-device execution logs + deployment validation report | 15-05-2026 | ✅ Done |
| 2.4 | Hardware-aware optimisation | 15% | Profiling logs + optimisation report (TensorRT, mixed precision) | 15-06-2026 | 🟡 Partial |
| 2.5 | Challenge performance KPIs | 25% | A/B evaluation results | 15-07-2026 | 🟡 2 of 3 |
| 2.6 | Software Release | 10% | Versioned SDK package | 15-08-2026 | ❌ Not started |

---

## KPI 2.1 — Perception pipeline · 15% · due 15-03-2026

**Official text:** *"Integration and validation of the perception pipeline producing stable 6-DoF grasp candidates under representative operating conditions."*
**Deliverable:** *Logged 6-DoF grasp candidates.*

**Plain meaning:** stand up the perception stage so that, from a sensor view of the scene, it reliably produces ranked **6-DoF** (position + orientation) grasp proposals — and **log** them as proof.

**What we did:** Contact-GraspNet runs from a 2048-point cloud (PhysX raycast) → PointNet++ → ranked **top-5** 6-DoF candidates, logged per cycle, locally **and** on the Jetson NX.

**Status: ✅ Done.** The logged candidate set is the deliverable and it exists.

---

## KPI 2.2 — Bayesian decision block · 15% · due 15-04-2026

**Official text:** *"Implementation of the UKF-based Bayesian decision block enabling uncertainty-aware lift / re-pose / re-grasp decisions based on posterior confidence."*
**Deliverable:** *Posterior confidence logs for lift/re-pose/re-grasp decisions.*

**Plain meaning:** add a probabilistic "brain" that, using a **Bayesian filter**, estimates the grasp state under uncertainty and decides **lift / re-pose / re-grasp**, logging its **posterior confidence**.

**What we did:** a 2-D **EKF** estimates payload **mass** + grasp **stability** and gates the action **PROCEED / WAIT / ABORT**; decisions + posteriors are logged. NX brain round-trip ~50 ms, mass estimate ~2% error, 26/27 offline tests pass.

**Status: ✅ Done\*.** \*Caveats we disclose: the brief names a **UKF**, we used an **EKF** (a valid Bayesian filter for this low-dimensional, mildly nonlinear problem); the torque signal is **synthetic** in sim (a one-line swap for a real force/torque sensor); auto-re-grasp is gated off in the demo.

---

## KPI 2.3 — Deployment on specific embedded device · 20% · due 15-05-2026

**Official text:** *"Deployment and validation of the complete Bayesian grasping pipeline on a specific embedded device (Jetson-class), confirming functional equivalence and performance readiness."*
**Deliverable:** *On-device execution logs and deployment validation report.*

**Plain meaning:** get the **whole** pipeline (perception + brain) actually **running on the Jetson** — not a workstation — and prove it behaves the same (functional equivalence) and is fast enough (performance readiness), with **logs + a validation report**.

**What we did:** two containers live on the Jetson Orin NX (`spot_graspnet` + `spot_brain`), real inference, cross-machine **ROS 2** (CycloneDDS, domain 42). Verified live this session: perception returns 5 candidates over ROS (warm ~630–700 ms), EKF runs on-device, dashboard shows the live link.

**Status: ✅ Done.** Biggest-weight KPI after 2.5; solid.

---

## KPI 2.4 — Hardware-aware optimisation · 15% · due 15-06-2026

**Official text:** *"Hardware-aware optimisation on the target embedded device of the Bayesian grasping pipeline (e.g. TensorRT acceleration, mixed precision, memory-traffic reduction), supported by profiling results."*
**Deliverable:** *(1) Profiling logs (latency, memory); (2) Optimisation report (TensorRT, mixed precision).*

**Plain meaning:** make the pipeline **faster/leaner on the device** using GPU-aware tricks — **TensorRT**, **mixed precision (FP16)**, memory-traffic cuts — and back it with **profiling**.

**What we did:** **FP16** mixed precision measured on the NX (**−16% latency, −32% memory**, candidates bit-identical) + profiling. The remaining time is ~93% custom PointNet++ CUDA ops.

**Status: 🟡 Partial.** FP16 + profiling ✅, but **on-device TensorRT (custom plugins) not done** — the explicitly-named hard part. The deliverable can still be produced as an **FP16 + profiling report** with TensorRT scoped as future work. *(Easy win: write that report.)*

---

## KPI 2.5 — Challenge performance KPIs achieved · 25% · due 15-07-2026 ⭐ biggest KPI

**Official text:** *"Final benchmarking and achievement of Challenge KPIs on the target embedded device:*
- *≤ 2× latency reduction (median end-to-end grasp cycle);*
- *≤ 5% inference accuracy delta;*
- *≥ 30% energy efficiency improvement per successful lift."*

**Deliverable:** *A/B evaluation results.*

**Plain meaning:** run a **baseline-vs-optimised A/B benchmark on the Jetson** and hit **three** numbers. The deliverable is the **A/B comparison results**.

| Sub-criterion | What to measure | Our result | Met? |
|---|---|---|---|
| **≤2× latency** | median end-to-end grasp cycle, baseline vs optimised → ~2× faster | ~1.3–1.5× (93% custom PointNet++ ops bound it) | ❌ |
| **≤5% accuracy delta** | optimised top-5 candidates vs baseline | **0%** (FP16 bit-identical) | ✅ |
| **≥30% energy / lift** | energy per successful lift, baseline vs optimised | **−33.4%** (naive 314 J / 1.7 attempts vs EKF 209 J / 1.0) | ✅ |

**Status: 🟡 2 of 3.** Deliverable (A/B results) is fully producible — all three measured.

**⚠️ Honesty notes (carry these):**
- **Energy** is measured as **task-execution energy** (active task time × avg arm power) — the perception-less *naive* baseline retries on misses → more cycles → more energy; the EKF succeeds first try. This holds **only** under the KPI's *"per successful lift"* wording. The *compute* energy (running inference) only improves ~7–10%, far below 30%. A committee meaning **compute** energy would see ~10%, not 33%. Verified machine-independent (identical 33% computed on the NX).
- **Latency** is the genuine wall: the model is ~93% custom CUDA ops generic optimisation can't touch. The only real route to 2× is custom TensorRT plugins (weeks, uncertain) **or** aggressive point-cloud downsampling (2048→1024/512 pts) **if** accuracy holds.

---

## KPI 2.6 — Software Release · 10% · due 15-08-2026

**Official text:** *"LTS-ready software release including containerised codebase, reproducible benchmark, configuration files, and documentation supporting deployment and evaluation."*
**Deliverable:** *Versioned SDK package.*

**Plain meaning:** package everything as a **long-term-support release** — containers, a **reproducible benchmark**, config files, docs — as a **versioned SDK**.

**Status: ❌ Not started.** Latest deadline (15-08); separate packaging stage.

---

## Scorecard — weighted completion

| KPI | Weight | Done | Contributes |
|-----|--------|------|-------------|
| 2.1 Perception | 15% | ✅ ~100% | 15.0 |
| 2.2 Bayesian | 15% | ✅ ~95% | 14.0 |
| 2.3 Edge deployment | 20% | ✅ 100% | 20.0 |
| 2.4 HW-aware opt | 15% | 🟡 ~50% | 7.5 |
| 2.5 Challenge A/B | 25% | 🟡 ~60% | 15.0 |
| 2.6 Software release | 10% | ❌ 0% | 0.0 |
| **Total** | **100%** | | **≈ 71%** |

- **Technical KPIs only (2.1–2.5 = 90% of weight): ~78% done.**
- **Easy writeups** (2.4 optimisation report + 2.5 A/B report from existing data) → **~77%**.
- **Remaining real work:** latency 2× (hard, custom TensorRT or risky downsampling), TensorRT itself (2.4), and the 2.6 release package.

---

## Evidence pointers
- KPI status (full detail): `finaldocs/STATUS.md`
- Energy A/B data + chart: `finaldocs/metrics/naive_vs_ekf_timing.csv`, `naive_vs_ekf_energy.png`
- On-device energy parity: `finaldocs/evidence/kpi_25_energy_on_nx.txt`
- Committee deck + EN/EL explainer scripts: `finaldocs/deliverables/v4/`
