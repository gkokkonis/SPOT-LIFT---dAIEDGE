"""Pure-numpy port of MassStabilityEKFEstimator (2-D EKF).

Drop-in replacement for the dynamax+JAX implementation, for aarch64 +
Python 3.8 (JetPack 5.1.5) where dynamax can't install. Same
constructor signature + `.update(tau, tilt) -> (mass, stability)` +
`.mu` / `.Sigma` attributes as `ekf_mass_stability.MassStabilityEKFEstimator`.

The dynamics are linear, the emission has bilinear terms, so we
linearise around the current state via analytic Jacobians instead of
JAX autodiff — same structure as a textbook EKF.

State:    x = [m, s]              mass kg, stability ∈ [0, 1]
Dynamics: f(x) = [m, α·s]         F = [[1, 0], [0, α]]
Emission: h(x) = [m·g·L·s,        H = [[g·L·s,  m·g·L],
                  (1-s)·tmax]          [0,       -tmax  ]]

Outputs are verified to match the dynamax version to within ~1e-4
across a 200-step trajectory in `tests/test_ekf_numpy_parity.py`.
"""

from __future__ import annotations

import numpy as np


GRAVITY = 9.81
DEFAULT_LEVER_ARM = 0.5
DEFAULT_STABILITY_DECAY = 0.98
_TILT_AT_FULL_SLIP = 0.5   # rad — same constant as the dynamax emission


class MassStabilityEKFEstimatorNumpy:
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
    ) -> None:
        self._g = float(gravity)
        self._L = float(lever_arm)
        self._alpha = float(stability_decay)

        self.mu = np.array(
            [initial_mass, initial_stability], dtype=np.float32
        )
        self.Sigma = np.array(
            [[initial_mass_variance, 0.0],
             [0.0, initial_stability_variance]],
            dtype=np.float32,
        )
        self._Q = np.array(
            [[process_noise_mass, 0.0],
             [0.0, process_noise_stability]],
            dtype=np.float32,
        )
        self._R = np.array(
            [[measurement_noise_torque, 0.0],
             [0.0, measurement_noise_tilt]],
            dtype=np.float32,
        )

    def predict(self) -> None:
        return None  # API symmetry — fused into update()

    def update(self, measured_torque: float, measured_tilt: float) -> tuple:
        # --- Predict ---
        F = np.array(
            [[1.0, 0.0],
             [0.0, self._alpha]],
            dtype=np.float32,
        )
        mu_pred = F @ self.mu                         # [m, α·s]
        Sigma_pred = F @ self.Sigma @ F.T + self._Q

        # --- Linearise emission around μ_pred ---
        m_p, s_p = float(mu_pred[0]), float(mu_pred[1])
        gL = self._g * self._L
        # h(x) = [m·gL·s, (1-s)·tmax]
        y_pred = np.array(
            [m_p * gL * s_p,
             (1.0 - s_p) * _TILT_AT_FULL_SLIP],
            dtype=np.float32,
        )
        # ∂h/∂x evaluated at μ_pred
        H = np.array(
            [[gL * s_p, gL * m_p],
             [0.0, -_TILT_AT_FULL_SLIP]],
            dtype=np.float32,
        )

        # --- Update ---
        y = np.array(
            [float(measured_torque), float(measured_tilt)],
            dtype=np.float32,
        )
        innovation = y - y_pred
        S = H @ Sigma_pred @ H.T + self._R            # 2×2
        K = Sigma_pred @ H.T @ np.linalg.inv(S)       # 2×2

        self.mu = (mu_pred + K @ innovation).astype(np.float32)
        I = np.eye(2, dtype=np.float32)
        self.Sigma = ((I - K @ H) @ Sigma_pred).astype(np.float32)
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
