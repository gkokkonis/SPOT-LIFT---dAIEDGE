# KPI 2.2 — Bayesian Decision Block (EKF mass+stability, 3-way gate, re-grasp)

Reviewer: automated KPI validation pass (2026-06-02). Repo:
`/home/spot/Desktop/SPOT-ARM-REPOSITORY`.

**Verdict: COMPLETE (algorithm + tests + live), with caveats.** The
suite is green (26/27, 1 skip) ONLY when `dynamax` is installed; one
test fails on the numpy-only fallback backend. Torque observation is
synthetic. Auto-re-grasp ACTION is currently disabled in the live
B-demo (decision logic still runs + is tested).

---

## Claim (from docs/kpi_math_summary.md:48-86)

A Dynamax-backed Extended Kalman Filter jointly estimates payload mass
and a hidden grasp-stability state `x = [mass, stability]ᵀ`. A 3-way
decision gate (`PROCEED` / `WAIT` / `ABORT`) on the posterior triggers
automatic re-grasp when stability collapses. Closed loop, not a scripted
demo. Numpy port mirrors it for the Jetson NX (no JAX wheel for aarch64
+ Py3.8). NX brain round-trip documented at 50 ms / 2 % mass error.

---

## What I verified (just now, this session)

### 1. The algorithm exists and matches the documented math — VERIFIED
- 2-D EKF: `applications/estimation/ekf_mass_stability.py`
  (`MassStabilityEKFEstimator`, Dynamax + JAX, lines 34-149).
  - Dynamics `f(x) = [m, α·s]`, α=0.98 (line 60, 83).
  - Emission `h(x) = [m·g·L·s, (1-s)·tilt_max]`, tilt_max=0.5 rad
    (lines 86-95). g=9.81, L=0.5 default.
  - x₀=[1.0,1.0], P₀=diag(2.0,0.5), Q=diag(1e-3,1e-2), R=diag(0.1,0.05)
    (lines 46-80). Matches kpi_math_summary.md:56-76 exactly.
- 1-D mass EKF: `applications/estimation/ekf_mass.py` (`MassEKFEstimator`).
- 3-way gate: `applications/estimation/decision_logic_2d.py:make_decision_2d`
  (lines 22-59). Thresholds: mass_limit 6.0, stability_min 0.3,
  stability_proceed 0.6, σ²_m 0.5, σ²_s 0.3, ds/dt -0.05. ABORT
  pre-empts WAIT (order of branches, lines 41-54). Matches doc:78-86.
- Numpy ports: `ekf_mass_numpy.py` (linear KF, exact for 1-D) and
  `ekf_mass_stability_numpy.py` (hand-derived analytic Jacobians, lines
  75-110). Backend auto-select in `__init__.py:44-53`
  (`ESTIMATOR_BACKEND=numpy` override at line 23).

### 2. The test suite — RAN IT, REAL RESULTS

I installed `pytest 9.0.3` into `.cgn_venv` (per task instructions; no
interpreter on this box had pytest). I then ran the suite TWICE because
the result depends on whether `dynamax` is importable — and `dynamax`
was NOT installed anywhere on this machine at the start
(`find / -name dynamax` → nothing).

**RUN A — dynamax ABSENT (initial machine state)**
`.cgn_venv/bin/python -m pytest tests/ -v` →
**1 failed, 20 passed, 2 skipped** (0.34 s).
Full log: `/home/spot/Desktop/SPOT-ARM-REPOSITORY/kpi_validation/metrics/pytest_results.txt`
- With dynamax absent, `applications.estimation` falls back to the
  NUMPY backend (verified: `BACKEND="numpy (dynamax unavailable)"`,
  `MassStabilityEKFEstimator → MassStabilityEKFEstimatorNumpy`).
- `tests/test_ekf_mass_stability.py` imports the estimator FROM
  `applications.estimation`, so on this box it silently tested the
  numpy port — and **one assertion failed**:
  - `test_mass_estimate_independent_of_tilt_noise`
    (`tests/test_ekf_mass_stability.py:160-177`):
    numpy `mass_est = 0.1263 kg` → 26.3 % off true 0.10 kg, just over
    the hard-coded 25 % tolerance. FAIL.
