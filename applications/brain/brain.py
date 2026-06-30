"""Brain — pure decision logic, no Isaac imports.

Wraps `MassEKFEstimator` (1-D) and `MassStabilityEKFEstimator` (2-D)
from `applications.estimation` plus the matching decision gates. The
only state the brain holds is the two filters and a slip-latched
abort flag. Everything else (phase transitions, joint writes, magnet
mechanics) stays in the bridge.

Decision schedule mirrors the legacy `_step_ekf`:
  * only ticks during LIFT and MOVE_OVER_BUCKET
  * throttled to one update per 10 physics steps (~6 Hz)
  * 1-D filter drives the mass-limit abort
  * 2-D filter drives the stability-collapse regrasp gate (LIFT only,
    grace period of 50 steps so the warmup transient doesn't fire)
"""

from __future__ import annotations

from typing import Optional

from applications.brain.io import BrainDecision, BrainObservation


class Brain:
    def __init__(self, *, lever_arm: float = 0.55, mass_limit: float = 100.0) -> None:
        self._lever_arm = lever_arm
        self._mass_limit = mass_limit
        self._ekf = None       # MassEKFEstimator (lazy — instantiated on first GRASP)
        self._ekf2d = None     # MassStabilityEKFEstimator
        self._aborted = False  # latched True after the first ABORT this grasp
        self._prev_stability: Optional[float] = None

        # --- live-tunable decision gates ------------------------------------
        # These were hard-coded constants; promoted to attributes so the
        # grasp→re-grasp loop can be retuned on a RUNNING sim with no relaunch
        # (poke them on `RUNNER._brain`, or via `RUNNER._loop_tune(...)`).
        # Defaults reproduce the legacy behaviour exactly, so the B flow and
        # tests/test_brain.py are unchanged.
        #
        # Phases the filters update on. V_LIFT / V_HOLD are added so the V-key
        # grasp→EKF→re-grasp loop ticks the same brain the B flow uses.
        self.active_phases = {"LIFT", "MOVE_OVER_BUCKET", "V_LIFT", "V_HOLD"}
        # Phases where a stability collapse may trigger a re-grasp. NOT
        # MOVE_OVER_BUCKET — a slip while carrying to the bucket just drops the
        # cube into it (this keeps test_regrasp_requires_lift_phase green).
        self.regrasp_phases = {"LIFT", "V_LIFT", "V_HOLD"}
        self.regrasp_grace_steps = 50    # let the filter converge before re-grasp
        self.stability_min = 0.30        # 2-D ABORT below this stability
        # 2-D ABORT on a fast stability collapse. -0.12 (not -0.05): a HELD cube
        # jitters to ds/dt ≈ -0.05 from measurement noise, which false-aborted a
        # good grasp and threw it away (the "early aborts destroyed working
        # grasps" failure mode). Real slips collapse to ds/dt ≤ -0.08 AND cross
        # stability_min, so they're still caught. (journal 2026-06-03 — false
        # re-grasp from ds/dt noise, found via the paired frame+log evidence.)
        self.dsdt_abort = -0.12
        self.throttle = 10               # one filter update per N physics steps

    def reset(self) -> None:
        """Start a fresh grasp. Called at GRASP end (bridge signals via apply path)."""
        from applications.estimation import MassEKFEstimator, MassStabilityEKFEstimator

        self._ekf = MassEKFEstimator(lever_arm=self._lever_arm)
        self._ekf2d = MassStabilityEKFEstimator()
        self._aborted = False
        self._prev_stability = None

    def tick(self, obs: BrainObservation) -> BrainDecision:
        # Gate 1: only run during the active manipulation phases.
        if obs.phase not in self.active_phases:
            return BrainDecision()
        # Gate 2: throttle to ~6 Hz at 60 Hz physics.
        if self.throttle <= 0 or obs.step % self.throttle != 0:
            return BrainDecision()
        # Gate 3: must have run reset() at GRASP end.
        if self._ekf is None or self._ekf2d is None:
            return BrainDecision()
        # Gate 4: once aborted, stay aborted until reset() is called again.
        if self._aborted:
            return BrainDecision()

        from applications.estimation import make_decision, make_decision_2d

        # 1-D update — mass-only filter.
        self._ekf.update(obs.tau_obs)
        state1d, reason1d = make_decision(
            self._ekf.mu, self._ekf.Sigma, mass_limit=self._mass_limit
        )

        # 2-D update — joint mass+stability filter for the regrasp gate.
        try:
            mass2d, stab2d = self._ekf2d.update(obs.tau_obs, obs.tilt_obs)
        except Exception:
            mass2d, stab2d = 0.0, 1.0

        ds_dt = (
            (stab2d - self._prev_stability)
            if self._prev_stability is not None
            else 0.0
        )
        self._prev_stability = stab2d
        state2d, reason2d = make_decision_2d(
            self._ekf2d.mu, self._ekf2d.Sigma, d_s_dt=ds_dt,
            mass_limit=self._mass_limit,
            stability_min=self.stability_min,
            dsdt_abort=self.dsdt_abort,
        )

        decision = BrainDecision(
            ekf_state=(
                state1d, reason1d,
                float(self._ekf.get_state()), float(self._ekf.get_uncertainty()),
                float(mass2d), float(stab2d), float(ds_dt),
                state2d, reason2d,
                float(obs.tau_obs),
            )
        )

        if state1d == "ABORT":
            self._aborted = True
            decision.abort = f"1D EKF: {reason1d}"
        elif (
            state2d == "ABORT"
            and obs.phase in self.regrasp_phases
            and obs.step >= self.regrasp_grace_steps
            and "Mass" not in reason2d
        ):
            decision.regrasp = f"EKF2D stability collapse: {reason2d}"

        return decision
