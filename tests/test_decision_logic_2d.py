"""Unit tests for the 2-D decision gate (PROCEED / WAIT / ABORT).

Exercises every branch of `make_decision_2d` independently — no Isaac
Sim, no EKF, just the pure decision logic with synthesised posterior
tuples.

Run from the repo root:
    pytest tests/test_decision_logic_2d.py -v
"""

import os
import sys

# Make the project root importable
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

import numpy as np

from applications.estimation import make_decision_2d


def _mu_sigma(mass, stability, sigma_m, sigma_s):
    mu = np.array([float(mass), float(stability)], dtype=np.float32)
    Sigma = np.array(
        [[float(sigma_m), 0.0],
         [0.0, float(sigma_s)]],
        dtype=np.float32,
    )
    return mu, Sigma


def test_proceed_happy_path():
    mu, Sigma = _mu_sigma(mass=0.10, stability=0.95, sigma_m=0.05, sigma_s=0.05)
    state, reason = make_decision_2d(mu, Sigma, d_s_dt=0.0)
    assert state == "PROCEED", f"expected PROCEED, got {state}: {reason}"


def test_abort_mass_exceeds_limit():
    mu, Sigma = _mu_sigma(mass=8.0, stability=0.95, sigma_m=0.05, sigma_s=0.05)
    state, reason = make_decision_2d(mu, Sigma, d_s_dt=0.0)
    assert state == "ABORT", f"expected ABORT, got {state}"
    assert "Mass" in reason and "exceeds" in reason, reason


def test_abort_stability_too_low():
    mu, Sigma = _mu_sigma(mass=0.10, stability=0.15, sigma_m=0.05, sigma_s=0.05)
    state, reason = make_decision_2d(mu, Sigma, d_s_dt=0.0)
    assert state == "ABORT", f"expected ABORT, got {state}"
    assert "Stability" in reason and "slipping" in reason, reason


def test_abort_stability_collapsing_fast():
    """Stability still nominally OK but ds/dt is very negative → ABORT."""
    mu, Sigma = _mu_sigma(mass=0.10, stability=0.70, sigma_m=0.05, sigma_s=0.05)
    state, reason = make_decision_2d(mu, Sigma, d_s_dt=-0.10)
    assert state == "ABORT", f"expected ABORT, got {state}"
    assert "collapsing" in reason.lower(), reason


def test_wait_high_mass_uncertainty():
    mu, Sigma = _mu_sigma(mass=0.10, stability=0.95, sigma_m=1.0, sigma_s=0.05)
    state, reason = make_decision_2d(mu, Sigma, d_s_dt=0.0)
    assert state == "WAIT", f"expected WAIT, got {state}"
    assert "Mass uncertainty" in reason, reason


def test_wait_high_stability_uncertainty():
    mu, Sigma = _mu_sigma(mass=0.10, stability=0.95, sigma_m=0.05, sigma_s=0.5)
    state, reason = make_decision_2d(mu, Sigma, d_s_dt=0.0)
    assert state == "WAIT", f"expected WAIT, got {state}"
    assert "Stability uncertainty" in reason, reason


def test_wait_stability_below_proceed_threshold():
    """Stability > stability_min (no ABORT) but < stability_proceed → WAIT."""
    mu, Sigma = _mu_sigma(mass=0.10, stability=0.45, sigma_m=0.05, sigma_s=0.05)
    state, reason = make_decision_2d(mu, Sigma, d_s_dt=0.0)
    assert state == "WAIT", f"expected WAIT, got {state}"
    assert "proceed threshold" in reason.lower(), reason


def test_priority_abort_over_wait():
    """ABORT conditions take priority over WAIT conditions."""
    # mass exceeds limit AND high uncertainty — should ABORT, not WAIT
    mu, Sigma = _mu_sigma(mass=10.0, stability=0.95, sigma_m=1.5, sigma_s=0.05)
    state, _ = make_decision_2d(mu, Sigma, d_s_dt=0.0)
    assert state == "ABORT"