- `tests/test_ekf_numpy_parity.py` — all 5 SKIPPED
  (`pytest.importorskip("dynamax")`, line 29).
- `tests/test_brain_ros_loopback.py` — SKIPPED (rclpy not importable).

**RUN B — after `pip install dynamax==1.0.1` (+chex), numpy pinned back to 1.23.5**
`.cgn_venv/bin/python -m pytest tests/ -v` →
**26 passed, 1 skipped, 0 failed** (81 s).
Full log: `/home/spot/Desktop/SPOT-ARM-REPOSITORY/kpi_validation/metrics/pytest_results_with_dynamax.txt`
- `BACKEND="dynamax"`; EKF tests now run against the JAX filter.
- `test_mass_estimate_independent_of_tilt_noise` PASSES on JAX
  (mass_est = 0.1223 kg, 22.3 % off → under 25 %).
- **All 5 numpy↔JAX parity tests PASS** — this is the key verification:
  - `test_1d_numpy_converges_near_true_mass` PASS
  - `test_1d_decision_labels_match_after_warmup` PASS (labels identical
    after 30-step warmup)
  - `test_2d_numpy_converges_near_true_mass_stable_grasp` PASS
  - `test_2d_aborts_on_aggressive_slip` PASS (BOTH backends fire ABORT
    under slip)
  - `test_backend_selection_via_env` PASS (`ESTIMATOR_BACKEND=numpy`
    override works)
- Only skip: `test_brain_ros_loopback.py` (needs Isaac-vendored rclpy +
  env vars; documented skip).

This matches `docs/journal.md:415` verbatim: "26/27 pytest pass (1
skipped — ROS loopback gated on env vars)." The journal is ACCURATE.

### 3. The numpy↔JAX divergence — QUANTIFIED (direct A/B)
Same RNG streams, both backends:
- tilt-noise test (seed 123): JAX 0.1223 (22.3 %) vs numpy 0.1263 (26.3 %).
- convergence test (seed 42): JAX 0.1091 (9.1 %), stab 1.005 vs
  numpy 0.1219 (21.9 %), stab 0.894.
The two implementations diverge ~3-12 % on the mass estimate — they
are **decision-equivalent**, NOT numerically tight. The docstring claim
in `applications/estimation/__init__.py:8` ("bit-equivalent to within
~1e-4") and `ekf_mass_stability_numpy.py:17` ("match … to within ~1e-4
across a 200-step trajectory") is **OVERSTATED** — the parity tests
themselves wisely assert decision-equivalence + loose (30 %) bounds,
which is why they pass.

### 4. 3-way gate every branch — VERIFIED
`tests/test_decision_logic_2d.py` (8 tests, all PASS in both runs)
exercises PROCEED, ABORT(mass), ABORT(stability<0.3), ABORT(ds/dt),
WAIT(σ²_m), WAIT(σ²_s), WAIT(stability∈[0.3,0.6]), and ABORT-pre-empts-
WAIT priority.

### 5. Slip → ABORT → re-grasp DECISION — VERIFIED (logic), DISABLED (action)
- `test_stability_collapse_on_slip` (`test_ekf_mass_stability.py:75-122`)
  PASS: 50 nominal + 80 slip obs → stability collapses < 0.5 AND the
  gate fires ABORT at least once.
- Brain wiring: `applications/brain/brain.py:90-99` raises `regrasp`
  on a 2-D stability collapse (LIFT only, step ≥ 50 grace, mass-reason
  excluded). `tests/test_brain.py` (8 tests, all PASS) covers the
  schedule gating, abort latching, reset clearing, regrasp grace period.
- **CAVEAT (live action disabled):** in the live B-demo, the actual
  re-grasp ACTION is gated off — `applications/spot_setup.py:1379-1383`
  (`_try_regrasp` early-returns: "[REGRASP] disabled — first-attempt
  failure"). the project notes confirms: "auto-regrasp all DISABLED (early
  aborts destroyed working grasps)." So the gate computes ABORT/regrasp
  and logs it, but the FSM no longer acts on it during B. The 1-D mass
  ABORT path (drop + DROP-phase jump) IS still live
  (`io_local.py:87-95`).

### 6. Live runtime wiring — VERIFIED present
- `_step_ekf` (`spot_setup.py:2576-2612`) is now a thin bridge that
  delegates ALL filter math + decisions to `applications.brain.Brain`
  via `LocalBrainIO` (or `RosBrainIO` when `SPOT_BRAIN_TRANSPORT=ros`).
  Ticks only during LIFT/MOVE_OVER_BUCKET; same `Brain` runs on the NX.
- Brain throttle/gates: `brain.py:42-101` (LIFT/MOVE only, every 10th
  step ≈ 6 Hz, abort-latched).

### 7. Synthetic-torque caveat — VERIFIED, exactly as documented
- `applications/brain/io_local.py:32-38`:
  `tau_obs = abs(effective_mass · g · L + N(0, 0.3))`, where
  `effective_mass` is the cube's ground-truth USD mass (read via
  `UsdPhysics.MassAPI`, lines 107-119), zeroed when `_force_slip_active`.
- `io.py:28` documents the field as "synthetic today, FT sensor in
  prod." This is a genuine one-line swap (replace the `tau_obs`
  computation with an FT-sensor read); the EKF/gate/FSM are unchanged.
  The CLAIM that it is "synthetic" is HONEST and explicit. Tilt, by
  contrast, IS read from the real gripper transform
  (`_get_tilt`/`_get_tilt_raw`, spot_setup.py:1319-1351).

