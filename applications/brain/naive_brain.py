"""Naive non-Bayesian brain — reference baseline for the EKF ablation.

Same `tick(obs) -> decision` API as `Brain`, but uses **raw single-tick
observations + hard thresholds** instead of a Kalman filter. Provides:

  * Point mass estimate     : `m_est = tau / (g * L)`  (no smoothing)
  * Slip detection          : `K` consecutive ticks with `tau < threshold`
  * Mass-overload abort     : `m_est > mass_limit`

Decisions are intentionally simpler — no covariance tracking, no
stability state, no ds/dt gate — so we can quantify what the
Bayesian decision block (KPI 2.2) actually buys us.

Use with `BRAIN_VARIANT=naive` env var in `brain_node.py`.
"""

from __future__ import annotations

from applications.brain.io import BrainDecision, BrainObservation


_GRAVITY = 9.81
_DEFAULT_LEVER_ARM = 0.55


class NaiveBrain:
    """Threshold-based decision layer with no filtering."""

    def __init__(
        self,
        *,
        lever_arm: float = _DEFAULT_LEVER_ARM,
        mass_limit: float = 100.0,
        slip_torque_threshold: float = 0.10,
        slip_consecutive_ticks: int = 3,
    ) -> None:
        self._L = lever_arm
        self._mass_limit = mass_limit
        self._slip_threshold = slip_torque_threshold
        self._slip_window = slip_consecutive_ticks
        self._low_torque_streak = 0
        self._aborted = False

    def reset(self) -> None:
        self._low_torque_streak = 0
        self._aborted = False

    def tick(self, obs: BrainObservation) -> BrainDecision:
        # Match the EKF brain's schedule exactly so comparisons are fair:
        # only act during LIFT/MOVE_OVER_BUCKET, every 10th physics step.
        if obs.phase not in ("LIFT", "MOVE_OVER_BUCKET"):
            return BrainDecision()
        if obs.step % 10 != 0:
            return BrainDecision()
        if self._aborted:
            return BrainDecision()

        mass_est = obs.tau_obs / (_GRAVITY * self._L)

        # Slip detection — count consecutive low-torque ticks.
        if obs.tau_obs < self._slip_threshold:
            self._low_torque_streak += 1
        else:
            self._low_torque_streak = 0

        # Mass overload — direct threshold on the point estimate.
        if mass_est > self._mass_limit:
            self._aborted = True
            reason = f"Naive mass {mass_est:.2f}kg exceeds limit {self._mass_limit:.1f}kg"
            return BrainDecision(
                abort=reason,
                ekf_state=(
                    "ABORT", reason,
                    float(mass_est), 0.0,
                    float(mass_est), 1.0, 0.0,
                    "ABORT", reason, float(obs.tau_obs),
                ),
            )

        # Slip detection — K consecutive low-torque observations.
        if self._low_torque_streak >= self._slip_window:
            self._aborted = True
            reason = (
                f"Naive slip: {self._slip_window} consecutive ticks below "
                f"{self._slip_threshold} Nm"
            )
            return BrainDecision(
                regrasp=reason,
                ekf_state=(
                    "PROCEED", "naive_proceed_pre_slip",
                    float(mass_est), 0.0,
                    float(mass_est), 0.0, 0.0,
                    "ABORT", reason, float(obs.tau_obs),
                ),
            )

        return BrainDecision(
            ekf_state=(
                "PROCEED", "naive_proceed",
                float(mass_est), 0.0,
                float(mass_est), 1.0, 0.0,
                "PROCEED", "naive_proceed", float(obs.tau_obs),
            ),
        )
