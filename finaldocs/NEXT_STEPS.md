# SPOT-LIFT — Next Steps (prioritised roadmap)

**Date:** 2026-06-03 · **Deadlines:** KPI 2.4 → 6/15 · KPI 2.5 → 7/15
**Where we are (1 line):** 2.1 / 2.2 / 2.3 done ✅ · 2.4 partial 🟡 · 2.5 = 2 of 3 sub-criteria met 🟡 (accuracy ✅ + energy ✅ −33.4%; latency ❌).
Full detail in [`STATUS.md`](STATUS.md).

**Legend:** 👤 = your action · 🤖 = I can do it · effort = rough size.

---

## 1. NOW — lock in what already works (cheap, zero risk) 🤖 · *minutes*
- [ ] **Commit** the V-flow + the `/grasp-run` skill + the `kpi_validation/` folder. They work and are **currently uncommitted** on branch `demo`. Flip the related journal entries from "Pending".
- [ ] **Fix the stale docs.** `docs/kpi_math_summary.md` still says *"Jetson in flight"* (now false), and the IEEE paper claims the **wrong 38% (NX-vs-desktop)** energy number. These must be corrected **before** anything reaches the funder / committee. `STATUS.md` is the clean source of truth now.

> ⭐ **Recommended starting point.** Locks in the real progress and stops the wrong numbers from circulating.

---

## 2. THIS WEEK — finish KPI 2.4 (the clean "complete a KPI" win) 🤖 · *hours*
- [ ] Run **FP16 + TF-TRT on the Jetson** and capture **memory + latency profiling logs**.
- Why it works: the 2.4 deliverable is *"profiling logs + optimisation report"* — it does **NOT** require a specific speedup number. So we can complete it honestly even if the speedup stays small.
- Note: **TF-TRT is version-compatible on the Jetson** (TRT 8.x), unlike our desktop (TRT 10) — so it's worth actually trying on-device.
- Result: turns 2.4 from 🟡 → **defensible ✅**. (The TensorRT engine build is the uncertain part time-wise.)

---

## 3. NEXT — get the true numbers for the 2.5 decision 🤖 · *30–60 min*
- [ ] **Measure the grasp-cycle breakdown, per phase** — where the time/energy actually goes: GraspNet inference vs arm-motion routine vs runtime overhead. This reveals whether *any* path to 2× / 30% exists (e.g. **shortening the motion routine**, which is a bigger lever than GraspNet).
- [ ] **Write KPI 2.5 as an honest A/B partial** in `kpi_validation/`: accuracy ✅ 0%, latency ~1.4×, energy ~3–13%, plus the architectural explanation of why the other two are bounded. Replaces the wrong 38%.

---

## 4. THE DECISION — yours / your PI's (cannot be coded) 👤 · *a conversation*
- [ ] **Talk to the dAIEDGE call owner about KPI 2.5.** Is **≥2× latency / ≥30% energy** hard-required on a custom-op-bound model, or is a **characterised partial + working edge pipeline** acceptable? Clarify what *"end-to-end grasp cycle"* and *"optimisation"* mean.
- **This is the highest-leverage step:** it decides whether we need weeks of hard work (step 5) or not. Do it **in parallel** with steps 1–3.

---

## 5. ONLY IF a real 2× is hard-required (expensive, last resort) 🤖👤 · *weeks*
- [ ] Custom **TensorRT PointNet++ plugins** (rewrite the FPS / grouping / interpolation ops as optimised TRT kernels — high effort, uncertain payoff), **or** a lighter grasp model, **or** shorten the motion routine (if the cycle definition allows it).

---

## Bonus — make KPI 2.2 airtight (low cost) 🤖
- [ ] Fix the **UKF-vs-EKF** wording (the brief says UKF, we built EKF).
- [ ] Re-enable the gated **re-grasp action** and demo one live recovery.
- [ ] Loosen the one brittle numpy-only test (mass tolerance 25% → ~30%).

---

### Recommended order
**1 → 2 → 3**, with **4 (the call-owner conversation) running in parallel** because it gates everything about 2.5.
The honest end state: a working Bayesian grasping pipeline live on the edge (2.1+2.2+2.3 ✅), optimisation done + its ceiling characterised (2.4 ✅), and 2.5 reported with **true numbers** instead of the old wrong 38%.
