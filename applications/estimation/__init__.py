"""Estimator backend selection.

**The DEFAULT is numpy on every host.** `MassEKFEstimator` and
`MassStabilityEKFEstimator` resolve to the pure-numpy ports unless
`ESTIMATOR_BACKEND=dynamax` (or `=jax`) explicitly opts into Dynamax+JAX.

Why numpy by default: Dynamax rebuilds its `ParamsNLGSSM` (with fresh
closure lambdas) on every `update()`, so JAX re-dispatches ~0.3-0.4 s per
call. Inside the physics callback at the brain's ~6 Hz throttle that dropped
V_LIFT/V_HOLD to ~25 steps/s (a 14× stall during the grasp→re-grasp window).
The numpy ports are plain KF/EKF matrix math (microseconds/update),
parity-verified to ~1e-4 vs Dynamax (`tests/test_ekf_numpy_parity.py`) — far
tighter than the decision gates (stability_min=0.30, dsdt_abort=-0.05). It's
also the only backend the Jetson NX can run (no JAX wheel for aarch64/Py3.8),
so desktop now matches the deployed edge.

Dynamax is retained for the parity test (which imports it directly) and for
anyone who explicitly sets `ESTIMATOR_BACKEND=dynamax`.
"""

import os

from applications.estimation.decision_logic import make_decision
from applications.estimation.decision_logic_2d import make_decision_2d


_backend = os.environ.get("ESTIMATOR_BACKEND", "").lower()


def _import_dynamax():
    from applications.estimation.ekf_mass import MassEKFEstimator
    from applications.estimation.ekf_mass_stability import (
        MassStabilityEKFEstimator,
    )
    return MassEKFEstimator, MassStabilityEKFEstimator


def _import_numpy():
    from applications.estimation.ekf_mass_numpy import (
        MassEKFEstimatorNumpy as MassEKFEstimator,
    )
    from applications.estimation.ekf_mass_stability_numpy import (
        MassStabilityEKFEstimatorNumpy as MassStabilityEKFEstimator,
    )
    return MassEKFEstimator, MassStabilityEKFEstimator


if _backend in ("dynamax", "jax"):
    try:
        MassEKFEstimator, MassStabilityEKFEstimator = _import_dynamax()
        BACKEND = f"dynamax (opt-in via ESTIMATOR_BACKEND={_backend})"
    except ImportError:
        MassEKFEstimator, MassStabilityEKFEstimator = _import_numpy()
        BACKEND = "numpy (dynamax requested but unavailable)"
else:
    MassEKFEstimator, MassStabilityEKFEstimator = _import_numpy()
    BACKEND = (
        "numpy (forced via ESTIMATOR_BACKEND=numpy)"
        if _backend == "numpy" else "numpy (default)"
    )


__all__ = [
    "MassEKFEstimator",
    "make_decision",
    "MassStabilityEKFEstimator",
    "make_decision_2d",
    "BACKEND",
]
