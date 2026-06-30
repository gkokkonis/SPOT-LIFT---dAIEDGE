"""Online mass estimation via Extended Kalman Filter (Dynamax + JAX).

State:    x = [mass]                       (kg, scalar)
Dynamics: f(x) = x                         (mass is constant during a grasp)
Emission: h(x) = mass * g * L              (predicted wrist torque, Nm)

Per the project constitution: Dynamax + JAX only, no manual Jacobians.
"""

import os

# Defensive: set BEFORE jax import so JAX doesn't grab all VRAM if a GPU
# is configured. CPU mode is also fine for 1D state.
os.environ.setdefault("TF_FORCE_GPU_ALLOW_GROWTH", "true")
os.environ.setdefault("XLA_PYTHON_CLIENT_PREALLOCATE", "false")

import jax.numpy as jnp
from dynamax.nonlinear_gaussian_ssm import (
    ParamsNLGSSM,
    extended_kalman_filter,
)


GRAVITY = 9.81           # m/s^2
DEFAULT_LEVER_ARM = 0.5  # meters, effective shoulder→TCP distance


class MassEKFEstimator:
    """1D EKF that estimates payload mass from wrist torque measurements.

    Use one fresh instance per grasp. The filter assumes the payload mass
    does not change between updates (identity dynamics).
    """

    def __init__(
        self,
        initial_mass: float = 1.0,
        initial_variance: float = 2.0,
        process_noise: float = 1e-3,
        measurement_noise: float = 1e-1,
        lever_arm: float = DEFAULT_LEVER_ARM,
        gravity: float = GRAVITY,
    ):
        self._g = gravity
        self._L = lever_arm

        self.mu = jnp.array([initial_mass], dtype=jnp.float32)
        self.Sigma = jnp.array([[initial_variance]], dtype=jnp.float32)

        self._Q = jnp.array([[process_noise]], dtype=jnp.float32)
        self._R = jnp.array([[measurement_noise]], dtype=jnp.float32)

    def _dynamics(self, x):
        return x

    def _emission(self, x):
        return x * self._g * self._L

    def predict(self):
        # No-op: mass is constant. Predict step is fused into update via Dynamax.
        return None

    def update(self, measured_torque: float) -> float:
        y = jnp.array([[float(measured_torque)]], dtype=jnp.float32)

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
        return float(self.mu[0])

    def get_state(self) -> float:
        return float(self.mu[0])

    def get_uncertainty(self) -> float:
        return float(self.Sigma[0, 0])