### 8. NX brain round-trip 50 ms / 2 % — DOCUMENTED, not re-run by me
- `docs/journal.md:168-169`: standalone smoke (`scripts/smoke_nx_ros.sh`)
  → brain round-trip 50 ms, mass 0.102 kg vs 0.10 truth (2 % error).
- `docs/journal.md:421-426` (Phase 3): cross-machine loopback — desktop
  → Jetson over CycloneDDS unicast, 167 populated decisions, final mass
  0.10 kg, no drift, label "PROCEED … safe to lift".
- I did NOT have a Jetson on the desktop to re-run this; it is a
  documented (not independently re-verified) result. Journal Phase 3
  status is ⚠️ Pending user confirmation (line 429), BUT a later
  same-session entry (line 200-201) has explicit user confirmation that
  the ROS pipeline runs on the NX ("ναι τρέχει μέσα από nx").

---

## Evidence with numbers (summary)

| Item | Source | Result |
|---|---|---|
| Suite, dynamax ABSENT | RUN A, metrics/pytest_results.txt | 1 fail / 20 pass / 2 skip |
| Suite, dynamax PRESENT | RUN B, metrics/pytest_results_with_dynamax.txt | 26 pass / 1 skip / 0 fail |
| Parity tests (5) | RUN B | ALL PASS |
| Failing test (numpy) | test_ekf_mass_stability.py:174 | mass 0.1263 = 26.3% > 25% tol |
| Same test (JAX) | direct A/B | mass 0.1223 = 22.3% < 25% → PASS |
| numpy↔JAX mass divergence | direct A/B (seed 42) | 0.1219 vs 0.1091 (~12%) |
| Decision-gate branch coverage | test_decision_logic_2d.py | 8/8 PASS both runs |
| Brain schedule/latch/grace | test_brain.py | 8/8 PASS both runs |
| Synthetic torque | io_local.py:32-38 | τ=abs(m_true·g·L+N(0,.3)) |
| Re-grasp action | spot_setup.py:1379-1383 | DISABLED in live B-demo |
| NX round-trip | journal.md:168-169 (doc only) | 50 ms / 2% mass err |

---

## Gaps

