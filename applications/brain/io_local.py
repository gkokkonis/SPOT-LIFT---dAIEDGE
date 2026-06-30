"""LocalBrainIO — in-process adapter for the brain.

Reads observations directly off a SpotSetup instance's attributes.
Applies decisions by calling its methods. Used by the desktop Isaac
path today; ROS adapter lives in `applications/brain/io_ros.py` (Phase 3).
"""

from __future__ import annotations

import numpy as np

from applications.brain.io import BrainDecision, BrainObservation


# Synthesised observation constants — match the legacy _step_ekf math.
_GRAVITY = 9.81
_LEVER_ARM = 0.55       # el0 → cube-center distance at the LIFT pose
_SENSOR_NOISE = 0.3     # N·m, rms; matches a 1 N FT sensor at the lever


class LocalBrainIO:
    """Adapter that wires the brain to a SpotSetup instance in-process."""

    def __init__(self, setup) -> None:
        self._setup = setup

    def read(self) -> BrainObservation:
        s = self._setup

        mass_true = self._read_cube_mass()

        # Synthetic torque — the FORCED_SLIP flag zeros effective mass to
        # let the EKF detect the post-slip collapse.
        effective_mass = (
            0.0 if getattr(s, "_force_slip_active", False) else mass_true
        )
        noise = float(np.random.normal(0.0, _SENSOR_NOISE))
        tau_obs = float(abs(effective_mass * _GRAVITY * _LEVER_ARM + noise))

        try:
            tilt_obs = float(s._get_tilt())
        except Exception:
            tilt_obs = 0.0

        return BrainObservation(
            phase=getattr(s, "_demo_phase", "IDLE"),
            step=int(getattr(s, "_demo_step", 0)),
            cube_carry=bool(getattr(s, "_cube_carry", False)),
            tau_obs=tau_obs,
            tilt_obs=tilt_obs,
            mass_true=mass_true,
        )

    def apply(self, decision: BrainDecision) -> None:
        s = self._setup

        if decision.ekf_state is not None:
            (
                state1d, reason1d, mu_1d, sigma_1d,
                mass2d, stab2d, ds_dt,
                state2d, reason2d, tau,
            ) = decision.ekf_state
            s._ekf_decision = (state1d, reason1d)
            s._ekf2d_decision = (state2d, reason2d)
            # Stash the raw posterior values on the runner so the live dashboard
            # can render them (they otherwise only exist in the log + this tuple).
            # All REAL EKF outputs — confidence bar = stability, mass readout =
            # mass2d, etc. Naive mode never runs this path, so these stay None.
            s._ekf2d_mass      = float(mass2d)
            s._ekf2d_stability = float(stab2d)
            s._ekf2d_dsdt      = float(ds_dt)
            s._ekf1d_sigma     = float(sigma_1d)

            # Replicate the legacy logging cadence: log on state change OR
            # every 50 steps, so the dashboard tail keeps the historical
            # rhythm and unit tests of log parsing still pass.
            prev1d = getattr(s, "_ekf_last_logged_state", None)
            if state1d != prev1d or (s._demo_step % 50 == 0):
                s._log(
                    f"[EKF] {s._demo_phase} step={s._demo_step} "
                    f"tau_raw={tau:+.2f} tau_res={tau:+.3f} "
                    f"mu={mu_1d:.3f}kg sigma={sigma_1d:.4f} -> {state1d}"
                )
                s._ekf_last_logged_state = state1d

            prev2d = getattr(s, "_ekf2d_last_state", None)
            if state2d != prev2d or (s._demo_step % 50 == 0):
                s._log(
                    f"[EKF2D] {s._demo_phase} step={s._demo_step} "
                    f"mass={mass2d:.2f}kg stab={stab2d:.2f} "
                    f"tilt={s._get_tilt():.2f}rad ds/dt={ds_dt:+.3f} -> {state2d}"
                )
                s._ekf2d_last_state = state2d

        if decision.abort:
            s._log(f"[EKF] ABORT — {decision.abort}")
            s._stop_carrying_cube()
            s._ekf_aborted = True
            # The B flow's terminal abort jumps to its DROP phase. The V flow
            # owns its own terminal path (V_RELEASE / re-grasp), so don't hijack
            # a V_ phase into the B-flow DROP state machine.
            if not str(getattr(s, "_demo_phase", "")).startswith("V_"):
                s._demo_phase = "DROP"
                s._demo_step = 0
                if s._arm_delta is not None:
                    s._demo_phase_start = s._arm_delta.copy()
            return  # abort is terminal — don't also try regrasp this tick

        # NOTE: decision.regrasp is intentionally NOT acted on here.
        # _step_demo already runs a regrasp check every physics tick based
        # on `self._ekf2d_decision` (updated above), so the brain only
        # needs to publish intent — the bridge handles dispatch. The ROS
        # adapter will translate decision.regrasp into a /spot/cmd/regrasp
        # message; the LocalBrainIO path lets the existing loop fire.

    # ------------------------------------------------------------------ #
    # Private helpers
    # ------------------------------------------------------------------ #
    def _read_cube_mass(self) -> float:
        """Pull cube ground-truth mass from USD MassAPI; fall back to 1.0 kg."""
        try:
            import omni.usd
            from pxr import UsdPhysics

            stage = omni.usd.get_context().get_stage()
            cube_prim = stage.GetPrimAtPath("/World/TargetCube")
            return float(
                UsdPhysics.MassAPI(cube_prim).GetMassAttr().Get() or 1.0
            )
        except Exception:
            return 1.0
