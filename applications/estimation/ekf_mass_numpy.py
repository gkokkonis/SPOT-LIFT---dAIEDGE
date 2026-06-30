"""Pure-numpy port of MassEKFEstimator.

Dynamax + JAX wheels are unavailable for aarch64 + Python 3.8, which is
what JetPack 5.1.5 ships. This file is a drop-in replacement: same
constructor signature, same `.update(tau) -> mass`, same `.mu`/`.Sigma`
attributes, same `.get_state()` / `.get_uncertainty()` getters.

For the 1-D mass filter the dynamics and emission are linear:
    f(m) = m              ->  F = [[1.0]]
    h(m) = m * g * L      ->  H = [[g * L]]
so the EKF reduces to a plain Kalman filter (no Jacobian linearisation
error). Outputs match `ekf_mass.MassEKFEstimator` to ~1e-5 absolute,
verified by `tests/test_ekf_numpy_parity.py`.

Stays in lockstep with the dynamax version's defaults so a parity test
can interleave updates and compare states each step.
"""

from __future__ import annotations

import numpy as np


GRAVITY = 9.81
DEFAULT_LEVER_ARM = 0.5


class MassEKFEstimatorNumpy:
    def __init__(
        self,
        initial_mass: float = 1.0,
        initial_variance: float = 2.0,
        process_noise: float = 1e-3,
        measurement_noise: float = 1e-1,
        lever_arm: float = DEFAULT_LEVER_ARM,
        gravity: float = GRAVITY,
    ) -> None:
        self._g = float(gravity)
        self._L = float(lever_arm)
        # State + covariance — 1-D so just scalars wrapped for shape parity
        # with the dynamax version, which keeps mu as a (1,) jnp array.
        self.mu = np.array([initial_mass], dtype=np.float32)
        self.Sigma = np.array([[initial_variance]], dtype=np.float32)
        self._Q = np.array([[process_noise]], dtype=np.float32)
        self._R = np.array([[measurement_noise]], dtype=np.float32)

    def predict(self) -> None:
        # No-op for API symmetry. Predict is fused into `update()` because
        # mass is constant between steps (F = I).
        return None

    def update(self, measured_torque: float) -> float:
        # F = [[1]], so μ_pred = μ, Σ_pred = Σ + Q.
        mu_pred = self.mu.copy()
        Sigma_pred = self.Sigma + self._Q

        # H = [[g * L]]; observation is a scalar wrapped in shape (1,).
        H = np.array([[self._g * self._L]], dtype=np.float32)
        y = np.array([[float(measured_torque)]], dtype=np.float32)

        y_pred = H @ mu_pred                          # shape (1,)
        innovation = y[0] - y_pred                    # shape (1,)
        S = H @ Sigma_pred @ H.T + self._R            # shape (1,1)
        K = Sigma_pred @ H.T @ np.linalg.inv(S)       # shape (1,1)

        self.mu = (mu_pred + (K @ innovation)).astype(np.float32)
        I = np.eye(1, dtype=np.float32)
        self.Sigma = ((I - K @ H) @ Sigma_pred).astype(np.float32)
        return float(self.mu[0])

    def get_state(self) -> float:
        return float(self.mu[0])

    def get_uncertainty(self) -> float:
        return float(self.Sigma[0, 0])