1. **Suite is green only with dynamax installed.** On a clean box
   (dynamax absent, the documented Jetson/CI condition), the numpy
   fallback fails `test_mass_estimate_independent_of_tilt_noise`
   (26.3 % > 25 %). The test imports the estimator via
   `applications.estimation`, so it tests whichever backend happens to
   be active — it was written/tuned against the JAX backend's
   convergence and the numpy port lands just over the tolerance. This
   failure is UNDOCUMENTED (all docs show this test PASSING). It is a
   brittle-threshold issue, not a math error, but it means "pytest tests/
   -q" is NOT green on a numpy-only host.
2. **Torque observation is synthetic** (`io_local.py:32-38`). Honestly
   disclosed, but no real force-torque sensor is in the loop; the
   mass-estimation accuracy story rests on `τ = m_true·g·L + noise`,
   i.e. the EKF is partly fed its own answer plus Gaussian noise. The
   `abs()` rectifier biases the posterior ~10-25 % high (the tests
   bake this in as a 25 % tolerance).
3. **Auto-re-grasp ACTION is disabled in the live demo**
   (`spot_setup.py:1379-1383`). The 3-way gate + regrasp DECISION is
   computed, logged, and unit-tested, but the FSM does not act on a
   stability-collapse regrasp during B (per the project notes, it destroyed
   working grasps). So the "closed loop … more than a scripted demo"
   claim holds for the 1-D mass ABORT (drop) path but the
   stability-driven re-grasp is currently open-loop-with-logging.
4. **`docs/kpi_math_summary.md:105` is STALE** — says "13 tests, all
   passing"; the suite is now 27 collected. Expected (task said this
   doc is partly stale).
5. **NX 50 ms / 2 % figure not independently re-verified** here (no
   Jetson attached); relied on journal documentation.
6. **Overstated docstring**: `__init__.py:8` and
   `ekf_mass_stability_numpy.py:17` claim ~1e-4 numpy↔JAX equivalence;
   measured divergence is ~3-12 % (decision-equivalent only).

---

## What closes it to 100 %

1. Make the suite green on a numpy-only host: either loosen
   `test_mass_estimate_independent_of_tilt_noise` to ~30 % (consistent
   with the parity tests' own tolerance) or parametrize it across both
   backends so the numpy result is asserted against numpy-appropriate
   bounds. Then `pytest tests/ -q` passes with dynamax absent.
2. Wire a real force-torque observation (the documented one-line swap
   in `io_local.py`) OR explicitly scope the KPI as "FT-sensor-ready,
   FT input synthetic in sim" in the headline claim.
3. If the stability-driven re-grasp is part of the KPI claim, re-enable
   a guarded `_try_regrasp` (it is disabled at spot_setup.py:1379) and
   show one live re-grasp on a forced slip; otherwise reword the claim
   to "abort/drop on mass-limit; stability re-grasp logged but gated."
4. Refresh `docs/kpi_math_summary.md:105` test count (13 → 27) and fix
   the "~1e-4 equivalence" docstrings to "decision-equivalent (~10 %
   numerical drift)".
5. Re-run `scripts/smoke_nx_ros.sh` on the Jetson to re-confirm the
   50 ms / 2 % figure under current code.

---

## Files referenced
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/applications/estimation/ekf_mass_stability.py`
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/applications/estimation/ekf_mass_stability_numpy.py`
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/applications/estimation/ekf_mass.py`
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/applications/estimation/ekf_mass_numpy.py`
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/applications/estimation/decision_logic_2d.py`
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/applications/estimation/__init__.py`
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/applications/brain/brain.py`
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/applications/brain/io_local.py`
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/applications/brain/io.py`
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/applications/spot_setup.py` (_step_ekf 2576, _try_regrasp 1371-1383)
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/tests/test_ekf_mass_stability.py`
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/tests/test_ekf_numpy_parity.py`
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/tests/test_decision_logic_2d.py`
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/tests/test_brain.py`
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/tests/test_brain_ros_loopback.py`
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/docs/kpi_math_summary.md` (KPI 2.2, lines 48-122)
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/docs/journal.md` (lines 168-171, 379-430)
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/kpi_validation/metrics/pytest_results.txt` (RUN A)
- `/home/spot/Desktop/SPOT-ARM-REPOSITORY/kpi_validation/metrics/pytest_results_with_dynamax.txt` (RUN B)
