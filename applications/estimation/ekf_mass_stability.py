"""Joint mass + grasp-stability estimation via 2D Extended Kalman Filter.

State:    x = [mass, stability]              mass in kg, stability in [0, 1]
Dynamics: f(x) = [mass, alpha * stability]   mass constant; stability decays
                                             toward 0 if grasp is slipping
Emission: h(x) = [mass * g * L * stability,  effective payload torque
                  tilt_radians]              gripper-z vs world-down angle

A slipping grasp reduces the effective load on the wrist (torque drops) AND
tilts the gripper as the cube shifts off-center, so the two observations
become correlated with stability decay. The filter resolves which.

Mirrors `ekf_mass.py` API — fresh instance per grasp, Dynamax + JAX, no
manual Jacobians.
"""

import os

os.environ.setdefault("TF_FORCE_GPU_ALLOW_GROWTH", "true")
os.environ.setdefault("XLA_PYTHON_CLIENT_PREALLOCATE", "false")

import jax.numpy as jnp
from dynamax.nonlinear_gaussian_ssm import (
    ParamsNLGSSM,
    extended_kalman_filter,
)


GRAVITY = 9.81
DEFAULT_LEVER_ARM = 0.5
DEFAULT_STABILITY_DECAY = 0.98


class MassStabilityEKFEstimator:
    """2D EKF that jointly estimates payload mass and grasp stability.

    `stability` is a hidden state in [0, 1]: 1.0 = perfect grip, 0.0 =
    fully slipping. It enters the emission as a multiplicative factor on
    the torque channel and is observed indirectly through gripper tilt.

    Use one fresh instance per grasp attempt; reset on re-grasp.
    """

    def __init__(
        self,
        initial_mass: float = 1.0,
        initial_stability: float = 1.0,
        initial_mass_variance: float = 2.0,
        initial_stability_variance: float = 0.5,
        process_noise_mass: float = 1e-3,
        process_noise_stability: float = 1e-2,
        measurement_noise_torque: float = 1e-1,
        measurement_noise_tilt: float = 5e-2,
        lever_arm: float = DEFAULT_LEVER_ARM,
        gravity: float = GRAVITY,
        stability_decay: float = DEFAULT_STABILITY_DECAY,
    ):
        self._g = gravity
        self._L = lever_arm
        self._alpha = stability_decay

        self.mu = jnp.array(
            [initial_mass, initial_stability], dtype=jnp.float32
        )
        self.Sigma = jnp.array(
            [[initial_mass_variance, 0.0],
             [0.0, initial_stability_variance]],
            dtype=jnp.float32,
        )

        self._Q = jnp.array(
            [[process_noise_mass, 0.0],
             [0.0, process_noise_stability]],
            dtype=jnp.float32,
        )
        self._R = jnp.array(
            [[measurement_noise_torque, 0.0],
             [0.0, measurement_noise_tilt]],
            dtype=jnp.float32,
        )

    def _dynamics(self, x):
        return jnp.array([x[0], self._alpha * x[1]])

    def _emission(self, x):
        torque = x[0] * self._g * self._L * x[1]
        tilt = jnp.array(0.0)  # placeholder; replaced by measurement at update
        # NOTE: Tilt is observed directly, so its prediction is just the
        # state-conditioned mean. We model "perfectly stable grasps tilt
        # toward 0" — slip drives both stability ↓ and tilt ↑. Predict
        # tilt as (1 - stability) * tilt_at_full_slip; pick the asymptote
        # at the joint limit, ~0.5 rad ≈ 28°.
        tilt_at_full_slip = jnp.array(0.5, dtype=jnp.float32)
        tilt = (1.0 - x[1]) * tilt_at_full_slip
        return jnp.array([torque, tilt])

    def predict(self):
        return None

    def update(self, measured_torque: float, measured_tilt: float) -> tuple:
        """Run one EKF update step.

        Args:
            measured_torque : effective wrist torque in Nm (synthesised or
                              measured). Channel 0 of the observation.
            measured_tilt   : angle between gripper +z and world -z in
                              radians; 0 = perfectly vertical. Channel 1.

        Returns:
            (mass_estimate, stability_estimate) — posterior means after
            this update, as plain Python floats.
        """
        y = jnp.array(
            [[float(measured_torque), float(measured_tilt)]],
            dtype=jnp.float32,
        )

        params = ParamsNLGSSM(
            initial_mean=self.mu,
            initial_covariance=self.Sigma,
            dynamics_function=self._dynamics,
            dynamics_covariance=self._Q,
            emission_function=self._emission,
            emission_covariance=self._R,
        )

        posterior = extended_kalman_filter(params, y)
        self.mu = posterior.filtered_means[-1]
        self.Sigma = posterior.filtered_covariances[-1]
        return float(self.mu[0]), float(self.mu[1])

    def get_state(self) -> tuple:
        return float(self.mu[0]), float(self.mu[1])

    def get_mass(self) -> float:
        return float(self.mu[0])

    def get_stability(self) -> float:
        return float(self.mu[1])

    def get_uncertainty(self) -> tuple:
        return float(self.Sigma[0, 0]), float(self.Sigma[1, 1])

    def get_mass_uncertainty(self) -> float:
        return float(self.Sigma[0, 0])

    def get_stability_uncertainty(self) -> float:
        return float(self.Sigma[1, 1])
