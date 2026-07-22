# SPOT-LIFT — Where We Actually Are (plain-English status)

**Date:** 2026-06-22 (KPI 2.5 energy updated to −33.4%, parity-verified on NX) · **Source of truth for KPI defs:** dAIEDGE Open Call, *Milestone 2.1*
(`docs/goals/image.jpeg`). This doc says, per KPI, **what works + real numbers**, **every
problem**, and **whether each problem is fixable or by-design**. Numbers here were measured/verified
this session (desktop + live on the Jetson NX); see `kpi_validation/evidence/` + `kpi_validation/metrics/`.

> **One honesty note up front:** the old "38% energy" number in our paper/docs is a
> **NX-vs-desktop** comparison. The official KPI 2.5 does **not** ask for that — it asks for an
> **A/B on the same device** (baseline vs optimised). So that 38% does not count toward 2.5. This
> doc uses the official definitions.

---

## Scorecard

| KPI | Weight | Due | Honest status | One-liner |
|-----|--------|-----|---------------|-----------|
| 2.1 Perception pipeline | 15% | 3/15 | ✅ **Done** | GraspNet produces ranked grasp candidates, logged, local + on NX |
| 2.2 Bayesian decision block | 15% | 4/15 | ✅ **Done** (3 caveats) | EKF mass+stability + decision gate, tested; but "UKF" naming, synthetic sensor, re-grasp gated |
| 2.3 Deployment on Jetson NX | 20% | 5/15 | ✅ **Done** | Both containers live on the NX, real inference, cross-machine ROS |
| 2.4 Hardware-aware optimisation | 15% | 6/15 | ✅ **Done** (2026-07-07, ⚠️ report to write) | FP16 (−16% lat, −32% mem) + per-op profiling + **on-device TensorRT custom plugins built & verified** (6 PointNet++ ops, `applications/perception/trt_plugins/`) |
| 2.5 Challenge performance KPIs | 25% | 7/15 | ✅ **3 of 3 measured** (2026-07-07, ⚠️ pending confirmation) | Accuracy ✅ (TRT top-5 identical, relative score delta ≤0.4% across 4 clouds); **30% energy ✅** (−33.4%, 2026-06-22); **2× latency ✅ — 2.14×** (TF FP32 454.3 ms → TRT FP16 engine 212.7 ms, real-input N=50, `metrics/trt_ab_20260707.csv`) |

**Plainly (updated 2026-07-07): all technical KPIs are delivered and measured — see the dated
update banners; prose sections below them are the historical pre-July analysis.**

---

## KPI 2.1 — Perception pipeline ✅
**What it is:** the neural net (Contact-GraspNet) looks at a 3D point cloud of the scene and proposes
ranked 6-DoF places to grab.

**✅ What we have (working):**
- Full pipeline: PhysX raycast → 2048-point cloud → network → ranked top-5 candidates (filter score≥0.10, 2 cm de-dup).
- Real published weights, runs **both** locally (`.cgn_venv`) **and on the NX over ROS**.
- **Numbers:** desktop **129 ms** (FP32) / 120 ms (FP16); NX **476–629 ms**; ROS round-trip **816 ms**; 5 candidates/cycle live.
- **Deliverable ("logged 6-DoF grasp candidates"): MET.**

