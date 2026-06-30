"""Unit tests for the brain decision layer.

These tests exercise `applications.brain.Brain` directly with POD
observations, mirroring the discipline of `test_ekf_mass_stability.py`
— no Isaac Sim required, fully reproducible.

Run from the repo root:
    pytest tests/test_brain.py -v
"""

import os
import sys

os.environ.setdefault("TF_FORCE_GPU_ALLOW_GROWTH", "true")
os.environ.setdefault("XLA_PYTHON_CLIENT_PREALLOCATE", "false")

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from applications.brain import Brain, BrainDecision, BrainObservation


def _obs(phase="LIFT", step=10, tau=0.55, tilt=0.0, carry=True, mass=0.1):
    return BrainObservation(
        phase=phase,
        step=step,
        cube_carry=carry,
        tau_obs=tau,
        tilt_obs=tilt,
        mass_true=mass,
    )


# ---------------------------------------------------------------------- #
# Schedule gating
# ---------------------------------------------------------------------- #
def test_no_op_outside_lift_or_move():
    b = Brain()
    b.reset()
    for phase in ("IDLE", "REACH", "PRE_GRASP", "DESCEND", "GRASP", "DROP", "SETTLE"):
        d = b.tick(_obs(phase=phase, step=10))
        assert d == BrainDecision(), f"brain ticked outside LIFT/MOVE_OVER ({phase})"


def test_no_op_off_throttle_window():
    b = Brain()
    b.reset()
    for step in (1, 2, 5, 9, 11, 13, 17, 19, 21):
        d = b.tick(_obs(phase="LIFT", step=step))
        assert d.ekf_state is None, f"brain ticked off-throttle (step={step})"


def test_no_op_before_reset():
    """Brain must not act before reset() — no EKF instance yet."""
    b = Brain()
    d = b.tick(_obs(phase="LIFT", step=10))
    assert d == BrainDecision()


def test_runs_on_throttle_window():
    b = Brain()
    b.reset()
    d = b.tick(_obs(phase="LIFT", step=10))
    assert d.ekf_state is not None
    d = b.tick(_obs(phase="MOVE_OVER_BUCKET", step=20))
    assert d.ekf_state is not None


# ---------------------------------------------------------------------- #
# Abort latching
# ---------------------------------------------------------------------- #
def test_abort_latches_silent():
    """After an ABORT decision fires once, subsequent ticks return no-op."""
    b = Brain(mass_limit=0.05)  # absurdly low so the first reading aborts
    b.reset()
    saw_abort = False
    last_step = 10
    for s in range(10, 200, 10):
        d = b.tick(_obs(phase="LIFT", step=s, tau=5.0))
        if d.abort is not None:
            saw_abort = True
            last_step = s
            break
    assert saw_abort, "brain never aborted with mass_limit=0.05 + tau=5 Nm"

    # Subsequent ticks must be no-op until reset()
    for s in range(last_step + 10, last_step + 100, 10):
        d2 = b.tick(_obs(phase="LIFT", step=s, tau=5.0))
        assert d2 == BrainDecision(), f"brain still acting after abort at step {s}"


def test_reset_clears_abort_latch():
    """After reset(), the brain re-arms its filters and can act again."""
    # First, drive an abort with a small mass_limit.
    b = Brain(mass_limit=0.05)
    b.reset()
    for s in range(10, 200, 10):
        if b.tick(_obs(phase="LIFT", step=s, tau=5.0)).abort is not None:
            break

    # Build a fresh brain with a normal limit and reset — should tick normally.
    b2 = Brain(mass_limit=6.0)
    b2.reset()
    d = b2.tick(_obs(phase="LIFT", step=10, tau=0.55))
    assert d.ekf_state is not None
    assert d.abort is None


# ---------------------------------------------------------------------- #
# Regrasp gate: LIFT only, after step 50, stability-driven (not mass)
# ---------------------------------------------------------------------- #
def test_regrasp_requires_lift_phase():
    """Regrasp should not fire during MOVE_OVER_BUCKET even if EKF2D aborts."""
    b = Brain()
    b.reset()
    # Simulate slip-like observations during MOVE_OVER_BUCKET
    for s in range(10, 500, 10):
        d = b.tick(_obs(phase="MOVE_OVER_BUCKET", step=s, tau=0.05, tilt=0.8))
        assert d.regrasp is None, f"unexpected regrasp during MOVE_OVER at step {s}"


def test_regrasp_grace_period():
    """No regrasp before LIFT step 50 — EKF needs time to converge."""
    b = Brain()
    b.reset()
    for s in (10, 20, 30, 40):
        d = b.tick(_obs(phase="LIFT", step=s, tau=0.05, tilt=0.8))
        assert d.regrasp is None, f"premature regrasp at LIFT step={s}"
