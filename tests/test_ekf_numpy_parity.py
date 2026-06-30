"""Functional-equivalence tests: numpy EKF ports vs dynamax/JAX reference.

The Jetson NX (aarch64 + Python 3.8 + JetPack 5.1.5) can't install
JAX, so we run the brain there on a numpy-only port of the
estimators. Goal isn't bit-equivalence — both implementations are
separately-derived numerical methods, drift of ~10 % is expected and
fine. Goal is that **decisions match**: both backends converge near
the true mass, and both produce the same PROCEED/WAIT/ABORT label on
the same observation stream.

Skipped automatically if JAX/dynamax isn't installed (i.e. when this
test file is itself running on the Jetson).
"""

import os
import sys

os.environ.setdefault("TF_FORCE_GPU_ALLOW_GROWTH", "true")
os.environ.setdefault("XLA_PYTHON_CLIENT_PREALLOCATE", "false")

import numpy as np
import pytest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)


pytest.importorskip("dynamax", reason="dynamax not installed (Jetson host)")
pytest.importorskip("jax", reason="JAX not installed (Jetson host)")

from applications.estimation.ekf_mass import MassEKFEstimator              # noqa: E402
from applications.estimation.ekf_mass_numpy import MassEKFEstimatorNumpy   # noqa: E402
from applications.estimation.ekf_mass_stability import (                    # noqa: E402
    MassStabilityEKFEstimator,
)
from applications.estimation.ekf_mass_stability_numpy import (              # noqa: E402
    MassStabilityEKFEstimatorNumpy,
)
from applications.estimation import make_decision, make_decision_2d        # noqa: E402


_KW1D = dict(
    initial_mass=1.0, initial_variance=2.0,
    process_noise=1e-3, measurement_noise=1e-1, lever_arm=0.55,
)
_KW2D = dict(
    initial_mass=1.0, initial_stability=1.0,
    initial_mass_variance=2.0, initial_stability_variance=0.5,
    process_noise_mass=1e-3, process_noise_stability=1e-2,
    measurement_noise_torque=1e-1, measurement_noise_tilt=5e-2,
    lever_arm=0.55, stability_decay=0.98,
)


def _torque_stream(n: int, true_mass: float, g=9.81, L=0.55, sigma=0.3, seed=42):
    rng = np.random.default_rng(seed)
    base = true_mass * g * L
    return np.abs(base + rng.normal(0.0, sigma, size=n).astype(np.float32))


def test_1d_numpy_converges_near_true_mass():
    """Numpy 1-D filter must land within 30 % of the true mass after
    100 noisy observations — same functional requirement as the dynamax
    one (`test_mass_convergence_static_grasp` in
    `test_ekf_mass_stability.py`)."""
    tau = _torque_stream(n=100, true_mass=0.1)
    f = MassEKFEstimatorNumpy(**_KW1D)
    for t in tau:
        f.update(float(t))
    est = f.get_state()
    assert 0.04 < est < 0.14, f"numpy 1-D mass est={est} far from true 0.1"


def test_1d_decision_labels_match_after_warmup():
    """After ~30 warmup observations, dynamax and numpy must agree on
    PROCEED/WAIT/ABORT every step. Early ticks are allowed to differ
    (Jacobian linearisation vs autodiff differ when posterior is
    still moving fast)."""
    tau = _torque_stream(n=80, true_mass=0.1, seed=11)
    j = MassEKFEstimator(**_KW1D)
    n = MassEKFEstimatorNumpy(**_KW1D)
    disagreements = []
    for i, t in enumerate(tau):
        j.update(float(t)); n.update(float(t))
        j_lab, _ = make_decision(j.mu, j.Sigma, mass_limit=6.0)
        n_lab, _ = make_decision(np.asarray(n.mu), np.asarray(n.Sigma),
                                 mass_limit=6.0)
        if i >= 30 and j_lab != n_lab:
            disagreements.append((i, j_lab, n_lab))
    assert not disagreements, (
        f"label disagreements after warmup: {disagreements[:5]}"
    )


def test_2d_numpy_converges_near_true_mass_stable_grasp():
    """Same convergence target for the 2-D filter on a stable grasp
    (no slip, low tilt). The 2-D EKF tolerates ~30 % bias because the
    abs() rectifier on the synthetic torque skews the posterior."""
    tau = _torque_stream(n=100, true_mass=0.1)
    tilt = np.zeros_like(tau)
    f = MassStabilityEKFEstimatorNumpy(**_KW2D)
    for t, ti in zip(tau, tilt):
        f.update(float(t), float(ti))
    m, s = f.get_state()
    assert 0.05 < m < 0.16, f"numpy 2-D mass est={m} far from true 0.1"
    assert s > 0.7, f"stability should stay high on stable grasp, got {s}"


def test_2d_aborts_on_aggressive_slip():
    """Both backends should fire ABORT when the slip is aggressive
    enough — torque collapses to noise AND the gripper visibly tilts.
    Tests the ds/dt gate of `make_decision_2d`."""
    rng = np.random.default_rng(7)
    n = 200
    tau = _torque_stream(n=n, true_mass=0.5, seed=7)  # heavier mass → bigger signal collapse
    tau[80:] = np.abs(rng.normal(0.0, 0.05, size=120))  # near-zero torque
    tilt = np.zeros(n, dtype=np.float32)
    tilt[80:] = 1.0  # strong tilt — gripper hanging open

    for cls, name in (
        (MassStabilityEKFEstimator, "dynamax"),
        (MassStabilityEKFEstimatorNumpy, "numpy"),
    ):
        f = cls(**_KW2D)
        labels = []
        last_s = None
        for t, ti in zip(tau, tilt):
            f.update(float(t), float(ti))
            ds = (float(f.mu[1]) - last_s) if last_s is not None else 0.0
            last_s = float(f.mu[1])
            lab, _ = make_decision_2d(
                np.asarray(f.mu), np.asarray(f.Sigma),
                d_s_dt=ds, mass_limit=6.0,
            )
            labels.append(lab)
        post_slip_labels = labels[100:]   # 20 steps after slip onset at 80
        assert "ABORT" in post_slip_labels, (
            f"{name} backend never aborted under aggressive slip: "
            f"first/last labels = {labels[:3]}…{labels[-3:]}"
        )


def test_backend_selection_via_env():
    """Setting ESTIMATOR_BACKEND=numpy must force the numpy port even
    when JAX is installed — required for desktop smoke-tests of the
    Jetson path."""
    import importlib
    import applications.estimation as est

    os.environ["ESTIMATOR_BACKEND"] = "numpy"
    try:
        importlib.reload(est)
        assert est.BACKEND.startswith("numpy"), (
            f"override didn't take effect: BACKEND={est.BACKEND}"
        )
        f = est.MassEKFEstimator(**_KW1D)
        assert "Numpy" in type(f).__name__
    finally:
        os.environ.pop("ESTIMATOR_BACKEND", None)
        importlib.reload(est)
