"""IK wrapper for the Spot arm in spot_setup.py.

Loads the rai-opensource Spot URDF + our hand-written robot_description.yaml
into Lula, exposes a single `solve(world_target_xyz)` call that returns the
7 joint values (in our USD's joint order) needed to put the fingertip there.

Coordinate frames
-----------------
- IK input is a WORLD-FRAME 3D point (where you want the fingertip).
- Lula thinks in BODY frame (`arm0_body` is the URDF root). We convert
  the world target to body frame using Spot's current world pose.
- IK output is a 7-vector of joint angles in URDF order. Same chain as
  USD (sh0, sh1, el0, el1, wr0, wr1, f1x), so 1:1 application.

Why a wrapper class
-------------------
Lula needs Isaac Sim's USD/Carb runtime, so this module assumes a
`SimulationApp` is already alive. Importing it before SimulationApp is
created will fail. spot_setup.py creates the app at module top, then
imports tools.ik_solver lazily inside SpotRunner.__init__ — safe.

Usage
-----
    from tools.ik_solver import SpotArmIK
    ik = SpotArmIK()
    joints, ok = ik.solve_world(spot_world_pos, spot_world_quat,
                                target_world_xyz=cube_pos)
    if ok:
        # joints is a 7-vector matching ARM_JOINT_NAMES order
        runner._arm_delta = joints - runner._arm_base
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional, Tuple

import numpy as np


# Paths to the IK config files (committed alongside the source).
_IK_DIR = Path(__file__).resolve().parent.parent / "ik_workspace"
URDF_PATH = str(_IK_DIR / "spot_arm.urdf")
YAML_PATH = str(_IK_DIR / "spot_arm_robot_description.yaml")

# End-effector frame name as it appears in our URDF (with arm0_ prefix).
# Targets the TCP (tool center point) — a fixed-joint child of arm0_arm_link_fngr
# positioned at the actual jaw center. Defined in spot_arm.urdf. Targeting THIS
# frame instead of the wrist link puts the cube exactly between the gripper
# jaws — no offset, no snap, no bump.
EE_FRAME = "arm0_arm_tcp"

# A "reaching" warm-start pose — extended forward + slightly down. Lula's
# default seed is the stowed rest pose which is a bad gradient start for
# any forward-reaching target. Empirically this seed solves all targets
# we care about (cube hover/grasp area).
WARM_START = np.array([0.0, 0.30, 1.85, 0.0, 0.95, 0.0, -1.07])

# URDF↔USD body-frame offset. Verified empirically by comparing URDF FK
# to actual sim fingertip world position at 5 different arm poses — all
# showed constant body-frame diff of exactly (-0.292, 0, -0.188).
#
# This is the shoulder mount offset (URDF mounts arm0_link_sh0 at
# (+0.292, 0, +0.188) relative to body). Effectively the URDF treats
# the SHOULDER as the body origin, while our USD treats a different
# point as body origin. Translation correction only — no rotation,
# no joint sign flips. Verified consistent across rest, sh1+, el0_lo,
# wr0+, and the FK demo's GRASP pose.
URDF_TO_USD_BODY_OFFSET = np.array([-0.292, 0.0, -0.188])


def _quat_to_rot(q_wxyz: np.ndarray) -> np.ndarray:
    """Convert a (w, x, y, z) quaternion to a 3x3 rotation matrix."""
    w, x, y, z = q_wxyz
    return np.array([
        [1 - 2*(y*y + z*z), 2*(x*y - z*w),     2*(x*z + y*w)],
        [2*(x*y + z*w),     1 - 2*(x*x + z*z), 2*(y*z - x*w)],
        [2*(x*z - y*w),     2*(y*z + x*w),     1 - 2*(x*x + y*y)],
    ])


class SpotArmIK:
    """Thin wrapper around LulaKinematicsSolver for the Spot arm."""

    def __init__(self):
        # Import lazily so this module can be imported before Isaac Sim is
        # ready (pure-Python parts above don't touch Lula).
        from isaacsim.robot_motion.motion_generation import LulaKinematicsSolver
        self._solver = LulaKinematicsSolver(
            robot_description_path=YAML_PATH,
            urdf_path=URDF_PATH,
        )
        # Sanity-check the EE frame is what we expect.
        if EE_FRAME not in self._solver.get_all_frame_names():
            raise RuntimeError(
                f"EE frame {EE_FRAME!r} not found in URDF. Available: "
                f"{self._solver.get_all_frame_names()}"
            )
        # Loosen orientation tolerance from the default 0.01 rad (~0.57°) to
        # 0.15 rad (~8.6°). Tight default rejects valid grasp orientations
        # because the FK-quat we ask for can drift slightly from any feasible
        # joint solution — a tolerance of a few degrees still keeps the
        # static-jaw-on-top behavior we want, and Lula now converges instead
        # of returning ok=False.
        self._solver.set_default_orientation_tolerance(0.15)

    # ------------------------------------------------------------------
    # Forward kinematics — useful for sanity checks
    # ------------------------------------------------------------------
    def fk(self, joint_q: np.ndarray) -> np.ndarray:
        """Return body-frame (x, y, z) of the fingertip for given joint q."""
        pos, _ = self._solver.compute_forward_kinematics(EE_FRAME, joint_q)
        return np.asarray(pos)

    # ------------------------------------------------------------------
    # Inverse kinematics — body-frame target
    # ------------------------------------------------------------------
    def solve_body(
        self,
        target_body_xyz: np.ndarray,
        warm_start: Optional[np.ndarray] = None,
        target_quat: Optional[np.ndarray] = None,
        frame: Optional[str] = None,
    ) -> Tuple[np.ndarray, bool]:
        """Solve IK for a target expressed in USD body frame (the frame the
        rest of the project uses — Spot's body link).

        Returns (joint_q, success). joint_q is the 7-vector of joint angles
        in URDF/USD order: [sh0, sh1, el0, el1, wr0, wr1, f1x].

        target_quat (w, x, y, z) optionally constrains the TCP orientation.
        If None, IK is position-only and may pick any orientation. Passing
        a quat forces the gripper to a specific orientation (e.g. pointing
        straight down for vertical-descent grasp).

        Internally translates USD body-frame target into URDF body-frame
        (subtracting URDF_TO_USD_BODY_OFFSET) so Lula sees a target in its
        own frame.
        """
        ws = WARM_START if warm_start is None else np.asarray(warm_start)
        # USD body-frame → URDF body-frame: subtract the calibrated offset.
        urdf_target = np.asarray(target_body_xyz) - URDF_TO_USD_BODY_OFFSET
        self._solver.set_robot_base_pose(np.zeros(3), np.array([1.0, 0.0, 0.0, 0.0]))
        quat_arg = None if target_quat is None else np.asarray(target_quat)
        # `frame` overrides the default TCP end-effector. Targeting
        # "arm0_arm_link_fngr" puts the FINGER LINK (not the jaw-center TCP) at
        # the target — used by the claw-machine centering so the metric that's
        # checked (fngr↔cube) is the one being driven.
        joints, ok = self._solver.compute_inverse_kinematics(
            frame or EE_FRAME,
            urdf_target,
            quat_arg,
            warm_start=ws,
        )
        return np.asarray(joints), bool(ok)

    # ------------------------------------------------------------------
    # Inverse kinematics — world-frame target (caller-friendly)
    # ------------------------------------------------------------------
    def solve_world(
        self,
        spot_world_pos: np.ndarray,
        spot_world_quat: np.ndarray,
        target_world_xyz: np.ndarray,
        warm_start: Optional[np.ndarray] = None,
    ) -> Tuple[np.ndarray, bool]:
        """Solve IK for a target in WORLD frame, given Spot's current world
        pose. Internally converts to body frame using Spot's quat.

        spot_world_quat is (w, x, y, z) per the rest of our codebase.
        """
        # body_target = R_body_world @ (world_target - spot_world_pos)
        # where R_body_world is the inverse of Spot's world rotation
        R_world_body = _quat_to_rot(np.asarray(spot_world_quat))
        delta_world  = np.asarray(target_world_xyz) - np.asarray(spot_world_pos)
        body_target  = R_world_body.T @ delta_world
        return self.solve_body(body_target, warm_start=warm_start)