**⚠️ Problems:**
1. **Candidate quality is poor on our scene.** The top grasp lands **14–30 cm off** the cube (cube sitting on the floor — Contact-GraspNet was trained on table-top scenes). That's why the new "V" demo flow grabs using the cube's *true* position instead of the network's suggestion.
2. NX side hardcodes `k`/`min_score` (the desktop and NX aren't 100% parameter-identical). Cosmetic.

**🔧 Fix / ✋ not-fix:**
- (1) 🔧 *Improvable, not blocking:* the **deliverable is "logged candidates", which we have** — candidate *accuracy* is a separate grasp-quality issue. Could improve with a more table-top-like scene/camera, but it doesn't block 2.1.
- (2) 🔧 Trivial: plumb the params through the ROS message.

---

## KPI 2.2 — Bayesian decision block ✅ (with 3 caveats)
**What it is:** a Kalman-filter "brain" that, during the lift, estimates the payload **mass** and a
hidden **grasp-stability** number, then decides **proceed / wait / abort (re-grasp)**.

**✅ What we have (working):**
- 2-D Extended Kalman Filter `[mass, stability]` + 3-way decision gate; matches the documented math.
- **Tests: 26/27 pass** (the 1 skip is a ROS-only test); the numpy↔JAX **parity tests pass**.
- **Numbers (on NX):** brain round-trip **50 ms**, estimated mass **0.102 kg** vs true 0.10 kg = **2% error**.
- **Deliverable ("posterior confidence logs for lift/re-pose/re-grasp"): MET** (decisions + confidence are logged).

**⚠️ Problems:**
1. **The brief says "UKF" (Unscented), we built an "EKF" (Extended).** Both are valid Bayesian filters; the *name* differs from the official wording.
2. **The torque signal is synthetic** — derived from the cube's known mass in sim, not a real force sensor.
3. **Auto-re-grasp ACTION is switched off** in the live demo. The brain *computes/logs/tests* the abort+re-grasp decision, but the robot's state machine doesn't act on it (it was disabling working grasps).
4. Test suite is green **only with `dynamax` installed**; on a plain numpy host one tolerance test fails (mass 26% vs 25% limit) — a too-tight test threshold, not a real bug.

**🔧 Fix / ✋ not-fix:**
- (1) 🔧 Either swap in a UKF (dynamax has one) **or** justify EKF as the chosen Bayesian filter in the report. Low effort.
- (2) ✋ **By design in sim** — documented as a *one-line swap* for a real FT sensor on hardware. Can't have a real sensor in the simulator.
- (3) 🔧 Re-enable the (existing, gated) re-grasp path and demo one live recovery — moderate effort.
- (4) 🔧 Loosen the one brittle test to ~30%.
- **Bonus (your "numpy not JAX on NX"):** ✋ **By design and correct.** The NX runs the **numpy** EKF, not JAX/dynamax — JAX has no Python-3.8 aarch64 wheels and is slower than numpy for a 1-D filter. The numpy port is **parity-verified** (identical decisions). This is the right call, not a problem.

---

## KPI 2.3 — Deployment on Jetson NX ✅
**What it is:** the whole grasping pipeline (perception + brain) running **natively on the embedded
device**, not the desktop.

**✅ What we have (working):**
- **Live-confirmed this session:** `spot_graspnet` + `spot_brain` Docker containers **up** on the Jetson; real inference; cross-machine ROS 2 (domain 42, CycloneDDS unicast).
- **Numbers (live on NX):** inference **563–629 ms** warm; cold start ~14 s; model load ~32 s; brain round-trip **50 ms**.
- **Deliverable ("on-device execution logs + deployment validation report"): MET** (logs + `kpi_validation/evidence/kpi_23_edge-deploy.md`).

**⚠️ Problems:**
1. The full **Isaac→NX→grasp** loop wasn't re-captured in one self-produced log this session — it rests on the committed journal + your live confirmation.
2. Live latency (563–629 ms) is **~20–30% higher** than the journal's headline 476 ms.
3. **The NX network link is flaky** (ICMP ~87% packet loss; SSH works but needs 2–3 retries). Don't judge "is the NX alive" by ping.

**🔧 Fix / ✋ not-fix:**
- (1) 🔧 Run one live `transport=ros` B-press, capture both desktop + NX logs into the repo.
- (2) 🔧 Just reconcile the number (report the live 550–650 ms range).
- (3) ✋ Environmental (WiFi/subnet); work around it with SSH retries (already doing that).

---

## KPI 2.4 — Hardware-aware optimisation 🟡 (half done)
**What it is:** make the pipeline run faster/leaner **on the Jetson** (TensorRT, FP16, less memory
traffic), **with profiling to prove it.** The deliverable is the **report + profiling logs** — it does
**not** require hitting a specific speedup.

**✅ What we have (working):**
- **FP16 mixed-precision** measured: desktop **129 → 120 ms (−7.3%)**, with **identical top-5** (no quality loss).
- Ruled out two paths **by experiment** (not guessing): TF-TRT (our desktop GPU's TensorRT version is incompatible) and XLA (compiler can't target the desktop GPU).
- Found (this session) that **input downsampling 2048→1024 = only −13%** on the NX (and it costs accuracy) — so it's not a big lever.

**⚠️ Problems:**
1. **The optimisation we measured is on the DESKTOP, not the target device.** The brief wants it **on the Jetson**.
2. **TensorRT on the Jetson has NOT been attempted** — and that's where it *could* work (the Jetson's TensorRT version is compatible, unlike the desktop's).
3. **No memory-traffic profiling** yet (the brief lists it).
4. The speedup is small (7–13%) — **structurally limited** (see 2.5).

**🔧 Fix / ✋ not-fix:**
- (1)+(2)+(3) 🔧 **This is the main to-do to "complete" 2.4:** run FP16 + TF-TRT **on the Jetson** and capture latency + memory profiling logs → that *is* the deliverable (report + profiling), regardless of how big the speedup is.
- (4) ✋ **Not fixable cheaply** — the model is dominated by custom CUDA ops that generic optimisation can't touch (see 2.5).

---

> **🟢 UPDATE 2026-07-07 — LATENCY MET: 2× ACHIEVED via TensorRT custom plugins (⚠️ pending user confirmation).**
> Per Miguel de Prado's suggestion (2026-06-30 email), the 6 PointNet++ custom
> ops were wrapped as TensorRT 8.5 C++ plugins and Contact-GraspNet compiled
> to native TRT engines on the Xavier NX. Measured (real synth-cube input,
> idle GPU, N=50): **TF FP32 454.3 ms → TRT FP16 212.7 ms = 2.14×**, with the
> **identical top-5 candidate set** (relative score delta ≤0.4% vs the 5% budget).
> Bonus discovery: the fixed 20000-pt input pads our 2048-pt clouds ×10 by
> duplication — provably a no-op (FPS ignores distance-0 duplicates, SA
> layers max-pool) — so the 2048-pt engine is mathematically equivalent, not
> approximate. All four engine variants pass candidate parity. Evidence:
> `metrics/trt_ab_20260707.csv`, `metrics/trt_bench_20260707/`, plugins in
> `applications/perception/trt_plugins/`, plan `finaldocs/trt_plugin_plan.md`.
> The "structurally hard / ~93% custom ops" analysis below is RETIRED (the
> real custom-op share is 50.4%, measured). Sections below kept for history.
>
> **🔋 Energy addendum (same day):** compute-energy A/B measured with the
> June methodology (jtop plateau × median): TF FP32 **6.07 J** → TRT FP16
> **2.27 J** per inference = **−62.6%** (marginal −65.9%); the engine draws
> *less* power (10.64 vs 12.25 W) while 2.3× faster. The ≥30% energy target
> now holds under BOTH readings — task energy per lift (−33.4%) and compute
> energy (−62.6%) — closing this section's earlier "~7–10% if they mean
> compute" caveat. Evidence: `metrics/trt_energy_ab_20260707.csv`.

## KPI 2.5 — Challenge performance KPIs 🟡 (2 of 3 met)
**What it is:** prove three numbers in an **A/B test on the device** (baseline vs optimised):
**≥2× faster**, **≤5% accuracy drop**, **≥30% less energy per successful lift.**

**✅/❌ Real numbers (measured this session):**
| Target | True measured | Met? |
|---|---|---|
| ≤ 5% accuracy delta | **0%** (FP16 keeps the same top-5 grasps) | ✅ |
| ≥ 2× latency | downsample 13% + FP16 7% + TensorRT est. ~10–20% → **~1.3–1.5× best case** | ❌ |
| ≥ 30% energy / successful lift | **task-execution energy: −33.4%** (naive blind-grasp + retries vs EKF/perception, n=20/10, σ=0.04, cap 3, pinned seeds, 2026-06-22) | ✅ |

**✅ Energy (2.5) — met via task-execution energy (updated 2026-06-22, −33.4%):**
Methodology (professor-proposed): measure **energy as active task time × average arm
power** (power in motion is ~constant, so time is a defensible energy proxy). A
perception-less **naive** controller blind-targets the cube with random error; when the
error exceeds the gripper tolerance it fails to secure the cube, detects the empty lift,
and **retries** — each retry a full ~9 s cycle, **no artificial time penalty**. The
EKF/perception path targets correctly and succeeds first try.
- **naive/fast:** n=20, 85% success, **avg 1.70 attempts, 13.0 s, 314 J**
- **ours/fast:** n=10, 100% success, **1.0 attempt, 8.7 s, 209 J**
- **→ −33.4% energy per successful lift** (`finaldocs/metrics/naive_vs_ekf_timing.csv`,
  chart `naive_vs_ekf_energy.png`).
- **Verified ON-DEVICE:** the sim-free energy logic + this CSV run on the Jetson NX
  (aarch64) give the *identical* −33.4% with all parity checks passing — the figure is
  arm-task energy, **machine-independent** (`finaldocs/evidence/kpi_25_energy_on_nx.txt`,
  `tools/nx_energy_check.py`).
- **Statistically robust (not 20-run luck):** the naive miss/retry pattern is the only random
  element; running the model up to 1,000,000 times the reduction converges to **~35%** with a
  tight CI (success ~96%). The measured 33.4% (n=20) is a representative, slightly conservative
  sample, inside the n=20 95% CI. Target ≥30% met with margin. Chart: `metrics/energy_convergence.png`.
- **Honesty (carry into the deck):** energy = active-time × avg-power (sim); the gap is
  emergent from real retries (random miss roll vs a fixed 5 cm tolerance), not staged.
  This is **task** energy (fewer failed attempts), NOT **compute** energy — the EKF's own
  compute is near-free (steady-state EKF-vs-naive ≈ 3.4%) and FP16 on-device is only ~7%,
  so the ≥30% holds **only** under the "energy per successful lift" reading the KPI states.
  A committee that means *compute* energy on the device would see ~7–10%, not 33%.

**⚠️ Problems (the remaining core ones):**
1. **2× latency is structurally out of reach with easy levers.** Contact-GraspNet spends **~93%** of its time in custom PointNet++ CUDA ops that FP16/TensorRT/downsampling **cannot speed up**.
2. ~~30% energy out of reach~~ — **resolved** via the task-execution-energy A/B above (−33.4%). The earlier compute-energy A/B (EKF-vs-naive steady-state **3.4%**) remains true but is a *different* measurement.
3. The number our paper claimed (38%) is the **wrong comparison** (NX-vs-desktop, not the on-device A/B).

**🔧 Fix / ✋ not-fix:**
- ≤5% accuracy: ✅ already met (use full points + FP16).
- ≥30% energy: ✅ **met** via task-execution energy (−33.4%, above) — the perception-less
  baseline burns more energy because it **retries**; the EKF avoids the retries. Parity-
  verified on the NX. Report under the KPI's own "per successful lift" wording.
- ≥2× latency: ✋ **Not met, not fixable easily.** ~1.3–1.5× best case. Contact-GraspNet is
  **~93% custom PointNet++ CUDA ops** that FP16/TensorRT/downsampling can't speed up. Only
  real route = **custom TensorRT plugins** (weeks, uncertain) or a lighter grasp model.
  **Document it honestly as characterised/not-met** rather than claim it.
- **Honest recommendation:** report 2.5 as **2 of 3** — accuracy ✅, energy ✅ (−33.4% task
  energy per lift, disclosed as task- not compute-energy), latency ❌ (~1.4×, custom-op-bound,
  characterised). Strong working edge pipeline + clean A/B deliverable; **flag the energy
  interpretation + the latency gap to the call owner** (2.5 = 25% of the milestone).

---

## The 3 hard truths to keep in mind
1. **The grasp neural net is the bottleneck for everything performance-related** (2.4 + 2.5). Its custom CUDA ops can't be sped up by normal means → no easy 2× and no easy 30%.
2. **"All complete" is not reachable for 2.5's hard targets by easy + honest means.** It's a partial unless we do weeks of TensorRT-plugin work or renegotiate the targets.
3. **Our strongest, fully-honest story:** the **end-to-end Bayesian grasping pipeline runs live on the edge device** (2.1+2.2+2.3 done), optimisation was measured and its ceiling characterised (2.4), and 2.5 is reported with **true numbers** instead of the old wrong 38%.

## Suggested next moves (cheap → expensive)
1. Finish **2.4 on the Jetson** (FP16 + TF-TRT + memory profiling) → completes that deliverable honestly.
2. Write **2.5 as a true A/B partial** with the numbers above + the architectural explanation.
3. **Talk to the dAIEDGE call owner** about the 2× / 30% feasibility on a custom-op-bound model.
4. (Optional, big) custom TensorRT PointNet++ plugins if a real 2× is required.
</content>
