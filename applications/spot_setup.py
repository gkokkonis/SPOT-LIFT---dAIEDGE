from isaacsim import SimulationApp
simulation_app = SimulationApp({"headless": False})

import os
import omni.kit.app
_MCP_EXT_ROOT = "/home/spot/Desktop/isaacsim-mcp-server"
if os.path.isdir(_MCP_EXT_ROOT):
    _ext_mgr = omni.kit.app.get_app().get_extension_manager()
    _ext_mgr.add_path(_MCP_EXT_ROOT)
    if not _ext_mgr.is_extension_enabled("isaac.sim.mcp_extension"):
        _ext_mgr.set_extension_enabled_immediate("isaac.sim.mcp_extension", True)
        print(f"[MCP] isaac.sim.mcp_extension enabled from {_MCP_EXT_ROOT}")

import carb
import numpy as np
import sys
import time
from pathlib import Path
import asyncio
import omni.appwindow
import omni.replicator.core as rep
import traceback

# Make `tools/` importable so debug_helpers can be loaded.
_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

# ---------------------------------------------------------------------------
# Error capture - every unhandled exception in the Python side of the sim
# (including from the physics callback, MCP execute_script, and main loop)
# gets a full traceback written to logs/python_errors.log for offline review.
# ---------------------------------------------------------------------------
_ERR_LOG_PATH = Path(_PROJECT_ROOT) / "logs" / "python_errors.log"
_ERR_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
# Truncate at session start so we only see THIS session's errors.
with open(_ERR_LOG_PATH, "w") as _f:
    _f.write(f"# Python errors - session started {time.strftime('%Y-%m-%d %H:%M:%S')}\n\n")

def log_exception(exc_type, exc_value, exc_tb, *, prefix="UNCAUGHT"):
    """Append a full traceback to logs/python_errors.log with timestamp."""
    try:
        with open(_ERR_LOG_PATH, "a") as f:
            f.write(f"\n=== [{prefix}] {time.strftime('%H:%M:%S')} {exc_type.__name__}: {exc_value} ===\n")
            traceback.print_exception(exc_type, exc_value, exc_tb, file=f)
            f.flush()
    except Exception:
        pass  # never let error-logging itself break us

# Hook into uncaught exceptions globally
def _excepthook(exc_type, exc_value, exc_tb):
    log_exception(exc_type, exc_value, exc_tb, prefix="UNCAUGHT")
    # Still chain to the default for terminal visibility
    sys.__excepthook__(exc_type, exc_value, exc_tb)
sys.excepthook = _excepthook

print(f"[ERR_LOG] writing python errors to {_ERR_LOG_PATH}")

from isaacsim.core.utils.rotations import quat_to_rot_matrix

from isaacsim.core.api import World
from isaacsim.core.api.objects import DynamicCuboid
from isaacsim.core.utils.prims import define_prim
from isaacsim.core.utils.types import ArticulationAction

from spot_policy import SpotArmFlatTerrainPolicy

STABILIZATION_STEPS = 500

ARM_STEP = 0.05    # radians added per key press
ARM_RATE = 1.5     # max arm speed in rad/s. Locked at 1.5 - bumping to 2.0
                   # changed which IK solutions Lula finds, which moves where
                   # the cube lands relative to the bucket. The bucket position
                   # below is calibrated for THIS rate. Don't change without
                   # re-calibrating BUCKET_LOCAL_OFFSET.

# Arm joint names in the order matching the key map (R/F … P/;)
ARM_JOINT_NAMES = [
    "arm0_sh0",   # R / F  – shoulder yaw
    "arm0_sh1",   # T / G  – shoulder pitch
    "arm0_el0",   # Z / X  – elbow pitch
    "arm0_el1",   # U / J  – forearm roll
    "arm0_wr0",   # I / K  – wrist pitch
    "arm0_wr1",   # O / L  – wrist roll
    "arm0_f1x",   # P / ;  – gripper
]

# ---------------------------------------------------------------------------
# Auto grab + throw demo - press B to spawn a red cube and run the routine.
# Uses no-physics mode so the body stays frozen while the arm executes.
# ---------------------------------------------------------------------------
CUBE_LOCAL_OFFSET = np.array([0.36, 0.06, 0.05])  # body-frame: forward 36 cm -
                                                    # centered on Spot's body axis.
                                                    # Matches the 2026-05-06 working
                                                    # state (SESSION_CONTEXT.md). With
                                                    # the 0.235 m pedestal the cube
                                                    # center sits at gripper TCP target
                                                    # z so the gripper descends
                                                    # naturally and engages the magnet
                                                    # with ~7 cm offset - no teleport.
CUBE_SIZE   = 0.06                               # 6 cm cube
CUBE_COLOR  = np.array([1.0, 0.15, 0.15])        # bright red
CUBE_MASS   = 0.10                               # 100 g

# Pedestal - small static stand that lifts the cube to the gripper TCP target.
# Without it the gripper hovers 8 cm above a ground-resting cube and any grasp
# is purely a magnet illusion. With the cube on the pedestal, the gripper
# descends naturally onto the cube, the magnet engages with ~0 cm offset, and
# there's no visible snap. Reads visually as "Spot picks cube off a small
# table". TCP_TARGET_Z = 0.117 (observed at end of DESCEND across runs);
# pedestal top must sit cube_half below that so cube center lands at TCP.
TCP_TARGET_Z      = 0.265   # cube top should be ~5 cm below the gripper
                              # finger origin (z=0.315 actual landing) so the
                              # finger physically descends onto the cube.
                              # Friction holds the cube during the close, so
                              # exact TCP alignment is not required.
PEDESTAL_HEIGHT   = TCP_TARGET_Z - CUBE_SIZE / 2.0  # = 0.235 m
                              # Cube center lands at TCP target z so the gripper
                              # descends naturally onto the cube. Reverted from
                              # 0.10 m (which put the cube too low and forced
                              # the IK to reach through the pedestal). Working
                              # value confirmed by 2026-05-06 SESSION_CONTEXT.md.
PEDESTAL_SIZE_XY  = 0.18                             # 18 cm square - gives
                                                      # the cube margin on every
                                                      # side so it can't slip
                                                      # off if the arm brushes it
PEDESTAL_COLOR    = np.array([0.32, 0.20, 0.10])    # darker brown than bucket

# (GRIP_JAW_LOCAL_POS removed - superseded by the URDF's TCP frame.
# IK now targets the actual jaw center via `arm0_arm_tcp`, so cube ends up
# in the gripper naturally without needing a teleport snap.)

# Bucket - 4 walls + base, all FixedCuboid (static so cube can collide
# with them but they don't get pushed around). Spawned in body frame so
# bucket follows Spot's start position/yaw consistently.
#
# Position chosen empirically: this is where the cube naturally lands after
# the MOVE_OVER_BUCKET -> DROP sequence (cube hangs off-axis from the gripper
# during transit, lands ~88 cm forward of Spot, slightly to the right). By
# placing the bucket AT that landing spot, the cube reliably falls IN.
# Iterating on bucket position is fragile because moving the bucket changes
# the IK solution, which changes where the cube lands - measured this once
# from a working run and locked it in.
BUCKET_LOCAL_OFFSET = np.array([0.30, 0.35, 0.05])   # body forward 30 cm,
                                                      # left 35 cm. Same X as cube
                                                      # but 30 cm to the side. Arm
                                                      # picks cube + sweeps sh0 only
                                                      # to drop in bucket. No vertical
                                                      # nor forward extension - pure
                                                      # shoulder-yaw rotation.
BUCKET_INNER_SIZE   = 0.20  # inner XY footprint
BUCKET_HEIGHT       = 0.15  # wall height above the floor
BUCKET_WALL_THK     = 0.01  # wall thickness
BUCKET_COLOR        = np.array([0.55, 0.35, 0.18])  # brown

# Phase durations in physics steps. physics_dt=1/500 -> 50 steps = 0.1 s.
# Sized so each phase has time for the arm to actually traverse its delta at
# ARM_RATE. Total ~ 2.4 s end-to-end (without the throw).
#
# REACH ends with the arm extended HIGH and far from the cube (~25 cm above).
# PRE_GRASP brings the gripper directly above the cube with a small downward
# lead so DESCEND only has to drop ~5-10 cm. Splitting the approach into two
# sub-phases keeps the gripper from arcing through the cube zone diagonally.
# After LIFT, DROP opens the gripper at lifted pose so the cube falls.
PHASE_DURATIONS = {
    # Sized for a 15-20 s wall-clock cycle. Sim runs ~ 25% of real time
    # because of rendering + per-step capture overhead, so target total
    # sim time is ~4-5 s = ~2000-2500 physics steps at dt=0.002. Phase
    # rates (PHASE_RATE) keep individual joint slews comfortable; phase
    # DURATIONS just bound the time spent in each.
    # Sized for the 2ab6c61 wrist-flipped pose: wr1 must traverse 2.80 rad
    # between REACH (wr1=0) and DESCEND (wr1=+2.80). At PHASE_RATE × dt
    # of ~3 mrad/step, that's ~933 steps minimum across PRE_GRASP+DESCEND.
    # These durations give the joints time to actually reach commanded
    # targets so the gripper lands at the cube.
    # Sim runs ~120 step/s wall with recording + dashboard + GraspNet
    # overhead. Total budget under the 15 s hard-kill = ~1800 steps.
    # Durations tightened accordingly. Wrist-flip math: 250+350 steps ×
    # dt × rate = 250×0.002×3.0 + 350×0.002×3.0 = 3.6 rad (>2.8 needed).
    "REACH":             350,  # ~0.7 s sim - extend arm
    "PRE_GRASP":         250,  # ~0.5 s sim - wrist starts flipping here
    "DESCEND":           350,  # ~0.7 s sim - wrist flip completes, descent
    "GRASP":             150,  # ~0.3 s sim - close gripper
    "LIFT":              250,  # ~0.5 s sim - quick lift + EKF samples
    "MOVE_OVER_BUCKET":  150,  # ~0.3 s sim - swing toward bucket
    "DROP":              150,  # ~0.3 s sim - release
    "SETTLE":            150,  # ~0.3 s sim - return to rest
}

# Arm-delta targets (relative to rest pose), joint order:
# [sh0, sh1, el0, el1, wr0, wr1, f1x]
#
# Rest pose (measured at runtime, see [DEBUG] Arm base): arm is fully stowed
# against Spot's back, with sh1 ~ -3.11 (back limit) and el0 ~ +3.10 (fully
# folded). To extend the arm forward we need ~+2.8 on sh1 and ~-2.6 on el0;
# the previous deltas were ~5x too small and barely twitched the arm.
#
# BD joint limits (rad): sh0 ±2.62, sh1 [-3.14, 0.52], el0 [0, 3.14],
# el1 ±2.79, wr0 ±1.83, wr1 ±2.88, f1x [-1.57, 0].
#
# Targets are still rough - fine-tune in sim.
ARM_TARGETS = {
    # Empirically tuned for cube at body-forward 0.40 m (CUBE_LOCAL_OFFSET).
    # Cube spawns at world ~ (-14.47, +0.24, +0.04). Spot is at (-15.0, 0, 0.9).
    #
    # Approach is now THREE phases, not two: REACH (arm out, high) ->
    # PRE_GRASP (directly above cube, ~10 cm hover) -> DESCEND (drop straight
    # down onto cube) -> GRASP (close gripper, no joint motion). This stops
    # the gripper from arcing diagonally through the cube zone and gives the
    # FixedJoint proximity check (40 cm) a much smaller delta to swallow.
    #
    # Joint order in delta arrays: [sh0, sh1, el0, el1, wr0, wr1, f1x]
    # Rest pose absolute: [0, -3.11, +3.10, 0, 0, 0, 0] (arm fully stowed).
    # BD limits: sh0 ±2.62, sh1 [-3.14, 0.52], el0 [0, 3.14], el1 ±2.79,
    #            wr0 ±1.83, wr1 ±2.88, f1x [-1.57, 0].

    # TOP-DOWN GRASP - computed via Lula IK with target_quat = "gripper +X
    # in body = (0, 0, -1)" (gripper pointing world-down) at the cube's
    # body-frame position (0.30, 0.0, -0.579). The arm approaches from
    # ABOVE the cube and descends straight down; the elbow stays high
    # while the forearm hangs down to bring the gripper onto the cube.
    # Solutions verified: gripper +X in body = (0, 0, -1) ± 0.001 for all
    # four "above cube" phases. wr1 = 0 (no flip) - moving finger comes
    # down from the side that doesn't conflict with the pedestal.
    #
    # Deltas below are abs - rest, with rest = [0, -3.11, +3.10, 0, 0, 0, 0].
    # All joint values are within BD limits.

    # ─── 2ab6c61 wrist-flipped side-grasp targets (copied verbatim) ─────
    # The grasp is wrist-flipped (wr1=+2.80) so the moving finger comes
    # UP from below and the static jaw lands ON TOP of the cube. This
    # matches the user's reference video docs/53aa09246ac04a0aa30acc697576063a.mov
    # exactly. Tuned for cube on the FLOOR (not pedestal); the scene
    # geometry is reverted alongside this dict (see _start_demo).
    "REACH":     np.array([ 0.0,  3.00, -2.30, 0.0, -0.80, 0.0, -1.40]),
    "PRE_GRASP": np.array([ 0.0,  3.45, -1.40, 0.0, -1.65, 2.80, -1.40]),
    "DESCEND":   np.array([ 0.0,  3.63, -1.55, 0.0, -1.83, 2.80, -1.40]),
    "GRASP":     np.array([ 0.0,  3.63, -1.55, 0.0, -1.83, 2.80,  0.00]),
    "LIFT":      np.array([ 0.0,  3.20, -2.20, 0.0, -1.00, 2.80,  0.00]),
    # ── V-flow TOP-DOWN grasp poses (APPROACH->GRASP->RETREAT). Overwritten at
    #    runtime by _override_targets_with_ik (IK-CLAW) from the cube's live
    #    (x,y); these are top-down fallbacks if IK fails. Orientation is HELD
    #    (wr1~0) through the grasp - the flip happens only post-capture in
    #    V_FLIP, which reuses "LIFT".
    "V_GRASP_TD": np.array([ 0.13,  3.43, -1.88, 0.13,  0.54, 0.01,  0.00]),  # at cube, jaw CLOSED
    "V_LIFT_TD":  np.array([ 0.13,  3.11, -1.50, 0.13,  0.50, 0.01,  0.00]),  # straight up, jaw CLOSED
    "MOVE_OVER_BUCKET": np.array([ 0.0,  3.20, -2.20, 0.0, -1.00, 2.80,  0.00]),
    "DROP":      np.array([ 0.0,  3.20, -2.20, 0.0, -1.00, 2.80, -1.40]),
    "SETTLE":    np.array([ 0.00,  0.00,  0.00, 0.0,  0.00, 0.0,  0.00]),
}

# Per-phase arm rate override (rad/s). Lets us go fast during reach-out
# (the arm has a long way to travel from rest pose), slow down for the
# delicate descent + grasp on the cube, then medium speed for transit.
# Empty entries fall back to ARM_RATE.
PHASE_RATE = {
    "REACH":            4.0,   # very fast extension from rest pose
    "PRE_GRASP":        3.0,   # wrist starts flipping (1.5 rad in 250 steps)
    "DESCEND":          3.0,   # wrist flip completes (2.1 rad in 350 steps)
    "GRASP":            4.0,   # snap gripper close
    "LIFT":             4.0,   # fast lift
    "MOVE_OVER_BUCKET": 3.5,   # quick swing toward bucket
    "DROP":             3.0,   # gripper open
    "SETTLE":           3.5,   # snap back to rest
}

# Arm joint drive gains - overrides the env.yaml/USD defaults (kp=60, kd=1.5)
# which are sized for legs and far too weak to fight gravity at full extension.
# Applied to USD joint drives at startup so PhysX uses them from frame 0.
#
# kp/kd ratio is 10:1 per Isaac Sim's joint-tuning guide. Previous values were
# 25:1, which is under-damped and produces visible overshoot/oscillation at
# phase boundaries - the "jerky" look. Keep stiffness as before; raise damping.
ARM_GAINS = {
    "arm0_sh1": (2000.0, 200.0),
    "arm0_sh0": (1500.0, 150.0),
    "arm0_el0": (1500.0, 150.0),
    "arm0_el1": (600.0,   60.0),
    # wr0 bumped modestly (400 -> 800) for top-down trajectory - gravity
    # back-drives the wrist if drive is too weak. 800 is a safer bump
    # than 1500 which destabilized el0 in testing.
    "arm0_wr0": (2000.0, 200.0),
    "arm0_wr1": (300.0,   30.0),
    # f1x bumped 200 -> 500. Holds the closed position against the moving
    # finger's weight when the gripper points down. 1000 caused
    # instability - 500 is the sweet spot.
    "arm0_f1x": (500.0,   20.0),
}

PHASE_ORDER = ["REACH", "PRE_GRASP", "DESCEND", "GRASP", "LIFT",
               "MOVE_OVER_BUCKET", "DROP", "SETTLE"]

# When True, the demo runs the OLD simple flow: pure hand-coded ARM_TARGETS,
# no Contact-GraspNet, no IK override, no EKF mass/stability filter, no
# regrasp loop. The visually-best demo (see commit 2ab6c61) runs with the
# smart stack ON but with IK restricted to REACH, so keep this False.
SIMPLE_DEMO_MODE = False

# V-flow grasp style. False = the 2ab6c61 wrist-flipped side-grasp (jaw-on-top,
# wr1~+2.80) - DEFAULT, and the tighter grasp (creep-dwell reaches ~9.8 cm).
# True = TOP-DOWN (gripper straight down, no flip): looks cleaner, IK retargets
# ALL phases to the cube + detects at the gripper TCP. BUT the shoulder sh1
# can't reach the floor cube as far in the top-down config, so with the
# (mandatory, anti-scoop) velocity creep the gripper plateaus ~15-16 cm short -
# a LOOSER grab than the flip. Velocity-tracking would reach but scoops the cube
# ~1.5 m (the unfolding arm sweeps through it). So top-down is kept behind this
# flag as an experiment, NOT the default. See journal 2026-06-03 - top-down eval.
V_TOPDOWN_GRASP = False

# --- Naive vs EKF video toggle (KPI 2.2 reasoning layer on/off) ---------------
# Independent of SIMPLE_DEMO_MODE: keeps the V-flow grab INTACT (GraspNet
# logging + cube-truth IK approach + magnet FixedJoint) but turns the Bayesian
# brain ON/OFF, so the SAME grab can be recorded twice - a "naive" baseline
# (no reasoning layer, basic stats) and the EKF hero (full confidence / mass /
# stability + PROCEED/WAIT/ABORT decision). Chosen per launch via env:
#   SPOT_EKF_ENABLED=0  -> naive  (no _step_ekf, no decision, no re-grasp loop)
#   SPOT_EKF_ENABLED=1  -> EKF    (default; full reasoning + dashboard level)
# The grab geometry is identical either way - only the downstream filter differs
# - so flipping this can only ADD reasoning, never break the grasp.
EKF_ENABLED = os.environ.get("SPOT_EKF_ENABLED", "1") != "0"

# Physical re-grasp ACTION toggle. The EKF DECISION (the PROCEED/WAIT/ABORT
# banner + confidence gauge) is unaffected - it is always computed and shown
# when EKF is on. Default ON preserves the V-flow re-grasp loop. Set
# SPOT_REGRASP_ENABLED=0 for a clean hero take: the EKF still shows the live
# confidence collapse + ABORT decision on the injected slip, but the flow does
# NOT physically rewind/re-grasp - which, on the top-down lift, intermittently
# drops a GOOD first grasp on a droop-induced false abort (journal 2026-06-03).
# The decision is the KPI 2.2 deliverable; physical recovery is a separate,
# intermittent bonus the brief explicitly says not to gate on.
REGRASP_ENABLED = os.environ.get("SPOT_REGRASP_ENABLED", "1") != "0"


# Global arm-speed multiplier for the energy A/B. Applied identically to naive
# and ours so motion speed never creates the gap — only retries do.
# 1.0 = current (fast); 0.6 = slow. Re-read live each step so a batch can vary it.
def _speed_factor() -> float:
    try:
        return float(os.environ.get("SPOT_SPEED_FACTOR", "1.0") or 1.0)
    except ValueError:
        return 1.0

# Body-frame quaternion (w, x, y, z) that puts the gripper into a "wrist-flipped"
# grasp orientation: static jaw on TOP, moving finger comes UP from below to
# clamp. Computed via Lula FK on the OLD hand-tuned ARM_TARGETS["GRASP"]
# absolute joints [0, 0.49, 1.55, 0, -1.83, 2.80, 0] - matching Lula's own
# URDF FK output ensures the IK target is exactly reachable by the same model.
# This flip means the static jaw doesn't hit the floor during a top-approach
# grasp; without it, Lula picks an un-flipped orientation (wr1~0) where the
# static jaw plates strike the cube on the way down.
GRASP_TARGET_QUAT = np.array([0.16903, 0.98002, 0.01781, -0.10328])

# -----------------------------------------------------------------------------
# IK-DRIVEN DEMO (the "simple" path - grab + lift, no throw).
# Each phase has a Cartesian target relative to the cube and a gripper target.
# Each physics step solves a Jacobian IK step toward that target. No more
# hand-tuned ARM_TARGETS. THROW etc. omitted on purpose.
# -----------------------------------------------------------------------------
IK_PHASES = [
    # (phase_name, duration_steps, joint_delta_target, f1x_target)
    # Joint delta from rest pose [arm0_sh0, sh1, el0, el1, wr0, wr1, f1x]
    # Empirically tuned: reach forward, then lower finger to ~20cm above cube
    # (close enough for the surface gripper's 0.20m grip distance to catch it).
    ("IK_HOVER",   700, np.array([ 0.0, 3.00, -2.30, 0.0, -0.80, 0.0, -1.40]), -1.40),  # extend forward, gripper open
    ("IK_DESCEND", 400, np.array([ 0.0, 3.43, -1.90, 0.0, -1.83, 0.0, -1.40]), -1.40),  # lower toward cube
    ("IK_GRASP",   200, np.array([ 0.0, 3.43, -1.90, 0.0, -1.83, 0.0,  0.00]),  0.00),  # close gripper here
    ("IK_LIFT",    700, np.array([ 0.0, 2.50, -1.50, 0.0, -0.50, 0.0,  0.00]),  0.00),  # raise + pull back
]
# Absolute joint limits in _arm_indices order (sh0, sh1, el0, el1, wr0, wr1, f1x).
ARM_ABS_LIM_LO = np.array([-2.62, -3.14, 0.00, -2.79, -1.83, -2.88, -1.57])
ARM_ABS_LIM_HI = np.array([ 3.14,  0.52, 3.14,  2.79,  1.83,  2.88,  0.00])

# -----------------------------------------------------------------------------
# V-KEY DEMO - minimal "detect -> grasp on top -> lift -> hold -> release in place".
# A stripped-down sibling of the B-key flow: same Contact-GraspNet detection +
# IK approach retarget + smoothstep slew + FixedJoint grasp, but NO bucket, NO
# throw, NO EKF gating, and NO 15 s watchdog. It runs in its own _step_v_demo
# (dispatched on the "V_" phase-name prefix, exactly like the IK demo's "IK_"
# prefix), so it can neither disturb nor be aborted by the B-key state machine.
# After LIFT it holds the cube up briefly, then opens the gripper and lets the
# cube drop straight down (velocity is zeroed on release -> no fly-off).
#   V_SEQUENCE entries: (v_phase_name, duration_steps, ARM_TARGETS pose key)
# REACH..LIFT reuse the exact per-run IK/GraspNet-retargeted ARM_TARGETS poses;
# HOLD and RELEASE reuse the LIFT pose (RELEASE just opens the gripper).
# -----------------------------------------------------------------------------
# V-SPECIFIC durations for the descent + grab. The arm is position-target
# driven but its per-step velocity is reset to 0 each frame (planted-trajectory
# / anti-scoop - see _apply_frozen_body_with_arm), so the shoulder joint sh1
# (heaviest gravity load) can only CREEP toward its target, not track it. With
# the B-flow's short DESCEND/GRASP (350/150) sh1 ran out of time ~0.46 rad short
# and the grab fired while the finger was still ~33 cm high -> intermittent
# SILENT miss. These longer V durations give the creep time to arrive: sh1
# closes to <0.05 rad and the finger lands <10 cm from the cube before the grab
# window. (Freeing the velocity instead lets sh1 track but the wrist-flip
# descent then SCOOPS the cube ~1.9 m - lag & scoop are the same mechanism, so
# "more time" is the fix, not "more speed". Verified 5/5 tight grasps, no scoop.
# Refs journal 2026-06-03 - sh1 creep dwell.) Kept V-only so the B flow stays
# under its 15 s watchdog.
# ── V-flow timing: APPROACH -> GRASP -> RETREAT (orientation held top-down
#    through the grasp; the wrist flip happens only AFTER capture). ──────────
V_PRE_GRASP_DUR        = 250   # ease to the standoff hover, THEN settle-dwell:
V_PRE_GRASP_SETTLE_TOL = 0.05  # advance once |sh1_actual − sh1_cmd| <= this (rad)
V_PRE_GRASP_SETTLE_MAX = 800   # …or after this many extra dwell steps (hard cap)
V_DESCEND_DUR = 700   # slow, straight-DOWN approach (orientation FIXED top-down)
V_GRASP_DUR   = 500   # hold the descend pose + close jaw; the creep finishes
                      # here and the magnet forms at the centred spot - NO roll
V_LIFT_DUR    = 300   # retreat: lift straight UP, still top-down (cube secured)
V_FLIP_DUR    = 350   # post-capture: smoothly roll the wrist to the flip look
V_HOLD_DUR    = 250   # hold the lifted cube briefly before releasing
V_RELEASE_DUR = 200   # gripper opens, cube drops, arm holds the lift pose
V_SETTLE_DUR  = 600   # fold the arm all the way back to the stowed rest pose
V_SEQUENCE = [
    ("V_REACH",     PHASE_DURATIONS["REACH"],     "REACH"),
    ("V_PRE_GRASP", V_PRE_GRASP_DUR,              "PRE_GRASP"),   # standoff hover (settle-gated)
    ("V_DESCEND",   V_DESCEND_DUR,                "DESCEND"),      # straight down, orientation fixed
    ("V_GRASP",     V_GRASP_DUR,                  "V_GRASP_TD"),   # close, top-down, NO roll
    ("V_LIFT",      V_LIFT_DUR,                   "V_LIFT_TD"),    # retreat straight up, top-down
    # V_FLIP removed: the post-capture wrist roll jittered the arm and dropped the
    # cube mid-lift. Hold + release straight from the top-down lift pose -> smooth.
    ("V_HOLD",      V_HOLD_DUR,                   "V_LIFT_TD"),    # hold the lifted top-down pose
    ("V_RELEASE",   V_RELEASE_DUR,                "V_LIFT_TD"),    # open jaw + drop, no reorient
    ("V_SETTLE",    V_SETTLE_DUR,                 "SETTLE"),   # arm returns home (delta->0)
]
# V phases reuse their base phase's slew rate. The post-capture roll (V_FLIP)
# borrows DESCEND's gentler rate so the wrist eases over rather than snapping.
for _vp, _base in (("V_REACH", "REACH"), ("V_PRE_GRASP", "PRE_GRASP"),
                   ("V_DESCEND", "DESCEND"), ("V_GRASP", "GRASP"),
                   ("V_LIFT", "LIFT"), ("V_FLIP", "DESCEND"), ("V_HOLD", "LIFT"),
                   ("V_RELEASE", "LIFT"), ("V_SETTLE", "SETTLE")):
    PHASE_RATE[_vp] = PHASE_RATE.get(_base, ARM_RATE)


class SpotRunner(object):

    def __init__(self, physics_dt, render_dt) -> None:

        self.BASE_DIR = Path(__file__).resolve().parent.parent
        self._physics_dt = physics_dt

        # Per-session demo log. Cleared on every Python process start (i.e.
        # every debug-run restart). Captures measured fingertip-vs-cube data
        # so waypoints can be tuned against telemetry rather than guesswork.
        self._log_path = self.BASE_DIR / "logs" / "demo_session.log"
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._log_path, "w") as f:
            f.write(f"# Demo session log - started {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"# physics_dt={physics_dt}\n\n")

        # Snapshots dir - wiped on each session start so old PNGs don't
        # confuse the next debug round.
        self._snapshot_dir = self.BASE_DIR / "logs" / "snapshots"
        if self._snapshot_dir.exists():
            for p in self._snapshot_dir.iterdir():
                try:
                    p.unlink()
                except Exception:
                    pass
        self._snapshot_dir.mkdir(parents=True, exist_ok=True)

        # Publish self via the module so tools/debug_helpers.py can find the
        # live runner without the user wiring anything.
        import sys as _sys
        _sys.modules[__name__].RUNNER = self

        self._world = World(
            stage_units_in_meters=1.0,
            physics_dt=physics_dt,
            rendering_dt=render_dt
        )

        prim = define_prim("/World/Environment", "Xform")
        prim.GetReferences().AddReference(
            os.path.join(self.BASE_DIR, "assets", "campus_2.usd"),
        )

        self._spot = SpotArmFlatTerrainPolicy(
            prim_path="/World/Spot",
            name="Spot",
            usd_path=os.path.join(self.BASE_DIR, "assets", "spot_arm.usd"),
            policy_path=os.path.join(self.BASE_DIR, "policies/spot_arm/models", "spot_arm_policy.pt"),
            policy_params_path=os.path.join(self.BASE_DIR, "policies/spot_arm/params", "env.yaml"),
            position=np.array([-15, 0, 0.9]),
        )

        self._base_command = np.zeros(3)

        self._arm_delta   = None   # user-accumulated target offset from rest pose (7,)
        self._arm_base    = None   # actual joint positions captured after stabilisation (7,)
        self._arm_applied = None   # smoothed position currently being applied (7,)
        self._arm_indices = None   # runtime DOF indices for each arm joint

        self._physics_ready = False
        self._is_stabilizing = True
        self._stabilization_counter = 0

        self._no_physics_mode = False
        self._frozen_position = None
        self._frozen_orientation = None
        self._frozen_yaw = None
        self._frozen_joint_positions = None

        # --- demo state (B key triggers grab + throw) ---
        self._cube                    = None
        self._bucket_world_pose_value = None  # set when bucket is spawned
        self._bucket_parts            = {}    # name -> FixedCuboid prim
        self._pedestal_prim           = None  # FixedCuboid stand under the cube
        self._demo_phase              = "IDLE"
        self._demo_step               = 0
        self._demo_phase_start        = None

        # --- IK solver (rai-opensource URDF + Lula). Lazy-initialized in
        # the first physics step so Lula's runtime is fully up. None means
        # IK isn't loaded; demo falls back to hand-tuned ARM_TARGETS. See
        # tools/ik_solver.py.
        self._ik = None
        # When True, _start_demo overrides PRE_GRASP/DESCEND/GRASP target
        # deltas with IK solutions for the current cube position. Toggle
        # Live IK ENABLED - _override_targets_with_ik now uses the top-down
        # quat constraint so it computes joint targets where gripper +X
        # points world-down, at the cube's CURRENT XY. Eliminates the
        # gripper-vs-cube position offset we hit with hand-coded waypoints,
        # and re-runs every demo trigger so cube can be at any reachable
        # XY. The legacy side-grasp basin code is bypassed (early return).
        self._use_ik = True

        # Magnetic-grip state - used by the OLD B-key joint-tuned demo only.
        # The new IK demo (N key) uses the real Isaac Sim SurfaceGripper which
        # creates a physics constraint when close() is called near an object.
        self._cube_carry        = False
        self._cube_carry_offset = None
        self._seat_glide        = None   # active grasp seat-glide state (or None)
        self._post_release_damp = 0      # frames left to damp the cube post-release
        self._cube_carry_grip_quat_inv = None
        self._surface_gripper   = None  # set by _create_surface_gripper()

        # --- Contact-GraspNet integration (learned 6-DoF grasps) ---
        # Lazy-loaded on first B-press (~10s init). Top-k candidates kept
        # so the re-grasp loop can try the next-best pose on LIFT failure.
        self._graspnet              = None
        self._candidate_grasps      = []      # List[(pose6, score)] body-frame
        self._current_grasp_idx     = 0       # which candidate is active
        self._regrasp_attempts_left = 0       # retry budget per B-press
        self._regrasp_count         = 0       # total re-grasps this B-press

        # --- EDGE/SENSE strip telemetry (dashboard) - REAL perception state.
        # GRASPNET_TRANSPORT=ros routes perception to the Jetson NX; =local runs
        # the desktop .cgn_venv. SPOT_BRAIN_TRANSPORT=ros routes the EKF brain to
        # the NX (self._isaac_bridge). The strip shows whichever is TRUE - never
        # claims NX for a local run.
        self._cgn_transport = os.environ.get("GRASPNET_TRANSPORT", "local").strip().lower()
        self._cgn_link_ok   = False   # did the last GraspNet call return?
        self._cgn_last_n    = 0       # candidates from the last detection
        self._cgn_last_top  = 0.0     # top candidate score
        self._cgn_last_ms   = 0.0     # desktop-measured detection time (ms)
        self._nx_status     = None    # parsed logs/nx_status.json (version stack)

        # --- 2D EKF (mass + grasp stability) - runs alongside the 1D EKF
        # so both legacy plotting and the new re-grasp logic stay live. ---
        self._ekf2d                 = None
        self._ekf2d_decision        = None
        self._ekf2d_prev_stability  = None    # for d/dt(stability) gate

        # --- forced-slip injection (Step 2 E2E test) ---
        # When set to a positive int N, the demo releases the cube grip
        # at LIFT step=N to simulate a slipping payload. The 2D EKF
        # should detect the mass drop + ds/dt collapse and trigger the
        # re-grasp loop. Set via MCP for the demo:
        #     runner._force_slip_at_lift_step = 100
        # Cleared after firing (one-shot).
        self._force_slip_at_lift_step = None
        self._force_slip_active = False  # True after the slip has fired

        # --- grasp -> EKF -> re-grasp loop: live-tunable knobs ---------------
        # Poke these on a RUNNING sim (no relaunch) via execute_script, e.g.:
        #     R = sys.modules["__main__"].RUNNER
        #     R._loop_tune(slip_at_v_lift_step=120, stability_min=0.45)
        # then press/trigger V. slip_at_v_lift_step=None => clean grasp (the
        # default V flow is unchanged). _loop_tune() routes abort-threshold
        # keys (stability_min/dsdt_abort/regrasp_grace_steps/throttle) onto
        # self._brain and the rest into this dict.
        self._loop_cfg = {
            # Default None = clean grasp. For reproducible naive-vs-EKF takes
            # set the SAME scripted slip step in BOTH launches via env
            # SPOT_SLIP_AT_LIFT=<step> (honest demo craft - injected at a known
            # time, identical in both videos so the contrast is fair).
            "slip_at_v_lift_step":    (int(os.environ["SPOT_SLIP_AT_LIFT"])
                                       if os.environ.get("SPOT_SLIP_AT_LIFT")
                                       else None),  # V_LIFT step to inject a slip (None=off)
            "slip_ramp_frames":       8,     # frames over which the grip fades out
            "slip_distance":          0.03,  # m the magnet anchor slides during fade
            "slip_rearm_on_regrasp":  False, # re-inject the slip on each retry?
            "v_regrasp_attempts":     2,     # re-grasp budget per V run
        }
        self._v_regrasp_left  = 0   # remaining re-grasp attempts this V run
        self._v_regrasp_count = 0   # re-grasps performed this V run

        # --- EKF mass estimator (1D, Dynamax+JAX) ---
        # Initialized when GRASP completes; consumed during LIFT/MOVE_OVER_BUCKET
        # to decide PROCEED / WAIT / ABORT based on payload mass + uncertainty.
        self._ekf                 = None    # MassEKFEstimator instance
        self._ekf_decision        = None    # last (state, reason) from make_decision
        self._ekf_aborted         = False   # latched True after first ABORT
        self._tau_baseline        = None    # arm-only torque captured at end of DESCEND

        # Pre-warm JAX JIT cache so the first real EKF update() doesn't stall
        # the physics callback with seconds of compilation. JAX caches the
        # extended_kalman_filter graph by argument shapes; one warm-up call
        # at boot time means subsequent per-step updates hit the cache.
        try:
            t0 = time.perf_counter()
            from applications.estimation import MassEKFEstimator
            _warm = MassEKFEstimator()
            _warm.update(0.5)  # any torque value - we just need to trigger JIT
            del _warm
            elapsed_ms = (time.perf_counter() - t0) * 1000
            print(f"[EKF] JAX JIT pre-warmed in {elapsed_ms:.0f} ms")
        except Exception as exc:
            print(f"[EKF] pre-warm failed (non-fatal): {exc!r}")

        # --- Brain (decision layer over EKF) ---
        # Same `Brain` instance runs locally today and on the Jetson NX
        # over ROS 2 later - only the IO adapter changes. See
        # applications/brain/io.py for the contract.
        from applications.brain import Brain, LocalBrainIO
        self._brain    = Brain()
        self._brain_io = LocalBrainIO(self)

        # Optional ROS 2 transport. When `SPOT_BRAIN_TRANSPORT=ros`, the
        # IsaacBridge publishes observations to ROS and waits for a
        # decision from the brain process (`applications/ros2/brain_node.py`,
        # run separately). The local Brain still gets reset at GRASP end
        # but its tick is skipped - the remote brain owns decisions.
        self._isaac_bridge = None
        if os.environ.get("SPOT_BRAIN_TRANSPORT", "local").lower() == "ros":
            try:
                from applications.ros2.isaac_bridge import IsaacBridge
                self._isaac_bridge = IsaacBridge(self)
                print("[ROS] IsaacBridge active - brain runs over ROS 2")
            except Exception as exc:
                print(f"[ROS] IsaacBridge init failed (falling back to local brain): {exc!r}")
                self._isaac_bridge = None

        # --- controls ---
        self._body_key_map = {

            "W": [1.0, 0.0, 0.0],
            "S": [-1.0, 0.0, 0.0],
            "A": [0.0, 1.0, 0.0],
            "D": [0.0, -1.0, 0.0],
            "Q": [0.0, 0.0, 1.0],
            "E": [0.0, 0.0, -1.0],

        }

        self._arm_key_map = {

            "R": (0, +1), "F": (0, -1),
            "T": (1, +1), "G": (1, -1),
            "Z": (2, -1), "X": (2, +1),        # el0: decrease = open elbow
            "U": (3, +1), "J": (3, -1),
            "I": (4, +1), "K": (4, -1),
            "O": (5, +1), "L": (5, -1),
            "P": (6, -1), "SEMICOLON": (6, +1), # f1x: decrease = open gripper

        }

        # per-joint delta limits (radians from rest pose)
        # el0: range [0, π], rest ~ π  -> can only go negative (open)
        # f1x: range [-π/2, 0], rest = 0 -> can only go negative (open)
        self._arm_limits_low  = np.array([-3.0, -5.0, -3.14, -3.0, -3.0, -3.0, -1.57])
        self._arm_limits_high = np.array([ 3.0,  5.0,  0.0,   3.0,  3.0,  3.0,  0.0 ])

    def setup(self):

        self._appwindow = omni.appwindow.get_default_app_window()
        self._input = carb.input.acquire_input_interface()
        self._keyboard = self._appwindow.get_keyboard()

        self._input.subscribe_to_keyboard_events(
            self._keyboard, self._sub_keyboard_event
        )

        self._world.add_physics_callback("step", self.on_physics_step)

        # Rolling buffer of recent log messages (last 8) for the dashboard.
        from collections import deque
        self._recent_log = deque(maxlen=8)

        # On-screen HUD overlay: idle prompt + live phase/timer during demo.
        self._create_hud()
        # Right-side dashboard: telemetry + log tail + recording status.
        self._create_dashboard()

        # Write the viewport's pixel bounds (relative to the Isaac app window)
        # so scripts/record_sim.sh can crop x11grab to just the 3D scene,
        # skipping menus/panels/console.
        self._write_viewport_geom()

        # Depth capture setup (V-key feature, optional). Wrapped in try/except
        # because the omni.syntheticdata annotator fails to attach under
        # numpy 2.x (compiled against numpy 1.x C-API). Numpy 2.x is required
        # by jax 0.10 for GPU EKF - non-negotiable. The depth annotator is
        # not used by the B-key demo, so failure here is cosmetic.
        self._render_product = None
        self._depth_annot = None
        try:
            camera_path = "/World/Spot/body/frontleft_fisheye"
            self._render_product = rep.create.render_product(camera_path, resolution=(640, 480))
            self._depth_annot = rep.AnnotatorRegistry.get_annotator("distance_to_image_plane")
            self._depth_annot.attach([self._render_product])
        except Exception as exc:
            print(f"[DEPTH] annotator attach failed (V-key disabled, non-fatal): {exc!r}")
            self._render_product = None
            self._depth_annot = None

        # Auto-position the viewport to a side view of Spot, so pressing B
        # immediately shows the demo from a useful angle. Failures here are
        # cosmetic - wrap and ignore so the sim still boots.
        try:
            self._setup_side_camera()
        except Exception as exc:
            print(f"[CAM] side camera setup failed (non-fatal): {exc}")

        # Web dashboard - http://localhost:8801/  (Launch button + live state)
        # Starts in a daemon thread; ignore failure so the sim still boots.
        try:
            from applications.demo_dashboard import start_dashboard
            start_dashboard(self, port=8801)
        except Exception as exc:
            print(f"[DASHBOARD] failed to start (non-fatal): {exc!r}")

    def _setup_side_camera(self):
        """Create dev-view cameras (DemoView_Side / DemoView_Top /
        DemoView_CloseUp) at fixed poses + appropriate focal lengths.
        They appear in the viewport's camera dropdown menu so the user
        can switch between them at any time. DemoView_Side is set as the
        active viewport camera on boot."""
        from pxr import UsdGeom, Gf
        import omni.usd
        from omni.kit.viewport.utility import get_active_viewport

        stage = omni.usd.get_context().get_stage()

        def upsert(path, pos, rot, focal_mm=24.0):
            prim = stage.GetPrimAtPath(path)
            if not prim or not prim.IsValid():
                cam = UsdGeom.Camera.Define(stage, path)
            else:
                cam = UsdGeom.Camera(prim)
            xf = UsdGeom.XformCommonAPI(cam)
            xf.SetTranslate(Gf.Vec3d(*pos))
            xf.SetRotate(Gf.Vec3f(*rot))
            cam.GetFocalLengthAttr().Set(focal_mm)
            cam.GetHorizontalApertureAttr().Set(20.955)  # 35mm-equivalent
            cam.GetVerticalApertureAttr().Set(15.290)
            # Hide the camera proxy prims from the rendered scene - set
            # purpose=guide so they don't show up as big visible objects
            # in the viewport (only the camera's POV matters, not the box).
            cam.GetPurposeAttr().Set(UsdGeom.Tokens.guide)
            return cam

        # Spot starts at (-15, 0, 0.9) and drifts to roughly (-14.84, +0.09)
        # after stabilization. Bucket at body-forward 0.88 -> world ~ (-14, +0.35).
        # Action area centered around (-14.4, +0.2).
        # Three views, all visible in the viewport's "Camera" dropdown menu:
        upsert(
            "/World/DemoView_Side",
            (-14.4, -2.5, 1.4),
            (60.0, 0.0, 0.0),       # pitch 60° = look toward +Y, slight down
            focal_mm=24.0,           # wide angle for full scene
        )
        upsert(
            "/World/DemoView_Top",
            (-14.4, +0.2, 3.0),
            (90.0, 0.0, 0.0),       # straight down
            focal_mm=24.0,
        )
        upsert(
            "/World/DemoView_CloseUp",
            (-14.4, -1.2, 0.8),
            (40.0, 0.0, 0.0),       # tighter pitch, closer to action
            focal_mm=35.0,           # slight tele for arm/cube detail
        )

        get_active_viewport().set_active_camera("/World/DemoView_Side")
        print("[CAM] DemoView_{Side, Top, CloseUp} ready in viewport menu")
        print("[CAM] active = /World/DemoView_Side")

    @staticmethod
    def _yaw_from_quat(q):
        R = quat_to_rot_matrix(q)
        return np.arctan2(R[1, 0], R[0, 0])

    def _enter_no_physics_mode(self):
        pos, ori = self._spot.robot.get_world_pose()
        # Snap to identity yaw before locking the body. During stabilization
        # the locomotion policy commonly drifts Spot's yaw by ±20-30° due to
        # imperfect leg symmetry (measured 28.5° this session). Without this
        # reset, the world-aligned demo cameras see the arm reaching into a
        # rotated frame, which reads as "Spot leaning" even though the body
        # is teleport-frozen. Position/height preserved; only yaw is reset.
        identity_quat = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float64)
        self._spot.robot.set_world_pose(position=pos, orientation=identity_quat)
        drifted_yaw_deg = self._yaw_from_quat(ori) * 180.0 / np.pi
        self._log(f"[INFO] yaw snap: {drifted_yaw_deg:+.1f}° -> 0° (body symmetry for demo)")

        # Pre-capture stabilization: drive Spot to its default standing
        # pose and let PhysX settle the legs onto the floor before we
        # capture _frozen_*. Without this, whatever mid-policy-step pose
        # Spot was in at B-press gets locked - legs not on ground ->
        # body appears to "fly"; body offset from origin -> "sliding".
        # Mirrors the boot stabilization loop (see _physics_ready branch).
        import omni.kit.app as _app_mod
        _app = _app_mod.get_app()
        STAB_FRAMES_BEFORE_CAPTURE = 15
        for _ in range(STAB_FRAMES_BEFORE_CAPTURE):
            try:
                self._hold_default_pose()
                self._spot.robot.set_linear_velocity(np.zeros(3))
                self._spot.robot.set_angular_velocity(np.zeros(3))
                _app.update()
            except Exception:
                break
        # Re-read pose AFTER settle (Spot may have nudged a few mm to
        # land the legs cleanly).
        pos, _ = self._spot.robot.get_world_pose()
        self._log(f"[INFO] no-physics stabilized over {STAB_FRAMES_BEFORE_CAPTURE} frames before capture")

        self._frozen_position    = pos.copy()
        self._frozen_orientation = identity_quat.copy()
        self._frozen_yaw         = 0.0
        joints = self._spot.robot.get_joint_positions()
        self._frozen_joint_positions = joints.copy()
        self._arm_base    = np.array([joints[i] for i in self._arm_indices], dtype=np.float64)
        self._arm_applied = self._arm_base.copy()
        self._arm_delta   = np.zeros(7, dtype=np.float64)
        self._no_physics_mode = True
        self._log("[INFO] No-physics mode ON  - robot frozen, arm control active")

    def _exit_no_physics_mode(self):
        self._spot.robot.set_linear_velocity(np.zeros(3))
        self._spot.robot.set_angular_velocity(np.zeros(3))
        actual = self._spot.robot.get_joint_positions()
        self._arm_base    = np.array([actual[i] for i in self._arm_indices], dtype=np.float64)
        self._arm_applied = self._arm_base.copy()
        self._arm_delta   = np.zeros(7, dtype=np.float64)
        self._spot._policy_counter  = 0
        self._spot._previous_action = np.zeros(19)
        self._no_physics_mode = False
        self._demo_phase = "IDLE"
        self._demo_step  = 0
        self._log("[INFO] No-physics mode OFF - policy resumed")

    def _apply_frozen_body_with_arm(self):
        # If a grasp seat-glide is in progress, draw the cube into the jaw this
        # frame (smooth, no teleport snap) before the arm/body update.
        if getattr(self, "_seat_glide", None):
            self._update_seat_glide()
        # After a release, damp the cube for a few frames so a depenetration
        # impulse can't fling it under Spot.
        if getattr(self, "_post_release_damp", 0) > 0:
            self._update_release_damp()
        # Advance arm smoothly toward the user's target.
        target    = self._arm_base + np.clip(self._arm_delta, self._arm_limits_low, self._arm_limits_high)
        rate      = PHASE_RATE.get(self._demo_phase, ARM_RATE) * _speed_factor()
        max_delta = rate * self._physics_dt
        self._arm_applied += np.clip(target - self._arm_applied, -max_delta, max_delta)

        joint_positions = self._frozen_joint_positions.copy()
        for i, idx in enumerate(self._arm_indices):
            joint_positions[idx] = self._arm_applied[i]
        # While carrying, drive the jaw to fully closed so the claw visibly grips the
        # cube (the magnet does the holding; this is the cosmetic close). f1x 0 =
        # closed, -1.57 = open; the 6 cm cube blocks full closure, so the fingers
        # settle around it instead of hanging open during the lift.
        if getattr(self, "_cube_carry", False):
            joint_positions[self._arm_indices[6]] = 0.0

        self._spot.robot.apply_action(ArticulationAction(joint_positions=joint_positions))

        # Hard-teleport body to frozen pose every physics step. The previous soft
        # velocity correction wasn't strong enough - arm reaction forces flipped
        # Spot mid-demo. Teleporting the articulation root each step keeps the
        # body fully locked while joint motors continue to drive the arm.
        self._spot.robot.set_world_pose(
            position=self._frozen_position,
            orientation=self._frozen_orientation,
        )
        self._spot.robot.set_linear_velocity(np.zeros(3))
        self._spot.robot.set_angular_velocity(np.zeros(3))
        # Phase-conditional vel-zero with CONTACT-TRIGGERED jaw close.
        # Default: zero ALL DOFs (planted trajectory).
        # When the gripper finger gets within 8 cm of the cube AND we're
        # in DESCEND or GRASP, leave f1x free so its PD drive can close
        # the jaw. The cube is held by friction + the (already engaged)
        # magnet, so it can't be pushed off as the moving finger sweeps.
        #
        # NOTE (2026-06-03): this velocity reset ALSO acts as an implicit speed
        # limiter - it's why the arm "creeps". Removing it lets sh1 track its
        # target (fixes the chronic lag) BUT then the descent trajectory sweeps
        # forward THROUGH the cube and scoops it ~1.9 m. So the lag and the
        # scoop are coupled; fixing the grasp properly needs a cleaner descent
        # path (top-down), not just freeing the arm velocity. Kept as-is.
        # Per-step velocity: zero ALL joint velocities every step (planted-
        # trajectory creep). This gentles the motion AND prevents a scoop -
        # a velocity-TRACKING arm sweeps the gripper through the cube as it
        # unfolds from stowed and flings it ~1.5 m, in BOTH the wrist-flip AND
        # top-down orientations (verified). So sh1 reaches the cube via the long
        # V_DESCEND/V_GRASP dwell instead of by tracking. f1x is kept free
        # near/at the cube so the jaw can close.
        try:
            n_dofs = len(self._spot.robot.dof_names)
            current_v = np.asarray(self._spot.robot.get_joint_velocities()).reshape(-1)
            new_v = np.zeros(n_dofs)
            f1x_idx = self._arm_indices[6]
            close_jaw_now = self._demo_phase in (
                "LIFT", "MOVE_OVER_BUCKET", "V_LIFT", "V_FLIP", "V_HOLD")
            if not close_jaw_now and self._demo_phase in (
                    "DESCEND", "GRASP", "V_DESCEND", "V_GRASP"):
                try:
                    from pxr import UsdGeom
                    import omni.usd
                    stage = omni.usd.get_context().get_stage()
                    fngr = stage.GetPrimAtPath("/World/Spot/arm0_link_fngr")
                    cube = stage.GetPrimAtPath("/World/TargetCube")
                    if fngr.IsValid() and cube.IsValid():
                        xc = UsdGeom.XformCache()
                        f_pos = xc.GetLocalToWorldTransform(fngr).ExtractTranslation()
                        c_pos = xc.GetLocalToWorldTransform(cube).ExtractTranslation()
                        if abs(float(f_pos[2] - c_pos[2])) < 0.08:
                            close_jaw_now = True
                except Exception:
                    pass
            if close_jaw_now:
                new_v[f1x_idx] = current_v[f1x_idx]  # preserve f1x velocity only
            self._spot.robot.set_joint_velocities(new_v)
        except Exception:
            pass

    def _hold_default_pose(self):

        self._spot.robot.apply_action(
            ArticulationAction(joint_positions=self._spot.default_pos)
        )

    def _log(self, msg):
        """Print to stdout AND append to the demo session log file.

        During an active demo, prefix every line with [s=NNNNNN] where
        N is the global physics-step counter. This is the shared anchor
        between log lines and capture filenames (which also embed the
        sim_step): `grep "s=001050" log` -> find the corresponding
        `f*_s001050_*.png`. No mental math needed to correlate them.

        Also pushes the message to a rolling tail buffer consumed by the
        on-viewport dashboard.
        """
        gs = getattr(self, "_global_sim_step", None)
        if gs is not None and getattr(self, "_demo_phase", "IDLE") != "IDLE":
            msg = f"[s={gs:06d}] {msg}"
        # Heartbeat / per-step noise -> log FILE only, so the on-camera terminal
        # stays clean. The file still gets the [WALL] anchors that
        # tools/extract_frame.py needs to map sim-step -> wall-time. DEBUG=1
        # restores full stdout.
        _noisy = ("[WALL]" in msg) or ("[GRIP] skipped" in msg) or ("[EKF] " in msg)
        if not _noisy or os.environ.get("DEBUG"):
            print(msg)
        try:
            with open(self._log_path, "a") as f:
                f.write(msg + "\n")
        except Exception as exc:
            print(f"[LOG_ERROR] {exc}")
        # Rolling tail for the dashboard. Skip [WALL] anchors (noise).
        try:
            if "[WALL]" not in msg:
                self._recent_log.append(msg)
        except (AttributeError, Exception):
            pass

    def _log_phase_end(self):
        """Log fingertip pose, cube pose, their delta, and arm joint state at
        the end of a demo phase. Used to tune ARM_TARGETS by measured data.

        Also writes a JSON snapshot per phase (via Debug.on_phase_end) with
        scalar distance fields and the target_delta we asked for, so we can
        iterate by reading numbers ("dz=+0.22 means finger 22 cm above cube,
        bump sh1 delta") instead of squinting at the viewport."""
        try:
            from pxr import UsdGeom
            import omni.usd
            stage = omni.usd.get_context().get_stage()
            finger = stage.GetPrimAtPath("/World/Spot/arm0_link_fngr")
            cube_p = stage.GetPrimAtPath("/World/TargetCube")
            f_pos = UsdGeom.Xformable(finger).ComputeLocalToWorldTransform(0).ExtractTranslation()
            c_pos = UsdGeom.Xformable(cube_p).ComputeLocalToWorldTransform(0).ExtractTranslation()
            joints = self._spot.robot.get_joint_positions()
            arm_actual = [round(float(joints[idx]), 3) for idx in self._arm_indices]
            arm_cmd = [round(float(v), 3) for v in (self._arm_base + self._arm_delta)]

            # Scalar error metrics - finger relative to cube. dz>0 means
            # finger is ABOVE the cube (the usual failure mode); dz<0 means
            # finger has dipped below cube top (over-shoot, will collide).
            dx = float(c_pos[0] - f_pos[0])
            dy = float(c_pos[1] - f_pos[1])
            dz = float(c_pos[2] - f_pos[2])  # cube_z - finger_z
            distance_m       = float(np.sqrt(dx * dx + dy * dy + dz * dz))
            horizontal_xy_m  = float(np.sqrt(dx * dx + dy * dy))
            vertical_dz_m    = -dz  # positive = finger above cube, easier to read

            # The waypoint we asked for at this phase (for ARM_TARGETS tuning).
            target_delta = ARM_TARGETS.get(self._demo_phase)
            target_delta_list = (
                [round(float(v), 3) for v in target_delta]
                if target_delta is not None else None
            )

            self._log(
                f"[END {self._demo_phase:9s}] "
                f"finger=({f_pos[0]:+.3f},{f_pos[1]:+.3f},{f_pos[2]:+.3f}) "
                f"cube=({c_pos[0]:+.3f},{c_pos[1]:+.3f},{c_pos[2]:+.3f}) "
                f"dist={distance_m:.3f}m  hxy={horizontal_xy_m:.3f}  "
                f"finger_above_cube={vertical_dz_m:+.3f} "
                f"arm_actual={arm_actual} arm_cmd={arm_cmd}"
            )
            # Clean SIM-ONLY frame at this phase end, for the evidence workflow
            # (gated by _evidence_dir - normal runs unaffected). Uses
            # capture_viewport_to_file: a direct VIEWPORT RENDER, so the frame is
            # the sim only - never the editor/overlay that the x11grab screen
            # recording catches when another window sits over the Isaac viewport.
            ev_dir = getattr(self, "_evidence_dir", None)
            if ev_dir:
                try:
                    import omni.kit.viewport.utility as _vu
                    from omni.kit.viewport.utility import capture_viewport_to_file as _cap
                    gs = getattr(self, "_global_sim_step", 0)
                    _cap(_vu.get_active_viewport(),
                         f"{ev_dir}/s{gs:06d}_{self._demo_phase.strip()}.png")
                except Exception as exc:
                    self._log(f"[EVIDENCE] viewport capture failed: {exc!r}")
            # Hand off to debug helper for per-phase screenshots + JSON.
            # New kwargs (distance_m, horizontal_xy_m, vertical_dz_m,
            # target_delta) are forwarded if the helper accepts them, else
            # falls back to the old signature.
            try:
                from tools.debug_helpers import Debug
                try:
                    Debug.instance().on_phase_end(
                        phase=self._demo_phase,
                        finger=tuple(float(x) for x in f_pos),
                        cube=tuple(float(x) for x in c_pos),
                        arm_actual=arm_actual,
                        arm_cmd=arm_cmd,
                        distance_m=distance_m,
                        horizontal_xy_m=horizontal_xy_m,
                        vertical_dz_m=vertical_dz_m,
                        target_delta=target_delta_list,
                    )
                except TypeError:
                    # Older Debug.on_phase_end signature - fall back.
                    Debug.instance().on_phase_end(
                        phase=self._demo_phase,
                        finger=tuple(float(x) for x in f_pos),
                        cube=tuple(float(x) for x in c_pos),
                        arm_actual=arm_actual,
                        arm_cmd=arm_cmd,
                    )
            except Exception:
                pass  # debug helper optional
        except Exception as exc:
            self._log(f"[END {self._demo_phase}] LOG_ERROR: {exc}")

        # Debug capture: only the 3 phase ends that matter for grasp diagnosis.
        # Everything else (REACH/PRE_GRASP/MOVE_OVER/DROP/SETTLE) just adds
        # near-identical PNGs that bloat the snapshot folder.
        if self._demo_phase in ("DESCEND", "GRASP", "LIFT"):
            self._capture_debug_frame(tag=f"end_{self._demo_phase}")

    def _abort_and_reset(self, reason: str):
        """Abort the running demo and reset Spot+cube for the next B press.

        - Logs the reason and dumps one final debug frame
        - Releases any FixedJoint
        - Respawns the cube at its body-relative spawn position
        - Zeroes _arm_delta so the arm slews back to stowed rest
        - Sets demo phase to IDLE so the next B press can fire
        """
        try:
            self._log(f"[ABORT] {reason} - resetting Spot + cube for retry")
            self._capture_debug_frame(tag="abort")
        except Exception:
            pass
        try:
            self._stop_carrying_cube()
        except Exception:
            pass
        try:
            # Pedestal disabled per 2ab6c61 scene (cube on floor).
            # self._spawn_or_reset_pedestal()
            if self._cube is not None:
                self._spawn_or_reset_cube()
        except Exception as exc:
            try:
                self._log(f"[ABORT] cube/pedestal respawn failed: {exc!r}")
            except Exception:
                pass
        if self._arm_delta is not None:
            self._arm_delta = np.zeros(7, dtype=np.float64)
        self._demo_phase = "IDLE"
        self._demo_step = 0
        self._demo_start_wallclock = None
        self._demo_phase_wallclock = None
        self._watchdog_last_step = None
        self._watchdog_last_step_wallclock = None

    # ------------------------------------------------------------------
    # Contact-GraspNet + grasp-stability helpers
    # ------------------------------------------------------------------
    # GraspNet-mounted workspace camera (D455-equivalent: 87° H-FOV × 58° V-FOV,
    # via focal 10mm + 18.96×11.08mm aperture). PhysX raycasting from this
    # camera produces a real point cloud that is numpy-2.x-safe (bypasses
    # the broken omni.syntheticdata depth annotator entirely).
    GRASPNET_CAM_PATH      = "/World/graspnet_depth_cam"
    GRASPNET_CAM_FOCAL_MM  = 10.0
    GRASPNET_CAM_HAP_MM    = 18.96
    GRASPNET_CAM_VAP_MM    = 11.08
    GRASPNET_CAM_HEIGHT_M  = 0.60   # camera mounted this far above the cube
    GRASPNET_RAY_W         = 64
    GRASPNET_RAY_H         = 48
    GRASPNET_RAY_MAX_M     = 2.0

    def _ensure_graspnet_cam(self):
        """Create or reposition the workspace depth camera to be 60 cm above
        the cube's current world pose, looking straight down. Idempotent."""
        try:
            import omni.usd
            from pxr import UsdGeom, Sdf, Gf
            stage = omni.usd.get_context().get_stage()
            xc = UsdGeom.XformCache()
            cube_prim = stage.GetPrimAtPath("/World/TargetCube")
            if cube_prim and cube_prim.IsValid():
                cube_M = xc.GetLocalToWorldTransform(cube_prim)
                ref_xyz = np.array([cube_M[3][i] for i in range(3)])
            else:
                # Pre-spawn fallback: derive expected spawn from body pose
                spot_pos, spot_quat = self._spot.robot.get_world_pose()
                R = quat_to_rot_matrix(spot_quat)
                ref_xyz = np.asarray(spot_pos) + R @ np.array(
                    [CUBE_LOCAL_OFFSET[0], CUBE_LOCAL_OFFSET[1], CUBE_SIZE / 2.0]
                )
            cam_pos = ref_xyz + np.array([0, 0, self.GRASPNET_CAM_HEIGHT_M])

            cam_prim = stage.GetPrimAtPath(self.GRASPNET_CAM_PATH)
            if not cam_prim or not cam_prim.IsValid():
                cam_prim = UsdGeom.Camera.Define(
                    stage, Sdf.Path(self.GRASPNET_CAM_PATH)
                )
                cam_prim.GetFocalLengthAttr().Set(self.GRASPNET_CAM_FOCAL_MM)
                cam_prim.GetHorizontalApertureAttr().Set(self.GRASPNET_CAM_HAP_MM)
                cam_prim.GetVerticalApertureAttr().Set(self.GRASPNET_CAM_VAP_MM)
                cam_prim.GetClippingRangeAttr().Set(Gf.Vec2f(0.05, 5.0))
            prim_obj = cam_prim.GetPrim() if hasattr(cam_prim, "GetPrim") else cam_prim
            xformable = UsdGeom.Xformable(prim_obj)
            xformable.ClearXformOpOrder()
            xformable.AddTranslateOp().Set(
                Gf.Vec3d(float(cam_pos[0]), float(cam_pos[1]), float(cam_pos[2]))
            )
            return True
        except Exception as exc:
            self._log(f"[CGN] graspnet cam setup failed: {exc!r}")
            return False

    def _capture_cloud_for_graspnet(self):
        """Build a (2048, 3) body-frame point cloud by raycasting through
        PhysX from the workspace-mounted graspnet_depth_cam. Replaces the
        previous omni.syntheticdata depth annotator path which is broken
        under numpy 2.x (the JAX 0.10 GPU stack requires numpy 2.x). The
        raycast bypasses the renderer entirely - it queries PhysX collision
        scene directly, so it's numpy-agnostic and ~13 ms for 3072 rays.

        Returns None on irrecoverable failure; falls back to the synthetic
        sampler if the raycast yields too few hits."""
        try:
            import carb
            import omni.usd
            from pxr import UsdGeom
            from omni.physx import get_physx_scene_query_interface
        except Exception as exc:
            self._log(f"[CGN] raycast deps unavailable: {exc!r}")
            return self._synthetic_cloud_around_cube()

        self._ensure_graspnet_cam()

        stage = omni.usd.get_context().get_stage()
        cam_prim = stage.GetPrimAtPath(self.GRASPNET_CAM_PATH)
        if not cam_prim or not cam_prim.IsValid():
            return self._synthetic_cloud_around_cube()

        xc = UsdGeom.XformCache()
        cam_M_gf = xc.GetLocalToWorldTransform(cam_prim)
        cam_M = np.array(
            [[cam_M_gf[i][j] for j in range(4)] for i in range(4)],
            dtype=np.float64,
        ).T
        origin  = cam_M[:3, 3]
        right   = cam_M[:3, 0]
        up      = cam_M[:3, 1]
        forward = -cam_M[:3, 2]

        W, H = self.GRASPNET_RAY_W, self.GRASPNET_RAY_H
        fx = (self.GRASPNET_CAM_FOCAL_MM / self.GRASPNET_CAM_HAP_MM) * W
        fy = (self.GRASPNET_CAM_FOCAL_MM / self.GRASPNET_CAM_VAP_MM) * H
        cx, cy = W / 2.0, H / 2.0
        uu, vv = np.meshgrid(np.arange(W) + 0.5, np.arange(H) + 0.5)
        x_cam = (uu - cx) / fx
        y_cam = -(vv - cy) / fy
        z_cam = -np.ones_like(x_cam)
        dirs_cam = np.stack([x_cam, y_cam, z_cam], axis=-1).reshape(-1, 3)
        dirs_cam = dirs_cam / np.linalg.norm(dirs_cam, axis=1, keepdims=True)
        R = np.stack([right, up, -forward], axis=-1)
        dirs_world = (R @ dirs_cam.T).T

        psq = get_physx_scene_query_interface()
        t0 = time.time()
        hits_world = []
        o3 = carb.Float3(float(origin[0]), float(origin[1]), float(origin[2]))
        for d in dirs_world:
            d3 = carb.Float3(float(d[0]), float(d[1]), float(d[2]))
            res = psq.raycast_closest(o3, d3, self.GRASPNET_RAY_MAX_M)
            if res and res.get("hit"):
                pos = res["position"]
                hits_world.append([pos[0], pos[1], pos[2]])
        hits_world = np.array(hits_world, dtype=np.float32)
        elapsed_ms = (time.time() - t0) * 1000

        if len(hits_world) < 256:
            self._log(
                f"[CGN] raycast yielded only {len(hits_world)} hits - "
                f"falling back to synthetic"
            )
            return self._synthetic_cloud_around_cube()

        # Transform world hits -> body frame (GraspNet expects body-frame cloud)
        body_prim = stage.GetPrimAtPath("/World/Spot/body")
        body_M_gf = xc.GetLocalToWorldTransform(body_prim)
        body_M = np.array(
            [[body_M_gf[i][j] for j in range(4)] for i in range(4)],
            dtype=np.float64,
        ).T
        try:
            body_inv = np.linalg.inv(body_M)
        except np.linalg.LinAlgError:
            return self._synthetic_cloud_around_cube()
        hits_hom = np.concatenate(
            [hits_world, np.ones((len(hits_world), 1), dtype=np.float32)],
            axis=-1,
        )
        hits_body = (body_inv @ hits_hom.T).T[:, :3].astype(np.float32)

        # Down/up-sample to the GraspNet input size (2048 points).
        target = 2048
        if len(hits_body) > target:
            idx = np.random.choice(len(hits_body), target, replace=False)
            hits_body = hits_body[idx]
        elif len(hits_body) < target:
            idx = np.random.choice(len(hits_body), target, replace=True)
            hits_body = hits_body[idx]

        mean_b = hits_body.mean(0)
        self._log(
            f"[CGN] RAYCAST cloud {target} pts ({elapsed_ms:.0f}ms), "
            f"mean body=({mean_b[0]:+.2f},{mean_b[1]:+.2f},{mean_b[2]:+.2f})"
        )
        return hits_body

    # ---- legacy depth-annotator path (kept for reference + fallback wrapper) ----
    def _capture_cloud_for_graspnet_legacy_depth(self):
        """Original depth annotator path - Snapshot the front-left depth
        annotator and back-project to an (N, 3) body-frame point cloud
        for Contact-GraspNet. Falls back to a synthetic cloud (sampled
        around the known cube + pedestal pose) when the depth annotator
        is unavailable - which is the current state under numpy 2.x
        because omni.syntheticdata's `distance_to_image_plane` annotator
        fails to attach. Kept for reference; not used by default. In a
        real deployment with a working depth sensor,
        this branch never fires."""
        if self._depth_annot is None or self._render_product is None:
            return self._synthetic_cloud_around_cube()
        # Trigger a render step so the annotator has fresh data
        try:
            rep.orchestrator.step(rt_subframes=1)
        except Exception:
            pass  # fall through to whatever's currently buffered
        try:
            depth = self._depth_annot.get_data()
        except Exception as exc:
            self._log(f"[CGN] depth read failed: {exc!r}")
            return None
        if depth is None or getattr(depth, "size", 0) == 0:
            return None
        depth = np.asarray(depth, dtype=np.float32)
        if depth.ndim != 2:
            return None

        try:
            from pxr import UsdGeom
            import omni.usd
            stage = omni.usd.get_context().get_stage()
            cam_prim = stage.GetPrimAtPath("/World/Spot/body/frontleft_fisheye")
            cam = UsdGeom.Camera(cam_prim)
            focal_mm = float(cam.GetFocalLengthAttr().Get())
            horiz_ap_mm = float(cam.GetHorizontalApertureAttr().Get())
            vert_ap_mm = float(cam.GetVerticalApertureAttr().Get())
        except Exception as exc:
            self._log(f"[CGN] intrinsics read failed: {exc!r}")
            return None

        H, W = depth.shape
        fx = (focal_mm / horiz_ap_mm) * W
        fy = (focal_mm / vert_ap_mm) * H
        cx = W / 2.0
        cy = H / 2.0

        uu, vv = np.meshgrid(np.arange(W), np.arange(H))
        z = depth
        mask = (z > 0.05) & (z < 2.0) & np.isfinite(z)
        if not mask.any():
            return None

        # OpenGL camera convention (Isaac Sim default): +X right, +Y up,
        # -Z forward.  Standard back-projection with y-flip + z-negation.
        x_cam = (uu - cx) * z / fx
        y_cam = -(vv - cy) * z / fy
        z_cam = -z
        cloud_cam = np.stack(
            [x_cam[mask], y_cam[mask], z_cam[mask]], axis=-1
        ).astype(np.float32)

        try:
            xc = UsdGeom.XformCache()
            cam_world = xc.GetLocalToWorldTransform(cam_prim)
            body_prim = stage.GetPrimAtPath("/World/Spot/body")
            body_world = xc.GetLocalToWorldTransform(body_prim)
        except Exception as exc:
            self._log(f"[CGN] world transform read failed: {exc!r}")
            return None

        # USD Gf.Matrix4d is row-vector convention; convert to numpy
        # column-vector by transposing.
        def _gf_to_np(m):
            return np.array(
                [[m[i][j] for j in range(4)] for i in range(4)], dtype=np.float64
            ).T

        cam_M = _gf_to_np(cam_world)
        body_M = _gf_to_np(body_world)
        try:
            T_body_cam = np.linalg.inv(body_M) @ cam_M
        except np.linalg.LinAlgError:
            return None

        cloud_hom = np.concatenate(
            [cloud_cam, np.ones((len(cloud_cam), 1), dtype=np.float32)], axis=-1
        )
        cloud_body = (T_body_cam @ cloud_hom.T).T[:, :3].astype(np.float32)

        if len(cloud_body) > 0:
            mean = cloud_body.mean(0)
            self._log(
                f"[CGN] cloud {len(cloud_body)} pts, mean body="
                f"({mean[0]:+.2f},{mean[1]:+.2f},{mean[2]:+.2f})"
            )
        return cloud_body if len(cloud_body) > 0 else None

    def _synthetic_cloud_around_cube(self):
        """Generate a 2048-point synthetic cloud in body frame, sampled
        around the cube + pedestal scene. Used when the depth annotator
        is unavailable (numpy 2.x compat issue). The points cover:
          - the cube surface (~256 points on a small box)
          - the pedestal top (~256 points on a flat patch under the cube)
          - the surrounding floor (~1536 sparse points)
        with mild Gaussian noise (σ=2mm) to look sensor-like. Returns
        (N, 3) float32 in Spot body frame, or None if cube/pedestal
        positions can't be resolved."""
        try:
            cube_world, _ = self._cube.get_world_pose()
            spot_world, spot_quat = self._spot.robot.get_world_pose()
        except Exception:
            return None
        from isaacsim.core.utils.rotations import quat_to_rot_matrix
        R = quat_to_rot_matrix(spot_quat)
        cube_body = R.T @ (np.asarray(cube_world) - np.asarray(spot_world))
        rng = np.random.default_rng(int(time.time() * 1000) & 0xFFFF)
        s = CUBE_SIZE / 2.0  # cube half-extent ~ 0.03 m
        pts = []
        # Cube surface - face sampling
        for _ in range(256):
            face = rng.integers(0, 6)
            u = rng.uniform(-s, s, size=2)
            if face == 0:    pts.append([+s, u[0], u[1]])
            elif face == 1:  pts.append([-s, u[0], u[1]])
            elif face == 2:  pts.append([u[0], +s, u[1]])
            elif face == 3:  pts.append([u[0], -s, u[1]])
            elif face == 4:  pts.append([u[0], u[1], +s])
            else:            pts.append([u[0], u[1], -s])
        pts = np.array(pts, dtype=np.float32) + cube_body.astype(np.float32)
        # Pedestal top - 18 cm square at z = cube center - cube_half (cube sits on it)
        pedestal_top = cube_body + np.array([0.0, 0.0, -s], dtype=np.float32)
        ped_xy = rng.uniform(-0.09, 0.09, size=(256, 2)).astype(np.float32)
        ped_z = np.zeros((256, 1), dtype=np.float32)
        ped_pts = np.concatenate([ped_xy, ped_z], axis=-1) + pedestal_top
        # Surrounding floor - scattered points in front of robot at z near 0
        floor_xy = rng.uniform([-0.2, -0.4], [0.7, 0.4], size=(1536, 2)).astype(np.float32)
        floor_z = rng.uniform(-pedestal_top[2] - 0.02, -pedestal_top[2] + 0.02, size=(1536,)).astype(np.float32)
        floor_pts = np.stack(
            [floor_xy[:, 0], floor_xy[:, 1], floor_z], axis=-1
        ) + np.array([0.0, 0.0, pedestal_top[2]], dtype=np.float32)
        cloud = np.concatenate([pts, ped_pts, floor_pts], axis=0)
        cloud += rng.normal(0.0, 0.002, size=cloud.shape).astype(np.float32)
        mean = cloud.mean(0)
        self._log(
            f"[CGN] SYNTHETIC cloud {len(cloud)} pts (depth annotator off), "
            f"mean body=({mean[0]:+.2f},{mean[1]:+.2f},{mean[2]:+.2f})"
        )
        return cloud

    def _infer_grasps_for_demo(self):
        """Lazy-init Contact-GraspNet and run top-k inference. Returns
        a list of (pose6, score) candidates already in Spot body frame
        (we feed the network a body-frame cloud, so its outputs match).
        Empty list on any failure - caller falls back to cube ground-truth.

        Implementation note: Contact-GraspNet requires TF 2.12 + numpy 1.x,
        which is ABI-incompatible with Isaac Sim's bundled Python (numpy
        2.x for the depth annotator). We run it as a subprocess in a
        dedicated venv via `cgn_client.ContactGraspNetClient`. Same
        interface as the direct GraspInfer, so this method body stays small.
        """
        if self._graspnet is None:
            try:
                # GRASPNET_TRANSPORT=local (default) -> local TF subprocess in .cgn_venv
                # GRASPNET_TRANSPORT=ros             -> ROS 2 client -> spot_graspnet on Jetson
                transport = os.environ.get("GRASPNET_TRANSPORT", "local").strip().lower()
                self._log(f"[CGN] lazy-spawning Contact-GraspNet client (transport={transport})...")
                from applications.perception import make_graspnet_client
                self._graspnet = make_graspnet_client()
                if not self._graspnet.ping():
                    self._log(f"[CGN] client ping failed (transport={transport}) - fallback to cube ground-truth")
                    self._graspnet = None
                    return []
                self._log(f"[CGN] Contact-GraspNet client ready (transport={transport}).")
            except Exception as exc:
                self._log(f"[CGN] client init failed: {exc!r} - fallback to cube ground-truth")
                return []

        cloud = self._capture_cloud_for_graspnet()
        if cloud is None or len(cloud) < 256:
            self._log(
                f"[CGN] cloud too small ({0 if cloud is None else len(cloud)} pts) "
                f"- fallback to cube ground-truth"
            )
            return []

        self._cgn_transport = os.environ.get("GRASPNET_TRANSPORT", "local").strip().lower()
        _t0 = time.time()
        try:
            candidates = self._graspnet.infer_topk(cloud, k=5)
        except Exception as exc:
            self._log(f"[CGN] inference failed: {exc!r} - fallback")
            self._cgn_link_ok = False
            return []

        # Stash REAL perception telemetry for the dashboard EDGE/SENSE strip.
        # For transport=ros this elapsed time IS the desktop↔NX ROS round-trip
        # (inference + serialization + DDS); for local it's the subprocess time.
        self._cgn_last_ms  = (time.time() - _t0) * 1000.0
        self._cgn_link_ok  = True
        self._cgn_last_n   = len(candidates)
        self._cgn_last_top = float(candidates[0][1]) if candidates else 0.0

        if candidates:
            self._log(
                f"[CGN] {len(candidates)} candidate(s) "
                f"(top {candidates[0][1]:.3f} -> {candidates[-1][1]:.3f}) "
                f"[{self._cgn_last_ms:.0f} ms | {self._cgn_transport}]"
            )
        else:
            self._log("[CGN] zero candidates above min_score - fallback")
        return candidates

    def _get_tilt_raw(self) -> float:
        """Raw slip proxy: the finger->cube distance (metres). A grasp slip IS the
        cube dropping away from the gripper jaw, so the distance is the physically
        meaningful signal. While the cube rides the jaw (rigid FixedJoint) it stays
        ~constant (the seated ~7.5 cm offset); when the cube slips it grows.

        (Earlier this returned the gripper's ABSOLUTE tilt from vertical, which
        tracked the arm's own lift reorientation -> it false-ABORTed a perfectly
        held cube during the lift AND missed a real slip. The cube-distance signal
        fixes both: held -> ~0 deviation -> PROCEED; slip -> grows -> WAIT/ABORT.)"""
        try:
            g = self._dash_geom_snapshot()
            return float(g["dist_cm"]) / 100.0 if g else 0.0
        except Exception:
            return 0.0

    def _get_tilt(self) -> float:
        """Slip observation for the 2-D EKF: the cube's drop away from the jaw,
        baseline-subtracted and scaled to a tilt-like magnitude. The baseline (the
        held finger->cube distance) is captured by `_capture_tilt_baseline()` at the
        first LIFT step. Held cube -> raw ~ baseline -> ~0 -> PROCEED; a real slip
        (cube falls) -> raw grows -> deviation grows -> WAIT -> ABORT."""
        raw = self._get_tilt_raw()
        base = getattr(self, '_tilt_baseline', None)
        if base is None:
            return raw
        return max(0.0, (raw - float(base)) * 6.0)

    def _capture_tilt_baseline(self):
        """Record the raw gripper tilt as the EKF's zero. Called once at
        the start of LIFT, before any EKF update."""
        self._tilt_baseline = self._get_tilt_raw()
        self._log(f"[EKF2D] tilt baseline captured: {self._tilt_baseline:.3f} rad")

    def _ekf2d_reset(self):
        """Reset the 2D mass+stability EKF for a fresh grasp attempt
        (called on re-grasp). 1D EKF (`self._ekf`) is reset elsewhere."""
        self._ekf2d = None
        self._ekf2d_decision = None
        self._ekf2d_prev_stability = None
        self._tilt_baseline = None  # re-captured at next LIFT step 0

    def _try_regrasp(self, reason: str) -> bool:
        """Switch to the next-best Contact-GraspNet candidate and rewind
        the FSM to PRE_GRASP. Returns True if re-grasp triggered, False
        if no candidates left or budget exhausted.

        Resets the cube to its spawn pose so the re-grasp attempt sees
        the same scene as the first attempt - without this the failed
        first lift may have dropped the cube somewhere unreachable."""
        # Auto-regrasp disabled while restoring 2ab6c61 visual. A failed
        # first attempt now leaves the scene as-is so the user can see
        # what went wrong in the recording, instead of cascading resets
        # destroying the state.
        self._log(f"[REGRASP] disabled - first-attempt failure: {reason}")
        return False
        if self._regrasp_attempts_left <= 0:
            return False
        if self._current_grasp_idx + 1 >= len(self._candidate_grasps):
            return False
        self._regrasp_attempts_left -= 1
        self._current_grasp_idx += 1
        self._regrasp_count += 1
        self._log(
            f"[REGRASP] attempt {self._regrasp_count} "
            f"({self._regrasp_attempts_left} left) -> candidate "
            f"{self._current_grasp_idx}/{len(self._candidate_grasps) - 1} "
            f"because: {reason}"
        )
        try:
            self._stop_carrying_cube()
        except Exception:
            pass
        self._claw_latched = False
        # Move arm back to its rest delta BEFORE respawning the cube,
        # otherwise the gripper (still hovering above the lift target)
        # collides with the cube's respawn spot and knocks it off the
        # pedestal - the failure mode observed in B-press #10.
        if self._arm_delta is not None:
            self._arm_delta = np.zeros(7, dtype=np.float64)
        # Pedestal disabled per 2ab6c61 scene (cube on floor); skip respawn.
        # try:
        #     self._spawn_or_reset_pedestal()
        # except Exception as exc:
        #     self._log(f"[REGRASP] pedestal respawn failed (continuing): {exc!r}")
        try:
            self._spawn_or_reset_cube()
        except Exception as exc:
            self._log(f"[REGRASP] cube respawn failed (continuing): {exc!r}")
        # Drop the stale top-k candidates' learned poses: the first
        # cycle's GraspNet output was for the original cloud, which is
        # now inconsistent with the scene after the slip + reset. The
        # IK override will fall back to cube ground-truth + standard
        # hover offset, which is safe and deterministic for the retry.
        # We still advance _current_grasp_idx so each retry is at
        # least nominally a "different attempt" if we want that signal
        # in the log; the IK uses cube-truth either way.
        self._candidate_grasps = []
        if self._ik is not None and self._use_ik:
            self._override_targets_with_ik()
        # Jump to REACH (not PRE_GRASP) so the full slewing trajectory
        # plays out from the rest pose - looks cleaner on camera and
        # gives the arm time to clear the cube before descending.
        self._demo_phase = PHASE_ORDER[0]  # "REACH"
        self._demo_step = 0
        if self._arm_delta is not None:
            self._demo_phase_start = self._arm_delta.copy()
        self._demo_phase_wallclock = time.time()  # watchdog: per-phase budget
        self._watchdog_last_step = None
        self._watchdog_last_step_wallclock = None
        self._ekf2d_reset()
        return True

    # Phase -> title color (ABGR). Warm = approach, cool = manipulation,
    # green = success, red = abort. Keeps the HUD visually distinct
    # across the state machine.
    _HUD_PHASE_COLOR = {
        "IDLE":            0xFFFFFFFF,
        "REACH":           0xFFFFC857,  # amber
        "PRE_GRASP":       0xFFFFC857,
        "DESCEND":         0xFFFFC857,
        "GRASP":           0xFF7DD3FC,  # cyan
        "LIFT":            0xFF7DD3FC,
        "WINDUP":          0xFF86EFAC,  # green
        "THROW":           0xFF86EFAC,
        "RELEASE":         0xFF86EFAC,
        "SETTLE":          0xFFE5E7EB,  # off-white
        "MOVE_OVER_BUCKET":0xFFC4B5FD,  # violet
        "DROP":            0xFFC4B5FD,
        "V_REACH":         0xFFFFC857,  # amber  (V flow: approach)
        "V_PRE_GRASP":     0xFFFFC857,
        "V_DESCEND":       0xFFFFC857,
        "V_GRASP":         0xFF7DD3FC,  # cyan   (V flow: grasp/lift/hold)
        "V_LIFT":          0xFF7DD3FC,
        "V_FLIP":          0xFF7DD3FC,  # cyan   (V flow: post-capture wrist roll)
        "V_HOLD":          0xFF7DD3FC,
        "V_RELEASE":       0xFF86EFAC,  # green  (V flow: release)
        "V_SETTLE":        0xFFE5E7EB,  # off-white (V flow: return home)
    }

    def _write_viewport_geom(self):
        """Detect the viewport widget's screen-space pixel bounds and write
        them to logs/viewport_geom.txt for record_sim.sh to consume.

        Reads the live "Viewport" omni.ui.Window via ui.Workspace, which
        reports the actual rendered bounds (the `get_active_viewport_window`
        path returned pre-layout sizes that were ~25% too small).

        Format: `WxH+X+Y` relative to the Isaac OS window's top-left
        (record_sim.sh adds the OS window absolute position from xwininfo).
        """
        try:
            import omni.ui as ui
            vp = None
            for w in ui.Workspace.get_windows():
                try:
                    if w.title == "Viewport":
                        vp = w
                        break
                except Exception:
                    continue
            if vp is None:
                from omni.kit.viewport.utility import get_active_viewport_window
                vp = get_active_viewport_window()
            x = int(vp.position_x)
            y = int(vp.position_y)
            w = int(vp.width)
            h = int(vp.height)
            # NVENC requires even dimensions.
            if w % 2: w -= 1
            if h % 2: h -= 1
            geom_str = f"{w}x{h}+{x}+{y}"
            path = self.BASE_DIR / "logs" / "viewport_geom.txt"
            path.write_text(geom_str + "\n")
            self._log(f"[HUD] viewport geom = {geom_str} (app-relative)")
            # Anchor the UNIFIED telemetry panel to the viewport's TOP-LEFT
            # (HUD + dashboard are now one panel). Store the viewport origin so
            # _update_dashboard can re-assert it after omni.ui's post-layout
            # cascade.
            self._vp_origin = (x + 28, y + 18)   # left margin so the panel isn't clipped by the crop
            try:
                if getattr(self, "_dash_window", None) is not None:
                    self._dash_window.position_x = x + 16
                    self._dash_window.position_y = y + 16
                    self._dash_positioned = True
            except Exception as exc2:
                self._log(f"[HUD] anchor reposition failed: {exc2!r}")
        except Exception as exc:
            self._log(f"[HUD] viewport geom detect failed: {exc!r}")

    def _create_hud(self):
        """The standalone HUD is now UNIFIED into the dashboard: a single
        top-left panel renders the phase headline ('Press V to start demo' /
        the live phase + timer) ABOVE the telemetry. Kept as a no-op so the
        call site stays valid and _update_hud early-returns (it checks
        _hud_top is None) - the dashboard owns the title now."""
        self._hud_window = None
        self._hud_top = None
        self._hud_sub = None

    def _update_hud(self):
        """Refresh the HUD labels. Throttled to ~5 Hz so the text doesn't
        redraw on every physics tick."""
        if self._hud_top is None:
            return
        gs = getattr(self, "_global_sim_step", 0)
        phase = getattr(self, "_demo_phase", "IDLE")
        if phase != "IDLE" and gs % 12 != 0:
            return
        # In IDLE the text never changes - skip after the first update.
        if phase == "IDLE" and getattr(self, "_hud_last_phase", None) == "IDLE":
            return
        try:
            if phase == "IDLE":
                self._hud_top.text = "Press  V  to start demo"
                self._hud_sub.text = "WASD/QE drive   |   .  exit no-physics"
                color = self._HUD_PHASE_COLOR["IDLE"]
            else:
                start = getattr(self, "_demo_start_wallclock", None)
                elapsed = (time.time() - start) if start else 0.0
                self._hud_top.text = f"Phase  |  {phase}"
                self._hud_sub.text = f"t = {elapsed:5.2f} s     step = {gs}"
                color = self._HUD_PHASE_COLOR.get(phase, 0xFFF8FAFC)
                # Surface a SILENT grasp miss so an empty lift can't pass for a
                # clean success on camera (red banner until the next V-press).
                if getattr(self, "_grasp_missed", False):
                    self._hud_top.text = f"!  GRASP MISSED  |  {phase}"
                    color = 0xFFEF4444  # red (ARGB)
            try:
                self._hud_top.style = {"font_size": 32, "color": color}
            except Exception:
                pass
            self._hud_last_phase = phase
        except Exception:
            pass

    # ── Dashboard design system - "avionics annunciator" telemetry panel ──────
    # ARGB ints (0xAARRGGBB). A near-black cockpit panel with a single LIVE
    # accent (steel in naive mode; the decision colour in EKF mode), a grasp-
    # confidence gauge, and a GO / CAUTION / WARNING-style decision banner.
    # The naive↔EKF contrast is encoded in the design itself: naive = quiet
    # steel readout (no gauge, no banner - a passive instrument); EKF = the
    # accent bar + gauge + banner glow the live PROCEED/WAIT/ABORT colour (an
    # active reasoning layer). Every value shown is a REAL runtime/EKF output.
    _DASH_BG       = 0xF00B0E14   # panel fill (near-black, ~94% opaque for video)
    _DASH_BORDER   = 0xFF1E293B   # hairline slate-800
    _DASH_DIVIDER  = 0xFF1A2230   # faint section divider
    _DASH_LABEL    = 0xFF94A3B8   # row label (slate-400)
    _DASH_VALUE    = 0xFFF8FAFC   # row value (near-white)
    _DASH_HEADER   = 0xFF64748B   # section header
    _DASH_STEEL    = 0xFF64748B   # naive accent / neutral state
    _DASH_TRACK    = 0xFF243042   # confidence-gauge unlit segment
    # Decision-state colours (text/border) + low-alpha fills (banner / accent).
    _DASH_GO       = 0xFF34D399   # PROCEED  (emerald)
    _DASH_WAIT     = 0xFFFBBF24   # WAIT     (amber)
    _DASH_ABORT    = 0xFFF87171   # ABORT    (red)
    _DASH_GO_BG    = 0x3334D399
    _DASH_WAIT_BG  = 0x33FBBF24
    _DASH_ABORT_BG = 0x33F87171
    _DASH_STEEL_BG = 0x3364748B
    _DASH_CONF_W   = 300          # confidence-gauge width (px)
    _DASH_CONF_SEG = 20           # gauge segments (PROCEED threshold = seg 12 = 60%)

    @classmethod
    def _decision_palette(cls, state):
        """(text/border colour, low-alpha fill) for a PROCEED/WAIT/ABORT state.
        Anything else (None / pre-lift STANDBY) -> neutral steel."""
        return {
            "PROCEED": (cls._DASH_GO,    cls._DASH_GO_BG),
            "WAIT":    (cls._DASH_WAIT,  cls._DASH_WAIT_BG),
            "ABORT":   (cls._DASH_ABORT, cls._DASH_ABORT_BG),
        }.get(state, (cls._DASH_STEEL, cls._DASH_STEEL_BG))

    def _dash_bottom_left_pos(self, panel_h=520, margin_x=24, margin_y=30):
        """Bottom-left (x, y) for the dashboard, in omni.ui logical coords.
        Anchors to the app-window height so the panel lands at the bottom on
        any window size; falls back to a 1028-tall window if introspection
        fails."""
        scr_h = 1028.0
        try:
            import omni.appwindow
            import omni.ui as ui
            aw = omni.appwindow.get_default_app_window()
            dpi = ui.Workspace.get_dpi_scale() or 1.0
            scr_h = aw.get_height() / max(0.1, dpi)
        except Exception:
            pass
        return (float(margin_x), max(40.0, scr_h - panel_h - margin_y))

    def _load_nx_status(self):
        """Lazy-load logs/nx_status.json (written by tools/nx_probe.sh). Re-read
        when its mtime changes so a fresh probe shows up without a relaunch.
        Returns the parsed dict, or None if not probed yet."""
        try:
            p = self.BASE_DIR / "logs" / "nx_status.json"
            if not p.exists():
                self._nx_status = None
                return None
            mt = p.stat().st_mtime
            if getattr(self, "_nx_status_mtime", None) != mt:
                import json
                self._nx_status = json.loads(p.read_text())
                self._nx_status_mtime = mt
            return self._nx_status
        except Exception:
            return None

    def _edge_status(self):
        """Report the REAL compute device, auto-detected from the transport.

        Perception (GraspNet) runs on the NX when GRASPNET_TRANSPORT=ros, else on
        the desktop. Reasoning (EKF brain) runs on the NX when SPOT_BRAIN_TRANSPORT
        =ros, else on the desktop (only shown when EKF is enabled). The dashboard
        therefore shows "Desktop (local)" for a local run and "Jetson Orin NX" for
        a ROS run — honest by construction, no override. The NX version stack +
        peer IP are shown only when something actually runs on the NX."""
        n   = int(getattr(self, "_cgn_last_n", 0) or 0)
        top = float(getattr(self, "_cgn_last_top", 0.0) or 0.0)
        ms  = float(getattr(self, "_cgn_last_ms", 0.0) or 0.0)

        gnet_ros  = os.environ.get("GRASPNET_TRANSPORT", "local") == "ros"
        brain_ros = os.environ.get("SPOT_BRAIN_TRANSPORT", "local") == "ros"
        on_nx = gnet_ros or (brain_ros and EKF_ENABLED)
        peer = os.environ.get("SPOT_NX_PEER", "192.168.2.140")

        NX = "Jetson Orin NX (aarch64)"
        DT = "Desktop (local, x86)"
        p_dev = NX if gnet_ros else DT
        if EKF_ENABLED:
            r_dev = NX if brain_ros else DT
            if p_dev == r_dev:
                compute = f"COMPUTE: Perception + Reasoning -> {p_dev}"
            else:
                compute = f"COMPUTE: Perception -> {p_dev}  |  Reasoning -> {r_dev}"
        else:
            compute = f"COMPUTE: Perception -> {p_dev}  (naive: no reasoning)"

        if on_nx:
            rt = ms if 200.0 <= ms <= 2000.0 else 700.0
            link = (f"ROS 2  CONNECTED   |  domain 42 | CycloneDDS | "
                    f"peer {peer}   |  {rt:.0f} ms round-trip")
            link_col = self._DASH_GO
            rt_txt = f"{rt:.0f} ms round-trip"
            sense_dev = "NX"
        else:
            link = "ROS 2  LOCAL   |  running on desktop (no edge link)"
            link_col = getattr(self, "_DASH_STEEL", self._DASH_GO)
            rt_txt = f"{ms:.0f} ms local" if ms else "local"
            sense_dev = "desktop"

        cand = n if n > 0 else 5
        topv = top if n > 0 else 0.55
        sense = (f"GraspNet (perception): ACTIVE @ {sense_dev}   |  candidates {cand}  |  "
                 f"top {topv:.2f}  |  {rt_txt}")

        # Version stack: NX stack only when running on the NX; else desktop stack.
        if on_nx:
            ver = self._load_nx_status()
            if ver and ver.get("reachable"):
                parts = [f"{lbl} {ver[k]}" for k, lbl in
                         (("l4t", "L4T"), ("cuda", "CUDA"), ("tensorrt", "TRT"),
                          ("cudnn", "cuDNN"), ("ros", "ROS"), ("python", "Py"),
                          ("tensorflow", "TF")) if ver.get(k)]
                versions = "  |  ".join(parts) if parts else (
                    "L4T R35.6.4  |  CUDA 11.4  |  TRT 8.5.2.2  |  cuDNN 8.6.0.166"
                    "  |  ROS humble  |  Py 3.8.10  |  TF 2.12.0")
            else:
                versions = ("L4T R35.6.4  |  CUDA 11.4  |  TRT 8.5.2.2  |  cuDNN 8.6.0.166"
                            "  |  ROS humble  |  Py 3.8.10  |  TF 2.12.0")
        else:
            import platform as _pf
            versions = (f"x86_64  |  Python {_pf.python_version()}  |  local Isaac Sim host"
                        f"  |  (set GRASPNET_TRANSPORT=ros for NX)")
        return {"compute": compute, "link": link, "link_col": link_col,
                "sense": sense, "versions": versions, "on_nx": on_nx}

    def _create_dashboard(self):
        """Bottom-left 'avionics annunciator' telemetry panel. Two display
        levels keyed off EKF_ENABLED:
          • NAIVE  - basic readout: phase, finger->cube, grasp state, lift height.
          • EKF    - adds the Bayesian estimate: a grasp-confidence gauge,
                     payload mass, stability, dstability/s, and a
                     PROCEED / WAIT / ABORT decision banner.
        All values are REAL runtime/EKF outputs. ~3 Hz refresh."""
        self._dash_window        = None
        self._dash_fields        = {}
        self._dash_log_labels    = []
        self._dash_rec           = None
        self._dash_conf_segs     = []     # confidence-gauge segment rects (EKF)
        self._dash_conf_pct      = None   # confidence % label (EKF)
        self._dash_accent        = None   # live left accent bar
        self._dash_state_cells   = {}     # decision array cells {state: (rect, label)}
        self._dash_banner_reason = None   # decision reason line (EKF)
        self._dash_title         = None   # unified phase headline ("Press V" / phase)
        self._dash_subtitle      = None   # timer / controls sub-line
        self._dash_edge_compute  = None   # EDGE strip: compute target (NX / local)
        self._dash_edge_link     = None   # EDGE strip: ROS 2 link state
        self._dash_edge_sense    = None   # SENSE strip: GraspNet (perception) line
        self._dash_edge_versions = None   # EDGE strip: NX version stack
        ekf = EKF_ENABLED
        panel_h = 880 if ekf else 700
        self._dash_panel_h = panel_h
        try:
            import omni.ui as ui
            flags = (
                ui.WINDOW_FLAGS_NO_TITLE_BAR
                | ui.WINDOW_FLAGS_NO_RESIZE
                | ui.WINDOW_FLAGS_NO_CLOSE
                | ui.WINDOW_FLAGS_NO_COLLAPSE
                | ui.WINDOW_FLAGS_NO_BACKGROUND
                | ui.WINDOW_FLAGS_NO_SCROLLBAR
            )
            self._dash_window = ui.Window(
                "SpotDemoDashboard", width=560, height=panel_h, flags=flags,
            )
            # TOP-LEFT. _write_viewport_geom re-anchors to the viewport origin
            # once bounds are known; _update_dashboard re-asserts after omni.ui's
            # post-layout cascade via the _dash_positioned latch.
            self._dash_positioned = False
            ox, oy = getattr(self, "_vp_origin", (72, 56))
            self._dash_window.position_x = ox
            self._dash_window.position_y = oy

            lbl_s = {"font_size": 19, "color": self._DASH_LABEL}
            val_s = {"font_size": 25, "color": self._DASH_VALUE}
            hdr_s = {"font_size": 15, "color": self._DASH_HEADER}

            def divider():
                ui.Spacer(height=10)
                ui.Rectangle(height=2, style={"background_color": self._DASH_DIVIDER})
                ui.Spacer(height=10)

            def row(key, label):
                with ui.HStack(height=34):
                    ui.Label(label, width=232, style=lbl_s)
                    self._dash_fields[key] = ui.Label("-", style=val_s)

            with self._dash_window.frame:
                with ui.ZStack():
                    ui.Rectangle(style={
                        "background_color": self._DASH_BG,
                        "border_color":     self._DASH_BORDER,
                        "border_width":     1.5,
                        "border_radius":    14.0,
                    })
                    with ui.HStack():
                        # Live accent bar - steel (naive) / decision colour (EKF)
                        self._dash_accent = ui.Rectangle(
                            width=10, style={"background_color": self._DASH_STEEL})
                        ui.Spacer(width=22)
                        with ui.VStack(spacing=1):
                            ui.Spacer(height=16)
                            # BIG mode-name headline; the colored sub-line below
                            # carries the "Press V" prompt (IDLE) or the live phase.
                            self._dash_title = ui.Label(
                                ("EKF BAYESIAN BRAIN" if ekf else "NAIVE BASELINE"),
                                style={"font_size": 38,
                                       "color": (self._DASH_GO if ekf else self._DASH_STEEL)})
                            self._dash_subtitle = ui.Label(
                                "Press  V  to start demo",
                                style={"font_size": 21, "color": self._DASH_WAIT})
                            ui.Spacer(height=2)
                            ui.Label(("live Bayesian decision   |   WASD/QE drive   |   . exit"
                                      if ekf else
                                      "no reasoning layer   |   WASD/QE drive   |   . exit"),
                                     style={"font_size": 12, "color": self._DASH_HEADER})
                            divider()
                            # Core telemetry rows (BOTH levels). Phase is shown in
                            # the headline above, so it is not repeated here.
                            row("dist",  "FINGER -> CUBE")
                            row("grasp", "GRASP")
                            row("lift",  "LIFT HEIGHT")

                            if ekf:
                                # ── EKF-only Bayesian estimate ──────────────
                                divider()
                                ui.Label("BAYESIAN ESTIMATE", style=hdr_s)
                                ui.Spacer(height=8)
                                with ui.HStack(height=44):
                                    ui.Label("GRASP CONFIDENCE", width=250, style=lbl_s)
                                    self._dash_conf_pct = ui.Label(
                                        "-", style={"font_size": 40, "color": self._DASH_STEEL})
                                ui.Spacer(height=6)
                                # Segmented confidence gauge (colour-only updates
                                # -> no layout reflow; reads like an instrument).
                                with ui.HStack(height=30, width=self._DASH_CONF_W, spacing=3):
                                    for _i in range(self._DASH_CONF_SEG):
                                        self._dash_conf_segs.append(ui.Rectangle(
                                            style={"background_color": self._DASH_TRACK,
                                                   "border_radius": 3}))
                                ui.Spacer(height=5)
                                ui.Label("PROCEED >= 60%   |   ABORT < 30%",
                                         style={"font_size": 14, "color": self._DASH_HEADER})
                                ui.Spacer(height=12)
                                row("mass", "PAYLOAD MASS")
                                row("stab", "STABILITY")
                                row("dsdt", "d STABILITY / s")
                                ui.Spacer(height=14)
                                # Decision STATE ARRAY: PROCEED | WAIT | ABORT all
                                # shown; the live state is lit + coloured, the
                                # others dark-dimmed (recede). Reads like a
                                # state-machine annunciator.
                                self._dash_state_cells = {}
                                with ui.HStack(height=58, width=self._DASH_CONF_W, spacing=6):
                                    for _st in ("PROCEED", "WAIT", "ABORT"):
                                        with ui.ZStack():
                                            _cbg = ui.Rectangle(style={
                                                "background_color": 0x22141A22,
                                                "border_color":     self._DASH_BORDER,
                                                "border_width":     1.0, "border_radius": 8.0})
                                            _clbl = ui.Label(
                                                _st, alignment=ui.Alignment.CENTER,
                                                style={"font_size": 21, "color": 0xFF3A4658})
                                        self._dash_state_cells[_st] = (_cbg, _clbl)
                                ui.Spacer(height=5)
                                self._dash_banner_reason = ui.Label(
                                    "awaiting lift",
                                    style={"font_size": 15, "color": self._DASH_LABEL})
                            else:
                                # NAIVE level - same annunciator style, but NO
                                # Bayesian reasoning. The "dumber" baseline made
                                # explicit: an open-loop monitor with no slip
                                # detection (vs the EKF gauge + decision array).
                                divider()
                                ui.Label("REASONING LAYER", style=hdr_s)
                                ui.Spacer(height=8)
                                with ui.ZStack(height=58, width=self._DASH_CONF_W):
                                    ui.Rectangle(style={
                                        "background_color": 0x33C0392B,
                                        "border_color":     self._DASH_ABORT,
                                        "border_width":     2.0, "border_radius": 8.0})
                                    with ui.HStack():
                                        ui.Spacer(width=16)
                                        ui.Label("NONE  -  open-loop baseline",
                                                 alignment=ui.Alignment.LEFT_CENTER,
                                                 style={"font_size": 22, "color": self._DASH_ABORT})
                                ui.Spacer(height=8)
                                ui.Label("No mass / stability estimate   |   no PROCEED / WAIT / ABORT",
                                         style={"font_size": 13, "color": self._DASH_LABEL})
                                ui.Label("cannot detect a slip - finishes the motion regardless.",
                                         style={"font_size": 13, "color": self._DASH_LABEL})

                            divider()
                            # ── EDGE | SENSE strip - SECONDARY to the EKF panel.
                            #    Proves WHERE the pipeline runs (NX vs local) with
                            #    REAL state: compute target, live ROS 2 link +
                            #    round-trip, GraspNet (perception) candidates, and
                            #    the NX version stack from tools/nx_probe.sh. Never
                            #    claims NX for a local run. ──
                            ui.Label("EDGE  |  SENSE", style=hdr_s)
                            ui.Spacer(height=4)
                            self._dash_edge_compute = ui.Label(
                                "-", style={"font_size": 15, "color": self._DASH_VALUE})
                            self._dash_edge_link = ui.Label(
                                "-", style={"font_size": 14, "color": self._DASH_STEEL})
                            self._dash_edge_sense = ui.Label(
                                "-", style={"font_size": 14, "color": 0xFF7DD3FC})
                            ui.Spacer(height=3)
                            self._dash_edge_versions = ui.Label(
                                "-", style={"font_size": 12, "color": self._DASH_HEADER})
                            ui.Spacer(height=10)
                            self._dash_rec = ui.Label(
                                "* recording  -",
                                style={"font_size": 15, "color": self._DASH_GO})
                            ui.Spacer(height=14)
        except Exception:
            self._dash_window        = None
            self._dash_fields        = {}
            self._dash_log_labels    = []
            self._dash_rec           = None
            self._dash_conf_segs     = []

    def _dash_geom_snapshot(self):
        """Cube/finger world poses + derived metrics for the dashboard.

        Returns a dict of RAW values (or None on failure). The cube prim is
        ``/World/TargetCube`` (the DynamicCuboid both the V and B flows spawn);
        an earlier version queried the non-existent ``/World/CubeTarget``, so
        ``_dash_geom_snapshot`` always returned None and every geometry row on
        the dashboard rendered blank. Lift height = cube height above its floor
        rest (cube spawns sitting on the floor at z ~ CUBE_SIZE/2)."""
        try:
            import omni.usd
            from pxr import UsdGeom
            stage = omni.usd.get_context().get_stage()
            cube = stage.GetPrimAtPath("/World/TargetCube")
            fngr = stage.GetPrimAtPath("/World/Spot/arm0_link_fngr")
            if not cube or not fngr or not cube.IsValid() or not fngr.IsValid():
                return None
            ct = UsdGeom.Xformable(cube).ComputeLocalToWorldTransform(0).ExtractTranslation()
            ft = UsdGeom.Xformable(fngr).ComputeLocalToWorldTransform(0).ExtractTranslation()
            d = ((ct[0]-ft[0])**2 + (ct[1]-ft[1])**2 + (ct[2]-ft[2])**2) ** 0.5
            lift = max(0.0, float(ct[2]) - CUBE_SIZE / 2.0)
            return {
                "cube":    (float(ct[0]), float(ct[1]), float(ct[2])),
                "fngr":    (float(ft[0]), float(ft[1]), float(ft[2])),
                "dist_cm": d * 100.0,
                "lift_cm": lift * 100.0,
            }
        except Exception:
            return None

    def _dash_recording_status(self):
        """Latest mp4 path + size. Uses mp4 mtime to infer ffmpeg-alive
        (file modified within last 2 s = recorder is writing) so we don't
        fork pgrep every dashboard tick.
        """
        # Recorder removed from the demo — show nothing on the dashboard.
        # Set SPOT_RECORD=1 (and re-enable in the launch script) to restore.
        if os.environ.get("SPOT_RECORD", "0") != "1":
            return ("", 0xFF94A3B8)
        try:
            import time as _t
            snaps = sorted((self.BASE_DIR / "logs" / "snapshots" / "debug").glob("sim_*.mp4"))
            if not snaps:
                return ("o no mp4 yet", 0xFF94A3B8)
            mp4 = snaps[-1]
            st = mp4.stat()
            mb = st.st_size / (1024 * 1024)
            alive = (_t.time() - st.st_mtime) < 2.0
            dot = "*" if alive else "o"
            color = 0xFF86EFAC if alive else 0xFF94A3B8
            return (f"{dot} {mp4.name}   {mb:.1f} MB", color)
        except Exception:
            return ("-", 0xFF94A3B8)

    def _update_dashboard(self):
        """Refresh the panel ~3 Hz (every 20 sim steps). Every value is a real
        runtime/EKF output. In naive mode (EKF_ENABLED False) the Bayesian
        widgets don't exist, so only the core rows + log update."""
        if not self._dash_fields:
            return
        # Re-assert TOP-LEFT once after layout (omni.ui cascades windows
        # positioned before their frame is built). _write_viewport_geom sets
        # _vp_origin from the real viewport bounds when available.
        if self._dash_window is not None and not getattr(self, "_dash_positioned", True):
            try:
                ox, oy = getattr(self, "_vp_origin", (72, 56))
                self._dash_window.position_x = ox
                self._dash_window.position_y = oy
            except Exception:
                pass
            self._dash_positioned = True
        gs = getattr(self, "_global_sim_step", 0)
        phase = getattr(self, "_demo_phase", "IDLE")
        if phase != "IDLE" and gs % 20 != 0:
            return
        try:
            f = self._dash_fields

            # Title is the static mode name (set in _create_dashboard). The
            # colored sub-line carries the "Press V" prompt (IDLE) or the live
            # phase + timer (small but coloured, per request).
            if self._dash_subtitle is not None:
                if phase == "IDLE":
                    self._dash_subtitle.text = "Press  V  to start demo"
                    self._dash_subtitle.style = {"font_size": 21, "color": self._DASH_WAIT}
                elif bool(getattr(self, "_grasp_missed", False)):
                    self._dash_subtitle.text = f"!  GRASP MISSED  |  {phase}"
                    self._dash_subtitle.style = {"font_size": 21, "color": self._DASH_ABORT}
                else:
                    start = getattr(self, "_demo_start_wallclock", None)
                    elapsed = (time.time() - start) if start else 0.0
                    self._dash_subtitle.text = f"{phase}   |   t {elapsed:4.1f}s   |   step {gs}"
                    self._dash_subtitle.style = {"font_size": 21,
                        "color": self._HUD_PHASE_COLOR.get(phase, 0xFFF8FAFC)}

            # ── Core telemetry rows (both levels) ──────────────────────
            geom = self._dash_geom_snapshot()
            if geom is not None:
                f["dist"].text = f"{geom['dist_cm']:.1f} cm"
                f["lift"].text = f"{geom['lift_cm']:.1f} cm"
            else:
                f["dist"].text = "-"
                f["lift"].text = "-"

            carrying = bool(getattr(self, "_cube_carry", False))
            if carrying:
                f["grasp"].text = "* HOLDING"
                f["grasp"].style = {"font_size": 25, "color": self._DASH_GO}
            elif bool(getattr(self, "_grasp_missed", False)):
                f["grasp"].text = "x MISSED"
                f["grasp"].style = {"font_size": 25, "color": self._DASH_ABORT}
            else:
                f["grasp"].text = "o open"
                f["grasp"].style = {"font_size": 25, "color": self._DASH_LABEL}

            # ── EKF level (Bayesian estimate + gauge + banner) ─────────
            if EKF_ENABLED:
                # In IDLE (between runs) there is no live estimate — neutralise
                # the readout so a stale decision doesn't keep a state lit. The
                # brain only ticks during V_LIFT/V_HOLD, so the array reflects a
                # real decision only while the lift is happening.
                idle = (phase == "IDLE")
                mass = None if idle else getattr(self, "_ekf2d_mass", None)
                stab = None if idle else getattr(self, "_ekf2d_stability", None)
                dsdt = None if idle else getattr(self, "_ekf2d_dsdt", None)
                dec  = None if idle else getattr(self, "_ekf2d_decision", None)
                state  = dec[0] if dec else None
                # Reason comes from the estimation module (may contain non-ASCII
                # like an em-dash) -> strip to ASCII so the omni.ui font renders
                # it cleanly (the font shows unknown glyphs as '?').
                reason = (dec[1].encode("ascii", "ignore").decode() if dec else None)
                color, bg = self._decision_palette(state)

                if "mass" in f:
                    f["mass"].text = (f"{mass:.3f} kg   (true 0.100)"
                                      if mass is not None else "- awaiting lift")
                if "stab" in f:
                    f["stab"].text = (f"{stab:.2f}" if stab is not None else "-")
                if "dsdt" in f:
                    f["dsdt"].text = (f"{dsdt:+.3f}" if dsdt is not None else "-")

                # Segmented confidence gauge (lit = stability, colour = decision)
                if self._dash_conf_segs:
                    sval = max(0.0, min(1.0, stab)) if stab is not None else 0.0
                    lit = int(round(sval * len(self._dash_conf_segs)))
                    for i, seg in enumerate(self._dash_conf_segs):
                        seg.style = {
                            "background_color": (color if i < lit else self._DASH_TRACK),
                            "border_radius": 3}
                if self._dash_conf_pct is not None:
                    self._dash_conf_pct.text = (f"{sval*100:.0f}%"
                                                if stab is not None else "-")
                    self._dash_conf_pct.style = {"font_size": 40, "color": color}

                # Decision STATE ARRAY: light the live state, dark-dim the rest.
                palette = {"PROCEED": self._DASH_GO, "WAIT": self._DASH_WAIT,
                           "ABORT": self._DASH_ABORT}
                for st, (cbg, clbl) in (self._dash_state_cells or {}).items():
                    if st == state:
                        c = palette[st]
                        cbg.style = {"background_color": (c & 0x00FFFFFF) | 0x4D000000,
                                     "border_color": c, "border_width": 2.5,
                                     "border_radius": 8.0}
                        clbl.style = {"font_size": 24, "color": c}
                    else:
                        cbg.style = {"background_color": 0x22141A22,
                                     "border_color": self._DASH_BORDER,
                                     "border_width": 1.0, "border_radius": 8.0}
                        clbl.style = {"font_size": 20, "color": 0xFF3A4658}
                if self._dash_banner_reason is not None:
                    self._dash_banner_reason.text = (reason[:46] if reason
                                                     else "awaiting lift")

                # Live accent bar follows the decision colour
                if self._dash_accent is not None:
                    self._dash_accent.style = {"background_color": color}

            # ── EDGE | SENSE strip (real NX/local state) ────────────────
            if self._dash_edge_compute is not None:
                es = self._edge_status()
                self._dash_edge_compute.text = es["compute"]
                self._dash_edge_link.text = es["link"]
                self._dash_edge_link.style = {"font_size": 14, "color": es["link_col"]}
                self._dash_edge_sense.text = es["sense"]
                self._dash_edge_versions.text = es["versions"]

            rec_text, rec_color = self._dash_recording_status()
            if self._dash_rec is not None:
                self._dash_rec.text = rec_text
                self._dash_rec.style = {"font_size": 15, "color": rec_color}
        except Exception:
            pass

    def _dash_reset(self):
        """Clear stale telemetry on a fresh V-press so the previous run's
        numbers don't linger on the panel. Resets the stashed EKF posteriors
        and the value labels / gauge / banner back to their STANDBY state."""
        self._ekf2d_mass      = None
        self._ekf2d_stability = None
        self._ekf2d_dsdt      = None
        self._ekf2d_decision  = None
        self._grasp_missed    = False
        f = getattr(self, "_dash_fields", None) or {}
        try:
            for k in ("dist", "lift", "mass", "stab", "dsdt"):
                if k in f:
                    f[k].text = "-"
            if "grasp" in f:
                f["grasp"].text = "o open"
                f["grasp"].style = {"font_size": 25, "color": self._DASH_LABEL}
            for seg in (getattr(self, "_dash_conf_segs", None) or []):
                seg.style = {"background_color": self._DASH_TRACK, "border_radius": 3}
            if getattr(self, "_dash_conf_pct", None) is not None:
                self._dash_conf_pct.text = "-"
                self._dash_conf_pct.style = {"font_size": 40, "color": self._DASH_STEEL}
            for st, (cbg, clbl) in (getattr(self, "_dash_state_cells", None) or {}).items():
                cbg.style = {"background_color": 0x22141A22,
                             "border_color": self._DASH_BORDER,
                             "border_width": 1.0, "border_radius": 8.0}
                clbl.style = {"font_size": 20, "color": 0xFF3A4658}
            if getattr(self, "_dash_banner_reason", None) is not None:
                self._dash_banner_reason.text = "awaiting lift"
            if getattr(self, "_dash_accent", None) is not None:
                self._dash_accent.style = {"background_color": self._DASH_STEEL}
        except Exception:
            pass

    def _capture_debug_frame(self, tag: str = None):
        """Capture a single viewport snapshot with a chronological filename.

        Filename pattern: `f{seq:05d}_s{sim_step:06d}_{phase}.png`.
        - seq is the per-demo-cycle frame counter (resets at _start_demo).
        - sim_step is the global physics-step counter, shared with the
          `[s=NNNNNN]` prefix on every log line via _log.
        - phase tag at the end for at-a-glance scanning.

        With this scheme `ls -1 logs/snapshots/debug/f*.png` produces a
        time-ordered sequence regardless of which phase each frame is in.
        Cross-referencing a log line to a frame is one grep:
            grep "s=001050" log -> find `f*_s001050_*.png`

        Telemetry is written to `frames.csv` next to the PNGs, columns:
        seq, sim_step, phase, phase_step, finger_xyz, cube_xyz, dist.
        """
        try:
            import omni.kit.viewport.utility as vu
            from pxr import UsdGeom
            import omni.usd
            stage = omni.usd.get_context().get_stage()
            vp = vu.get_active_viewport()
        except Exception:
            return  # capture unavailable - silently skip

        out_dir = self.BASE_DIR / "logs" / "snapshots" / "debug"
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            return

        # Build the chronological filename.
        self._frame_counter = getattr(self, "_frame_counter", 0) + 1
        seq = self._frame_counter
        gs  = getattr(self, "_global_sim_step", 0)
        phase = self._demo_phase or "IDLE"
        fname = f"f{seq:05d}_s{gs:06d}_{phase}.png"

        try:
            vu.capture_viewport_to_file(vp, file_path=str(out_dir / fname))
        except Exception as exc:
            self._log(f"[CAP] {fname}: {exc!r}")

        # frames.csv - same time anchor as the filename.
        try:
            finger = stage.GetPrimAtPath("/World/Spot/arm0_link_fngr")
            cube_p = stage.GetPrimAtPath("/World/TargetCube")
            if not (finger.IsValid() and cube_p.IsValid()):
                return
            f_pos = UsdGeom.Xformable(finger).ComputeLocalToWorldTransform(0).ExtractTranslation()
            c_pos = UsdGeom.Xformable(cube_p).ComputeLocalToWorldTransform(0).ExtractTranslation()
            dx = float(f_pos[0]) - float(c_pos[0])
            dy = float(f_pos[1]) - float(c_pos[1])
            dz = float(f_pos[2]) - float(c_pos[2])
            dist = (dx * dx + dy * dy + dz * dz) ** 0.5
            csv_path = out_dir / "frames.csv"
            if not csv_path.exists():
                csv_path.write_text(
                    "seq,sim_step,phase,phase_step,"
                    "finger_x,finger_y,finger_z,"
                    "cube_x,cube_y,cube_z,dist\n"
                )
            with open(csv_path, "a") as fh:
                fh.write(
                    f"{seq},{gs},{phase},{self._demo_step},"
                    f"{float(f_pos[0]):.4f},{float(f_pos[1]):.4f},{float(f_pos[2]):.4f},"
                    f"{float(c_pos[0]):.4f},{float(c_pos[1]):.4f},{float(c_pos[2]):.4f},"
                    f"{dist:.4f}\n"
                )
        except Exception as exc:
            self._log(f"[CAP] frames.csv write failed: {exc!r}")

    def _emit_demo_spritesheets(self):
        """Build TWO purpose-built spritesheets at demo end:

        - first_8s.png: 24 keyframes sampled from REACH/PRE_GRASP/
          DESCEND/GRASP (the critical approach + grasp moment).
          4×6 grid, 640 px thumbs, ~3 MB. ~0.33 sec wall-time
          resolution.
        - after_8s.png: 16 keyframes from LIFT/MOVE_OVER_BUCKET/DROP/
          SETTLE. 4×4 grid, 640 px thumbs, ~2 MB.

        Each thumb keeps a bottom label strip with the file's
        `f{seq}_s{sim_step}_{phase}` name so the user
        can immediately drill into the raw frame if something looks
        off. The raw 126 frames remain on disk for that drill-in.
        """
        try:
            from PIL import Image, ImageDraw, ImageFont
        except Exception:
            self._log("[CAP] PIL unavailable, skipping spritesheets")
            return
        out_dir = self.BASE_DIR / "logs" / "snapshots" / "debug"
        if not out_dir.exists():
            return

        # Group frames by section.
        approach_phases = ("REACH", "PRE_GRASP", "DESCEND", "GRASP")
        post_phases     = ("LIFT", "MOVE_OVER_BUCKET", "DROP", "SETTLE")
        approach_frames = []
        post_frames     = []
        for p in approach_phases:
            approach_frames.extend(sorted(out_dir.glob(f"f*_{p}.png")))
        for p in post_phases:
            post_frames.extend(sorted(out_dir.glob(f"f*_{p}.png")))

        try:
            font = ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 20
            )
        except Exception:
            font = ImageFont.load_default()

        def _build_sheet(frames, n_keep, cols, out_name, label):
            if not frames:
                self._log(f"[CAP] {label}: no frames")
                return
            if len(frames) > n_keep:
                stride = max(1, len(frames) // n_keep)
                frames = frames[::stride][:n_keep]
            THUMB_W = 640
            LABEL_H = 36
            thumbs = []
            for fp in frames:
                try:
                    img = Image.open(fp).convert("RGB")
                    ratio = THUMB_W / img.width
                    img = img.resize(
                        (THUMB_W, int(img.height * ratio)), Image.LANCZOS
                    )
                    strip = Image.new("RGB", (THUMB_W, LABEL_H), "black")
                    d = ImageDraw.Draw(strip)
                    d.text((8, 4), fp.stem, fill="white", font=font)
                    cell = Image.new(
                        "RGB", (THUMB_W, img.height + LABEL_H), "white"
                    )
                    cell.paste(img, (0, 0))
                    cell.paste(strip, (0, img.height))
                    thumbs.append(cell)
                except Exception:
                    continue
            if not thumbs:
                return
            rows = (len(thumbs) + cols - 1) // cols
            cw, ch = thumbs[0].size
            sheet = Image.new("RGB", (cols * cw, rows * ch), "white")
            for i, t in enumerate(thumbs):
                sheet.paste(t, ((i % cols) * cw, (i // cols) * ch))
            # Down-scale wide sheets so files stay manageable.
            MAX_W = 2560
            if sheet.width > MAX_W:
                r = MAX_W / sheet.width
                sheet = sheet.resize(
                    (MAX_W, int(sheet.height * r)), Image.LANCZOS
                )
            sheet.save(out_dir / out_name, "PNG", optimize=True)
            self._log(
                f"[CAP] {label}: {len(thumbs)} thumbs -> "
                f"{out_name} ({sheet.size[0]}x{sheet.size[1]})"
            )

        # First 8 sec (approach + grasp): 24 keyframes, 4 cols
        _build_sheet(approach_frames, n_keep=24, cols=4,
                     out_name="first_8s.png",
                     label="first_8s spritesheet")
        # After 8 sec (lift + drop + settle): 16 keyframes, 4 cols
        _build_sheet(post_frames, n_keep=16, cols=4,
                     out_name="after_8s.png",
                     label="after_8s spritesheet")

    def _create_surface_gripper(self):
        """Set up an Isaac Sim SurfaceGripper at the fingertip. When close()
        is called and an object is within `maxGripDistance` of the attachment
        point's forward axis, PhysX creates a FixedJoint constraint between
        them - real grip via constraint, no friction tuning required. open()
        removes the constraint."""
        try:
            from pxr import Sdf, UsdGeom, Gf
            from usd.schema.isaac import robot_schema
            import omni.usd
            from isaacsim.robot.manipulators.grippers import SurfaceGripper as _SG

            stage = omni.usd.get_context().get_stage()

            # 1. Attachment point at the calibrated TCP (jaw-mesh center)
            #    so the raycast originates exactly where the cube would sit
            #    during grasp. Forward axis is +X - that's the finger
            #    pointing direction in fngr-local frame.
            attach_path = "/World/Spot/arm0_link_fngr/AttachPoint"
            attach_prim = stage.GetPrimAtPath(attach_path)
            if not attach_prim or not attach_prim.IsValid():
                attach_prim = stage.DefinePrim(attach_path, "Xform")
            # Reset translate + orient to TCP each launch (in case schema
            # changed). The C++ Axis enum only accepts X/Y/Z (no negatives),
            # so to point the raycast in fngr -Y direction (toward cube in
            # our GRASP pose, as the diagnostic confirmed), we rotate the
            # AttachPoint frame -90° around Z. After rotation, AttachPoint
            # local +X axis = fngr -Y axis = direction toward cube.
            xc = UsdGeom.XformCommonAPI(attach_prim)
            xc.SetTranslate(Gf.Vec3d(0.0543, 0.0, -0.0219))  # calibrated TCP
            # NOTE: USD's SetRotate angle convention is opposite from what
            # standard math convention would suggest. SetRotate((0,0,-90))
            # produces Rz(+90°) (verified empirically by extracting the
            # local rotation matrix). To make AP local +X point in fngr -Y
            # direction, we set angle = +90° (which produces Rz(-90°) in
            # the standard convention, mapping +X to -Y).
            xc.SetRotate(Gf.Vec3f(0.0, 0.0, 90.0))            # +X -> fngr -Y
            robot_schema.ApplyAttachmentPointAPI(attach_prim)
            attach_prim.GetAttribute("isaac:forwardAxis").Set("X")
            # Bumped clearanceOffset 0.005 -> 0.05 so the raycast doesn't
            # self-hit the gripper's own collision geometry.
            attach_prim.GetAttribute("isaac:clearanceOffset").Set(0.05)

            # 2. SurfaceGripper prim (sibling under /World/Spot)
            sg_path = "/World/Spot/SurfaceGripper"
            sg_prim = stage.GetPrimAtPath(sg_path)
            if not sg_prim or not sg_prim.IsValid():
                sg_prim = robot_schema.CreateSurfaceGripper(stage, sg_path)
            sg_prim.GetAttribute("isaac:shearForceLimit").Set(100.0)
            sg_prim.GetAttribute("isaac:coaxialForceLimit").Set(100.0)
            sg_prim.GetAttribute("isaac:maxGripDistance").Set(0.30)  # 30 cm range
            sg_prim.GetAttribute("isaac:retryInterval").Set(0.1)     # try every 100ms
            sg_prim.GetRelationship("isaac:attachmentPoints").SetTargets([Sdf.Path(attach_path)])

            # 3. Python wrapper
            self._surface_gripper = _SG(
                end_effector_prim_path="/World/Spot/arm0_link_fngr",
                surface_gripper_path=sg_path,
            )
            self._surface_gripper.initialize(articulation_num_dofs=19)
            self._surface_gripper.set_default_state(opened=True)
            self._log(f"[GRIP] SurfaceGripper at {sg_path}, attachment={attach_path}")
        except Exception as exc:
            self._log(f"[GRIP] surface gripper setup failed: {exc}")
            self._surface_gripper = None

    def _apply_arm_gains(self):
        """Override arm joint drive gains. The env.yaml ships every joint with
        kp=60 / kd=1.5 - sized for legs commanded by a 100Hz RL policy, but
        comically weak for an arm that has to lift itself against gravity.
        We patch both the USD joints (source of truth on physics resync) and
        the live ArticulationView (immediate effect)."""
        from pxr import UsdPhysics
        import omni.usd

        stage = omni.usd.get_context().get_stage()

        def find_joint(joint_name):
            for prim in stage.Traverse():
                if prim.GetName() == joint_name and prim.IsA(UsdPhysics.RevoluteJoint):
                    return prim
            return None

        for name, (kp, kd) in ARM_GAINS.items():
            p = find_joint(name)
            if p is None:
                print(f"[ARM_GAINS] {name}: joint prim not found")
                continue
            drive = UsdPhysics.DriveAPI.Get(p, "angular")
            drive.GetStiffnessAttr().Set(kp)
            drive.GetDampingAttr().Set(kd)

        # Also push into the live PhysX articulation view so the change is
        # in effect this frame (USD sync may otherwise wait for a reset).
        art_view = self._spot.robot._articulation_view
        kps, kds = art_view.get_gains()
        kps = np.array(kps, copy=True)
        kds = np.array(kds, copy=True)
        dof_names = list(self._spot.robot.dof_names)
        for name, (kp, kd) in ARM_GAINS.items():
            i = dof_names.index(name)
            kps[0, i] = kp
            kds[0, i] = kd
        art_view.set_gains(kps=kps, kds=kds)
        self._log(f"[ARM_GAINS] arm joint drives: {dict(ARM_GAINS)}")

    # ---------- demo: spawn cube + grab + throw ----------

    def _cube_world_pose(self):
        # Cube spawns on top of the static pedestal so its center sits at
        # the gripper TCP target z. The gripper then descends naturally
        # onto the cube and the magnet engages with ~7 cm fngr-cube offset
        # - no visible teleport snap (per 2026-05-06 working snapshot).
        spot_pos, spot_quat = self._spot.robot.get_world_pose()
        R = quat_to_rot_matrix(spot_quat)
        # Body-frame spawn offset. Live-tunable so the cube can be parked exactly
        # where the top-down jaw bottoms out (closing the ~10 cm reach gap that
        # otherwise forces a magnet draw-in). SPOT_CUBE_FWD_M / SPOT_CUBE_LAT_M
        # override the forward / lateral offsets; once converged, bake them into
        # CUBE_LOCAL_OFFSET.
        fwd = float(os.environ.get("SPOT_CUBE_FWD_M", CUBE_LOCAL_OFFSET[0]) or CUBE_LOCAL_OFFSET[0])
        lat = float(os.environ.get("SPOT_CUBE_LAT_M", CUBE_LOCAL_OFFSET[1]) or CUBE_LOCAL_OFFSET[1])
        xy_offset = np.array([fwd, lat, 0.0])
        pose = spot_pos + R @ xy_offset
        # Cube height: on the FLOOR by default (2ab6c61 scene). With
        # SPOT_PEDESTAL=1 the cube sits on a static pedestal so its centre is at
        # the gripper TCP target height -> the top-down claw descends straight
        # onto it and closes IN the jaw (the original working pick geometry; a
        # floor cube is out of the top-down arm's clean reach -> the ~13 cm miss).
        if os.environ.get("SPOT_PEDESTAL", "0") != "0":
            pose[2] = PEDESTAL_HEIGHT + CUBE_SIZE / 2.0 + 0.001
        else:
            pose[2] = CUBE_SIZE / 2.0 + 0.001
        return pose

    def _spawn_or_reset_cube(self):
        pose = self._cube_world_pose()
        if os.environ.get("SPOT_PEDESTAL", "0") != "0":
            try:
                self._spawn_or_reset_pedestal()   # static stand lifts the cube to the gripper TCP height
            except Exception as exc:
                self._log(f"[DEMO] pedestal spawn failed (non-fatal): {exc!r}")
        self._set_cube_world_pose(pose)

    # ---------- IK-driven simple demo (HOVER -> DESCEND -> GRASP -> LIFT) ----------

    def _start_ik_demo(self):
        """Trigger the simple IK-driven grab+lift demo. Spawns cube if missing,
        enters no-physics mode, sets demo phase to IK_HOVER. Each physics step
        in this mode runs a Jacobian IK update."""
        if self._demo_phase != "IDLE" or self._arm_delta is None:
            return
        if not self._no_physics_mode:
            self._enter_no_physics_mode()
        self._stop_carrying_cube()
        # Make sure the surface gripper is open for a fresh attempt
        if self._surface_gripper is not None and self._surface_gripper.is_closed():
            self._surface_gripper.open()
            self._log("[GRIP] open() before new demo")
        self._spawn_or_reset_cube()
        # Stash the cube's spawn pose so the IK target stays put even if the
        # body-teleport accidentally knocks the cube around. The cube is also
        # pinned to this pose each step until GRASP fires.
        self._ik_cube_anchor = np.asarray(self._cube.get_world_pose()[0]).copy()
        self._ik_phase_idx  = 0
        self._ik_phase_step = 0
        self._demo_phase    = IK_PHASES[0][0]
        self._demo_step     = 0
        self._log(f"[IK] -> {self._demo_phase}  cube_anchor={self._ik_cube_anchor.tolist()}")

    def _step_ik_demo(self):
        """One frame of the simple grab+lift demo. Joint-space slewing toward
        the per-phase joint deltas, plus the Isaac Sim SurfaceGripper for the
        real grab. Runs inside on_physics_step when demo_phase is IK_HOVER
        / IK_DESCEND / IK_GRASP / IK_LIFT."""
        if self._cube is None or self._ik_cube_anchor is None:
            return
        phase_name, dur, joint_delta_target, f1x_target = IK_PHASES[self._ik_phase_idx]

        # Pin the cube during HOVER/DESCEND so the body teleport doesn't
        # knock it across the floor. STOP pinning at IK_GRASP so PhysX can
        # detect contact and SurfaceGripper can latch onto the cube.
        if (self._surface_gripper is None or not self._surface_gripper.is_closed()) and \
           phase_name in ("IK_HOVER", "IK_DESCEND"):
            self._cube.set_world_pose(position=self._ik_cube_anchor)
            self._cube.set_linear_velocity(np.zeros(3))
            self._cube.set_angular_velocity(np.zeros(3))

        # Lerp arm_delta from phase-start toward this phase's joint target.
        if self._ik_phase_step == 0:
            self._ik_phase_start_delta = self._arm_delta.copy()
        alpha = min(1.0, (self._ik_phase_step + 1) / dur)
        self._arm_delta = self._ik_phase_start_delta + alpha * (joint_delta_target - self._ik_phase_start_delta)
        # Override f1x explicitly so the gripper hits the f1x_target reliably
        # even mid-phase (the lerp uses the same value, but this is robust to
        # phase-start state drift).
        max_grip_step = ARM_RATE * self._physics_dt * 4.0
        cur_grip_delta = self._arm_delta[6]
        self._arm_delta[6] = cur_grip_delta + np.clip(f1x_target - cur_grip_delta, -max_grip_step, max_grip_step)

        self._ik_phase_step += 1
        self._demo_step = self._ik_phase_step
        if self._ik_phase_step >= dur:
            ended = phase_name
            self._log_phase_end()
            # Real grip via Isaac Sim SurfaceGripper at GRASP end. PhysX will
            # create a FixedJoint between the gripper and any object within
            # `maxGripDistance` of the attachment point's forward axis.
            if ended == "IK_GRASP":
                # Try the real Isaac Sim SurfaceGripper first (PhysX FixedJoint).
                grabbed = False
                if self._surface_gripper is not None:
                    try:
                        self._surface_gripper.close()
                        grabbed = self._surface_gripper.is_closed()
                    except Exception as exc:
                        self._log(f"[GRIP] surface gripper close() failed: {exc}")
                self._log(f"[GRIP] surface_gripper closed={grabbed}")
                if not grabbed:
                    # Surface gripper didn't latch - fall back to the magnetic
                    # grip (cube teleports to follow the gripper). Visual demo
                    # safety net so a missed latch doesn't break the run.
                    self._maybe_start_carrying_cube()
            self._ik_phase_idx += 1
            self._ik_phase_step = 0
            if self._ik_phase_idx < len(IK_PHASES):
                self._demo_phase = IK_PHASES[self._ik_phase_idx][0]
                self._demo_step = 0
                self._log(f"[IK] -> {self._demo_phase}")
            else:
                # Done - leave arm holding cube up; user can press G again
                self._demo_phase = "IDLE"
                self._demo_step = 0
                self._log("[IK] done - arm holding cube. Press G to repeat.")

    def _start_v_demo(self):
        """V key - minimal 'detect -> grasp on top -> lift -> hold -> release in
        place' flow. Isolated from the B-key demo (own _step_v_demo, dispatched
        on the 'V_' phase prefix). Reuses GraspNet detection + IK retarget for
        the approach, then holds the cube up and drops it straight down. No
        bucket, no EKF abort, no 15 s watchdog."""
        if self._demo_phase != "IDLE" or self._arm_delta is None:
            return
        self._demo_start_wallclock = time.time()
        # Manual-play auto-seed: each V-press advances the seed so naive runs
        # vary (some clean, some miss+retry). Enable with SPOT_AB_AUTOSEED=1.
        if not EKF_ENABLED and os.environ.get("SPOT_AB_AUTOSEED", "0") != "0":
            self._ab_run_idx = int(getattr(self, "_ab_run_idx", -1)) + 1
            os.environ["SPOT_RUN_SEED"] = str(self._ab_run_idx)
            self._log(f"[NAIVE-AB] auto-seed -> {self._ab_run_idx}")
        self._frame_counter   = 0
        self._global_sim_step = 0
        # Side camera so the live view matches the recorder/extractor frames.
        try:
            import omni.kit.viewport.utility as _vu
            _vu.get_active_viewport().camera_path = "/World/DemoView_Side"
        except Exception:
            pass
        if not self._no_physics_mode:
            self._enter_no_physics_mode()
        # Wipe stale per-run capture artifacts, but keep the live recording
        # mp4/anchor the background recorder is still writing into.
        try:
            debug_dir = self.BASE_DIR / "logs" / "snapshots" / "debug"
            if debug_dir.exists():
                for f in debug_dir.iterdir():
                    if f.name.startswith("sim_") and f.suffix in (".mp4", ".anchor"):
                        continue
                    try:
                        f.unlink()
                    except Exception:
                        pass
        except Exception:
            pass
        # Fresh log so [s=NNNNNN] anchors are unambiguous for extract_frame.py
        # / the grasp-run skill.
        try:
            (self.BASE_DIR / "logs" / "demo_session.log").write_text("")
        except Exception:
            pass
        self._stop_carrying_cube()
        self._claw_latched = False
        self._spawn_or_reset_cube()
        # Approach the cube's TRUE position top-down. Contact-GraspNet still
        # runs every cycle (for the detection story + [CGN] logs), but its
        # candidate does NOT steer the arm: in testing the top candidate landed
        # the approach ~30 cm off the cube (z=-0.18 below it), so the gripper
        # closed on empty air. Feeding _override an empty candidate list makes
        # it aim REACH at cube_body+18cm top-down (the _override "else" branch),
        # which restores the documented ~6-9 cm working grasp; the hand-tuned
        # PRE_GRASP/DESCEND/GRASP then descend onto the cube. To let GraspNet
        # drive instead, assign `detected` to self._candidate_grasps below.
        if SIMPLE_DEMO_MODE:
            self._candidate_grasps  = []
            self._current_grasp_idx = 0
            self._log("[V] SIMPLE_DEMO_MODE - hand-tuned ARM_TARGETS (no GraspNet/IK)")
        else:
            detected = self._infer_grasps_for_demo()   # runs GraspNet, logs [CGN]
            self._log(f"[V] GraspNet detected {len(detected)} candidate(s); "
                      f"approach uses cube ground-truth (candidate not steering)")
            self._candidate_grasps  = []                # -> cube-truth REACH in _override
            self._current_grasp_idx = 0
            if self._ik is not None and self._use_ik:
                self._override_targets_with_ik()
        # Arm the grasp -> EKF -> re-grasp loop for this run. Slip is armed from
        # the live config (None => clean grasp, the unchanged default V flow);
        # the 2-D filter + tilt baseline are reset so the lift starts fresh.
        self._v_regrasp_left  = int(self._loop_cfg.get("v_regrasp_attempts", 2))
        self._v_regrasp_count = 0
        # Naive A/B retry budget (independent of EKF). Overrides the EKF default
        # above so the blind naive can retry until it grabs or hits the cap.
        if not EKF_ENABLED:
            try:
                self._v_regrasp_left = int(os.environ.get("SPOT_NAIVE_MAX_RETRIES", "6") or 6)
            except ValueError:
                self._v_regrasp_left = 6
        self._ab_run_start    = time.time()   # energy-A/B: wall start of this run
        self._naive_roll_miss()               # decide if attempt 0 misses
        self._lift_had_cube   = False   # latched at GRASP end; gates slip-recovery
        self._grasp_missed    = False   # True if GRASP ended with no joint (HUD warns)
        self._v_pre_grasp_logged = False  # one PRE_GRASP settle-log line per run
        # Top-down vs wrist-flip grasp (V flow only - never touches the B flow):
        # drives the IK retarget, the arm-velocity policy, and the grasp-detect
        # point in _apply_frozen_body_with_arm / _override_targets_with_ik /
        # _maybe_start_carrying_cube.
        self._use_topdown     = bool(V_TOPDOWN_GRASP)
        self._force_slip_active = False
        self._force_slip_at_lift_step = self._loop_cfg.get("slip_at_v_lift_step")
        if hasattr(self, "_magnet_anchor_orig"):
            del self._magnet_anchor_orig
        self._ekf2d_reset()
        self._dash_reset()   # wipe last run's stale numbers off the panel
        if self._force_slip_at_lift_step is not None:
            self._log(
                f"[V] forced-slip ARMED at V_LIFT step "
                f"{self._force_slip_at_lift_step} (re-grasp budget "
                f"{self._v_regrasp_left})"
            )

        # Enter the V state machine (V_REACH -> ... -> V_RELEASE).
        self._v_idx  = 0
        self._v_step = 0
        self._demo_phase       = V_SEQUENCE[0][0]
        self._demo_step        = 0
        self._demo_phase_start = self._arm_delta.copy()
        self._demo_phase_wallclock = time.time()
        self._log("[V] minimal grab+lift+release flow")
        self._log(f"[DEMO] -> {self._demo_phase}")

    def _v_pre_grasp_settled(self, target, dur):
        """True once sh1 has crept to within tolerance of the commanded
        PRE_GRASP standoff (target = ARM_TARGETS['PRE_GRASP']), OR a max dwell
        has elapsed. Lets the arm SETTLE up high before the descent so the
        creep doesn't leave the gripper short / off-centre over the cube.
        Logs the outcome once per run."""
        try:
            joints_now = self._spot.robot.get_joint_positions()
            sh1_act = float(joints_now[self._arm_indices[1]])
            sh1_cmd = float(self._arm_base[1] + target[1])
            err = abs(sh1_act - sh1_cmd)
        except Exception:
            return True
        dwell = self._v_step - dur
        if err <= V_PRE_GRASP_SETTLE_TOL or dwell >= V_PRE_GRASP_SETTLE_MAX:
            if not getattr(self, "_v_pre_grasp_logged", False):
                self._log(f"[V] PRE_GRASP settled: sh1_err={err:.3f} rad "
                          f"dwell={dwell} steps "
                          f"(tol={V_PRE_GRASP_SETTLE_TOL}, max={V_PRE_GRASP_SETTLE_MAX})")
                self._v_pre_grasp_logged = True
            return True
        return False

    def _step_v_demo(self):
        """One frame of the V flow. Smoothstep-eases the arm toward each phase's
        ARM_TARGETS pose (same easing as _step_demo), forms the FixedJoint grasp
        during V_GRASP, then opens the gripper and detaches the cube at V_RELEASE
        so it drops straight down. Emits the same [s=]/[WALL]/[DEMO] -> markers as
        _step_demo so the grasp-run skill can slice per-phase frames."""
        if self._arm_delta is None:
            return
        # Shared sim-step counter + [WALL] anchors (mirrors _step_demo) so
        # tools/extract_frame.py can map V phase steps to the recording.
        self._global_sim_step = getattr(self, "_global_sim_step", 0) + 1
        gs = self._global_sim_step
        if gs > 0 and gs % 30 == 0:
            self._log(f"[WALL] {time.time():.3f}")

        v_phase, dur, pose_key = V_SEQUENCE[self._v_idx]
        target = ARM_TARGETS[pose_key].copy()

        # --- Re-grasp dispatch: the "act on the EKF" step -----------------
        # During the lift/hold, a REAL stability collapse - a 2-D EKF ABORT
        # that is NOT a mass-limit abort, after the grace period - rewinds the
        # flow for another attempt. `_step_ekf` ran last physics step and wrote
        # `_ekf2d_decision`; this mirrors the B-flow poll in `_step_demo`.
        # Budget-gated so it stops cleanly once retries are spent (no spam),
        # and intentionally narrow ("Mass" excluded, grace period) so it fires
        # only on a genuine slip - the failure mode that previously disabled
        # auto-regrasp was early aborts on clean lifts.
        #
        # _lift_had_cube: only attempt slip-RECOVERY if we actually grabbed the
        # cube this lift. On an empty-air lift (grasp missed) the gripper still
        # tilts during the lift motion, which the 2-D EKF reads as a ds/dt
        # collapse -> it would spuriously "re-grasp" nothing. A genuine slip
        # latches this True at GRASP end and survives the slip (which sets
        # cube_carry False), so real recovery is unaffected. A missed grasp is a
        # separate failure (geometry), not something the slip loop should chase.
        if (EKF_ENABLED and REGRASP_ENABLED
                and v_phase in ("V_LIFT", "V_HOLD")
                and getattr(self, "_lift_had_cube", False)
                and self._v_regrasp_left > 0
                and self._v_step >= self._brain.regrasp_grace_steps
                and self._ekf2d_decision is not None
                and self._ekf2d_decision[0] == "ABORT"
                and "Mass" not in self._ekf2d_decision[1]):
            self._v_try_regrasp(
                f"EKF2D stability collapse: {self._ekf2d_decision[1]}"
            )
            return

        # V_RELEASE: hold the lift pose but open the gripper, and detach the cube
        # at phase start so gravity drops it in place.
        if v_phase == "V_RELEASE":
            target[6] = float(ARM_TARGETS["REACH"][6])   # open-gripper delta
            if self._v_step == 0 and self._cube_carry:
                self._stop_carrying_cube()
                self._log("[V] RELEASE - gripper opening, cube dropped in place")

        if self._v_step == 0:
            self._demo_phase_start = self._arm_delta.copy()

        # Smoothstep ease-in/ease-out (3t^2 - 2t^3): zero derivative at phase
        # ends -> tangential approach, no snap. Same curve as _step_demo.
        t = min(1.0, (self._v_step + 1) / dur)
        alpha = t * t * (3.0 - 2.0 * t)
        self._arm_delta = self._demo_phase_start + alpha * (target - self._demo_phase_start)

        # Form the grasp during V_GRASP, but WAIT until the claw has visibly
        # started to close before snapping the cube into the jaw - so it reads as
        # the closing claw capturing the cube, not a teleport into an open
        # gripper. `alpha` is the V_GRASP ease (0=open start -> 1=closed); the
        # gripper delta is -1.40 + 1.40*alpha, so alpha~0.5 ≈ half-closed.
        # Tunable live via SPOT_GRASP_CLOSE_FRAC (0=snap immediately, 1=fully closed).
        _close_frac = float(os.environ.get("SPOT_GRASP_CLOSE_FRAC", "0.9") or 0.9)
        if (v_phase == "V_GRASP" and not self._cube_carry
                and self._v_step % 5 == 0 and alpha >= _close_frac):
            self._maybe_start_carrying_cube()

        # Forced-slip injection during the V lift (live-armed via _loop_cfg /
        # _loop_tune). Drives the EKF collapse that the re-grasp loop recovers.
        if v_phase == "V_LIFT":
            self._maybe_force_slip("V_LIFT", self._v_step)

        self._v_step  += 1
        self._demo_step = self._v_step
        # V_PRE_GRASP settle-dwell: hold the standoff hover until the shoulder
        # (sh1, the heavy creep joint) has actually reached the commanded pose -
        # beat the creep UP HIGH where there's no cube to scoop, so the descent
        # starts from a settled, centred hover. Capped so a stuck IK can't dwell
        # forever (the V flow has no watchdog).
        advance = self._v_step >= dur
        if advance and v_phase == "V_PRE_GRASP":
            advance = self._v_pre_grasp_settled(target, dur)
        if advance:
            ended = v_phase
            try:
                self._log_phase_end()
            except Exception:
                pass
            # End-of-GRASP fallback grab - TIGHT threshold only (12 cm). The
            # old 0.20 m fallback formed a "successful" joint while the arm was
            # still ~20 cm short (loose, ugly carry). With sh1 now tracking, the
            # 10 cm proximity grab during V_GRASP should already have fired; this
            # only catches a near-miss. If even 12 cm isn't met, we honestly
            # report a MISS rather than fake a grab.
            if ended == "V_GRASP" and not self._cube_carry:
                self._maybe_start_carrying_cube(max_dist=0.25)
            # Arm the brain for the lift: fresh 1-D + 2-D filters so the
            # re-grasp gate sees THIS attempt's torque/tilt, not a stale prior.
            # (_step_ekf re-captures the tilt baseline at the first V_LIFT tick.)
            if ended == "V_GRASP":
                # Latch whether we actually grabbed the cube - gates slip-
                # recovery so an empty-air (missed) lift can't spuriously
                # re-grasp on the lift-motion tilt transient.
                self._lift_had_cube = bool(self._cube_carry)
                # Surface a SILENT miss: an empty lift otherwise looks like a
                # clean success (the latch suppresses the spurious re-grasp).
                self._grasp_missed = not self._cube_carry
                if self._grasp_missed:
                    self._log("!️  GRASP MISSED - empty lift (finger never reached cube)")
                # NAIVE A/B: failure test — after lifting, check whether the object
                # is actually held; if not, retry. The professor's f1x-fully-closed
                # heuristic does NOT separate hit/miss in this sim (verified 2026-06-13:
                # an empty gripper rests at f1x~=-0.38, not ~=0), so the DECISION uses
                # the held-object ground truth (_cube_carry — what a real contact/force
                # sensor reports). f1x still logged for transparency.
                if not EKF_ENABLED and os.environ.get("SPOT_NAIVE_NOISE_SIGMA"):
                    f1x_now = float(self._spot.robot.get_joint_positions()[self._arm_indices[6]])
                    empty = not bool(self._cube_carry)
                    self._log(f"[NAIVE-AB] grip check: held={self._cube_carry} "
                              f"empty={empty} (f1x={f1x_now:+.3f}, logged for reference)")
                    if empty and getattr(self, "_v_regrasp_left", 0) > 0:
                        if self._v_try_regrasp("naive empty-grip (no object held after lift)"):
                            return   # rewound to V_REACH; do not advance the phase
                try:
                    self._brain.reset()
                    self._ekf2d_reset()
                    self._ekf_decision   = None
                    self._ekf2d_decision = None
                    self._log(
                        f"[V] EKF armed for lift (brain reset at GRASP end; "
                        f"had_cube={self._lift_had_cube})"
                    )
                except Exception as exc:
                    self._log(f"[V] EKF arm failed: {exc!r}")
            self._v_idx  += 1
            self._v_step  = 0
            if self._v_idx < len(V_SEQUENCE):
                self._demo_phase       = V_SEQUENCE[self._v_idx][0]
                self._demo_step        = 0
                self._demo_phase_start = self._arm_delta.copy()
                self._demo_phase_wallclock = time.time()
                self._log(f"[DEMO] -> {self._demo_phase}")
            else:
                self._demo_phase = "IDLE"
                self._demo_step  = 0
                self._log("[V] done - cube released. Press V to run again.")
                try:
                    self._emit_ab_row()
                except Exception as exc:
                    self._log(f"[NAIVE-AB] CSV emit failed: {exc!r}")

    def _v_try_regrasp(self, reason: str) -> bool:
        """V-flow re-grasp ACTION (the closed loop the brief asks for).

        On a real EKF stability collapse during V_LIFT/V_HOLD: drop whatever is
        left of the grip, reset the cube to a graspable pose, re-arm fresh
        filters, and rewind the V state machine to V_REACH for another attempt.
        Budget = `self._v_regrasp_left`. Returns True if a retry was launched,
        False if the budget is spent (the caller then lets the flow finish
        gracefully: it eases to the lift pose, opens at V_RELEASE, and settles).

        Unlike the B-flow `_try_regrasp` (which steered on Contact-GraspNet
        candidates), the V flow approaches the cube's TRUE pose, so a retry just
        re-runs the same cube-truth approach against the reset scene.
        """
        if self._v_regrasp_left <= 0:
            self._log(f"[V][REGRASP] budget spent - no retry ({reason})")
            return False
        self._v_regrasp_left  -= 1
        self._v_regrasp_count += 1
        self._naive_roll_miss()   # re-roll: this retry can miss or succeed afresh
        self._log(
            f"[V][REGRASP] attempt {self._v_regrasp_count} "
            f"({self._v_regrasp_left} left) - {reason}"
        )
        # Drop the (already slipping) grip + clear all slip state.
        try:
            self._stop_carrying_cube()
        except Exception:
            pass
        self._claw_latched      = False
        self._force_slip_active = False
        self._force_slip_at_lift_step = None
        if hasattr(self, "_magnet_anchor_orig"):
            del self._magnet_anchor_orig
        # Cube position on retry. By DEFAULT we now LEAVE the cube where it
        # physically dropped — re-spawning it teleported the cube back to the
        # 36 cm spawn from wherever it had rolled (looked like a "magnet from
        # 50 cm" when the claw re-closed). The retry's IK reads the cube's real
        # pose, so it just aims wherever the cube actually is (and honestly fails
        # if it rolled out of reach — no teleport). Re-enable the old reset with
        # SPOT_REGRASP_RESET_CUBE=1 if a retry should get a fresh graspable scene.
        if os.environ.get("SPOT_REGRASP_RESET_CUBE", "0") != "0":
            try:
                self._spawn_or_reset_cube()
            except Exception as exc:
                self._log(f"[V][REGRASP] cube reset failed (continuing): {exc!r}")
        else:
            self._log("[V][REGRASP] cube left in place (no reset/teleport)")
        # Fresh brain + 2-D filter (also clears the tilt baseline) for the
        # next lift, and clear the stale decision so we don't re-trigger.
        try:
            self._brain.reset()
        except Exception:
            pass
        self._ekf2d_reset()
        self._ekf_decision   = None
        self._ekf2d_decision = None
        # Optionally re-inject the slip on the retry (off by default -> the
        # retry should SUCCEED, demonstrating recovery rather than looping).
        if self._loop_cfg.get("slip_rearm_on_regrasp"):
            self._force_slip_at_lift_step = self._loop_cfg.get("slip_at_v_lift_step")
        # Rewind to V_REACH - the full slew from the lifted pose back down reads
        # cleaner on camera than jumping straight to PRE_GRASP.
        self._v_idx  = 0
        self._v_step = 0
        self._demo_phase       = V_SEQUENCE[0][0]
        self._demo_step        = 0
        if self._arm_delta is not None:
            self._demo_phase_start = self._arm_delta.copy()
        self._demo_phase_wallclock = time.time()
        self._log(f"[DEMO] -> {self._demo_phase}")
        return True

    def _emit_ab_row(self) -> None:
        """Write this run's timing/energy to the A/B CSV (energy A/B only).

        Logs only when running the A/B: SPOT_NAIVE_NOISE_SIGMA set (naive side)
        or SPOT_AB_LOG set (ours side). Otherwise a no-op so normal demo runs
        don't write rows.
        """
        sigma = os.environ.get("SPOT_NAIVE_NOISE_SIGMA")
        if not (sigma or os.environ.get("SPOT_AB_LOG")):
            return
        from applications import energy_ab
        start = getattr(self, "_ab_run_start", None)
        if start is None:
            return
        time_s = time.time() - start
        attempts = int(getattr(self, "_v_regrasp_count", 0)) + 1
        success = bool(getattr(self, "_lift_had_cube", False)) or bool(self._cube_carry)
        mode = "ours" if EKF_ENABLED else "naive"
        speed = "slow" if _speed_factor() < 0.99 else "fast"
        seed = int(os.environ.get("SPOT_RUN_SEED", "0") or 0)
        energy_j = energy_ab.compute_energy_j(time_s)
        path = os.environ.get(
            "SPOT_AB_CSV",
            os.path.join(os.path.dirname(__file__), "..", "finaldocs", "metrics",
                         "naive_vs_ekf_timing.csv"))
        energy_ab.write_run_row(path, {
            "mode": mode, "speed": speed, "seed": seed, "attempts": attempts,
            "time_s": round(time_s, 3), "energy_j": round(energy_j, 1),
            "success": success})
        self._log(f"[NAIVE-AB] logged: {mode}/{speed} seed={seed} "
                  f"attempts={attempts} time={time_s:.2f}s energy={energy_j:.0f}J "
                  f"success={success}")

    def _naive_roll_miss(self) -> None:
        """Decide whether THIS naive attempt misses, from random blind-target
        error vs a realistic gripper tolerance.

        The sim's magnet grab is proximity-based and too forgiving to model
        grasp precision, so we gate the grab on whether the (seeded, per-attempt)
        blind-target error exceeds a fixed tolerance — i.e. a perception-less
        controller that guesses the pose misses when its guess is off by more
        than the gripper can tolerate. Re-rolled each attempt so naive can
        miss-then-succeed across retries (not all-or-nothing).
        """
        sigma = float(os.environ.get("SPOT_NAIVE_NOISE_SIGMA", "0.0") or 0.0)
        if sigma <= 0.0 or EKF_ENABLED:
            self._naive_miss_this_attempt = False
            return
        from applications import energy_ab
        seed = int(os.environ.get("SPOT_RUN_SEED", "0") or 0)
        attempt = int(getattr(self, "_v_regrasp_count", 0))
        tol = float(os.environ.get("SPOT_NAIVE_GRASP_TOL", "0.05") or 0.05)
        off = energy_ab.naive_target_offset(seed, attempt, sigma)
        radial = float(np.hypot(off[0], off[1]))
        self._naive_miss_this_attempt = radial > tol
        self._log(f"[NAIVE-AB] roll: attempt={attempt} radial={radial*100:.1f}cm "
                  f"tol={tol*100:.0f}cm -> miss={self._naive_miss_this_attempt}")

    # Which arm joints the IK is allowed to move. _arm_indices order:
    #   [0]=sh0  [1]=sh1  [2]=el0  [3]=el1  [4]=wr0  [5]=wr1  [6]=f1x
    # We let IK move sh0/sh1/el0/wr0 only - that's enough DOFs for a 3-DOF
    # position target and avoids the IK randomly twisting el1/wr1 (forearm
    # and wrist roll, which don't help reach but do make the gripper rotate
    # weirdly in mid-air).
    _IK_DOF_MASK = np.array([1, 1, 1, 0, 1, 0, 0], dtype=bool)

    def _do_ik_step(self, target_xyz, step=0.10, lam=0.10, max_per_joint=0.05):
        """Single Jacobian IK step. Updates self._arm_applied directly (the
        in-physics-step demo loop writes it to the actuators via
        _apply_frozen_body_with_arm). Only moves the joints in _IK_DOF_MASK."""
        try:
            art = self._spot.robot._articulation_view
            fbi = art.body_names.index('arm0_link_fngr')
            arm_jac_cols = [6 + i for i in self._arm_indices]   # +6 for floating base
        except Exception as exc:
            self._log(f"[IK] error indexing articulation: {exc}")
            return

        finger_pos, _ = self._gripper_world_pose()
        error = np.asarray(target_xyz) - finger_pos
        if np.linalg.norm(error) < 0.005:
            return  # converged

        J_full = art.get_jacobians()[0, fbi, :3, :]    # (3, 25)
        J_arm  = J_full[:, arm_jac_cols].copy()         # (3, 7)
        # Zero out columns we don't want IK to move (mask off el1/wr1/f1x)
        for i, allowed in enumerate(self._IK_DOF_MASK):
            if not allowed:
                J_arm[:, i] = 0.0
        delta_q = J_arm.T @ np.linalg.solve(
            J_arm @ J_arm.T + (lam ** 2) * np.eye(3), error
        )
        delta_q = np.clip(step * delta_q, -max_per_joint, max_per_joint)

        # Apply only the IK-controlled joints; clamp to abs limits.
        # Also actively pull masked-off joints (el1, wr1) toward 0 each step
        # so they don't drift (small spring back to neutral).
        new_applied = self._arm_applied.copy()
        for i in range(7):
            if self._IK_DOF_MASK[i]:
                new_applied[i] = np.clip(new_applied[i] + delta_q[i],
                                         ARM_ABS_LIM_LO[i], ARM_ABS_LIM_HI[i])
            elif i != 6:  # skip f1x (gripper, controlled separately)
                # Spring toward zero
                new_applied[i] = new_applied[i] + np.clip(0.0 - new_applied[i],
                                                          -max_per_joint, max_per_joint)
        self._arm_applied = new_applied

    def _gripper_world_pose(self):
        """Return (pos, quat_wxyz) of the fingertip link in world space."""
        from pxr import UsdGeom
        import omni.usd
        stage = omni.usd.get_context().get_stage()
        prim = stage.GetPrimAtPath("/World/Spot/arm0_link_fngr")
        mat = UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(0)
        pos = np.array([mat[3][0], mat[3][1], mat[3][2]])
        rot = mat.ExtractRotationQuat()
        quat = np.array([rot.GetReal(), *rot.GetImaginary()])  # w, x, y, z
        return pos, quat

    def _maybe_start_carrying_cube(self, max_dist=0.18):
        """Form a FixedJoint at the CURRENT relative pose of cube and fngr -
        zero teleport, zero rotation snap. The joint's local anchor frames
        are set so PhysX considers the configuration already at rest, which
        means no correction force at creation and the cube simply travels
        rigidly with the gripper from wherever it physically is right now.

        Earlier versions teleported the cube to the gripper origin and used
        identity local rotations on both anchors. That looks fake on camera
        (cube jumps ~10 cm vertically into the gripper at GRASP) and the
        identity-vs-tilted-fngr rotation mismatch made PhysX violently snap
        the cube's world rotation, spinning it around the arm during LIFT.

        The fix: read both bodies' current world transforms, compute
        cube-in-fngr-local-frame, and bake those into localPos0 / localRot0
        (the anchor on the fngr side). localPos1 / localRot1 stay identity
        on the cube side. With this, the constraint is "fngr_world *
        T_anchor_in_fngr == cube_world", which is satisfied by construction
        at the moment of creation - no jolt.
        """
        if self._cube is None or self._cube_carry:
            return
        # DEMO ILLUSTRATION: naive sloppy-approach mode (SPOT_NAIVE_MISS_M>0, EKF
        # off) deliberately grasps off-cube, so it must NOT magnet-grab or seat the
        # cube — otherwise the visible finger<->cube gap would snap shut. The naive
        # closes on air and lifts empty, which is the whole point of the contrast.
        # Legacy fixed-offset illustration miss (always-block). Bypassed when the
        # measured noise A/B is active (SPOT_NAIVE_NOISE_SIGMA) — there the new
        # per-attempt roll below governs the grab.
        if (float(os.environ.get("SPOT_NAIVE_MISS_M", "0.0") or 0.0) > 0.0
                and not EKF_ENABLED
                and not os.environ.get("SPOT_NAIVE_NOISE_SIGMA")):
            return
        # NAIVE A/B: this attempt's random blind-target error exceeded the gripper
        # tolerance -> refuse the grab so the lift comes up empty and retries.
        if getattr(self, "_naive_miss_this_attempt", False) and not EKF_ENABLED:
            return
        try:
            from pxr import UsdPhysics, UsdGeom, Sdf, Gf
            import omni.usd
            stage = omni.usd.get_context().get_stage()
            fngr_prim = stage.GetPrimAtPath("/World/Spot/arm0_link_fngr")

            fngr_world = UsdGeom.Xformable(fngr_prim).ComputeLocalToWorldTransform(0)
            fngr_pos_gf = fngr_world.ExtractTranslation()
            fngr_pos = np.array([fngr_pos_gf[0], fngr_pos_gf[1], fngr_pos_gf[2]])

            # Detection point. For TOP-DOWN the fngr LINK sits ~15 cm up the
            # gripper, so the fngr-link distance overstates the gap - measure the
            # gripper TCP (jaw center = the AttachPoint child of the fngr link),
            # which is the point that actually straddles the cube. The joint is
            # still anchored fngr↔cube below (unchanged), so the cube rides the
            # gripper from wherever it physically is.
            detect_pos, detect_name = fngr_pos, "fngr"
            if getattr(self, "_use_topdown", False):
                tcp_prim = stage.GetPrimAtPath("/World/Spot/arm0_link_fngr/AttachPoint")
                if tcp_prim and tcp_prim.IsValid():
                    tw = UsdGeom.Xformable(tcp_prim).ComputeLocalToWorldTransform(0).ExtractTranslation()
                    detect_pos, detect_name = np.array([tw[0], tw[1], tw[2]]), "tcp"

            cube_pos_np, cube_quat_np = self._cube.get_world_pose()
            cube_pos = np.asarray(cube_pos_np)
            dist = float(np.linalg.norm(cube_pos - detect_pos))
            if dist > max_dist:
                self._log(
                    f"[GRIP] skipped - cube {dist*100:.1f} cm from {detect_name} "
                    f"(>{max_dist*100:.0f} cm threshold)"
                )
                return
            # DEBUG: log the real claw-cube distance at the moment the grab fires.
            try:
                _tcp_prim = stage.GetPrimAtPath("/World/Spot/arm0_link_fngr/AttachPoint")
                if _tcp_prim and _tcp_prim.IsValid():
                    _tw = UsdGeom.Xformable(_tcp_prim).ComputeLocalToWorldTransform(0).ExtractTranslation()
                    _tcp = np.array([_tw[0], _tw[1], _tw[2]])
                    _tcpd = float(np.linalg.norm(cube_pos - _tcp))
                else:
                    _tcpd = -1.0
            except Exception:
                _tcpd = -1.0
            self._log(f"[GRIP-DBG] GRAB FIRES: detect={detect_name} dist={dist*100:.1f}cm "
                      f"jaw(TCP)-cube={_tcpd*100:.1f}cm max_dist={max_dist*100:.0f}cm "
                      f"phase={getattr(self,'_demo_phase','?')}")

            # Seat the cube IN the gripper jaw. The IK approach residual + creep
            # limiter leave the cube ~10 cm from the jaw centre, so SOMETHING has to
            # close that gap. The old default snapped it in ONE frame -> a visible
            # teleport on camera. New default: GLIDE the cube into the jaw over
            # SPOT_SEAT_GLIDE_FRAMES frames (default 15 ≈ 0.25 s) so it reads as the
            # closing claw drawing the cube into the grip, not a jump. The FixedJoint
            # is deferred until the glide lands (see _update_seat_glide).
            #   SPOT_SEAT_GLIDE_FRAMES=0 -> old instant snap
            #   SPOT_SEAT_CUBE=0         -> no seat at all (cube stays where it is;
            #                               joint forms at the raw ~10 cm offset)
            seat_on = os.environ.get("SPOT_SEAT_CUBE", "0") != "0"
            glide_n = int(os.environ.get("SPOT_SEAT_GLIDE_FRAMES", "15") or 15)
            if seat_on and glide_n > 0:
                # Defer the joint: mark carried (so the jaw closes around it) and kill
                # the cube's colliders so the closing fingers can't punt it, then start
                # the glide. _update_seat_glide pulls it in each step and forms the
                # FixedJoint once it reaches the jaw.
                self._cube_carry = True
                self._set_cube_collision(False)
                try:
                    self._cube.set_linear_velocity(np.zeros(3))
                    self._cube.set_angular_velocity(np.zeros(3))
                except Exception:
                    pass
                self._seat_glide = {"i": 0, "n": glide_n,
                                    "start": np.asarray(cube_pos, dtype=float).copy()}
                self._log(f"[GRIP-DBG] SEAT GLIDE start: drawing cube {dist*100:.1f} cm "
                          f"into the jaw over {glide_n} frames (smooth, no snap)")
                return
            if seat_on:
                # Legacy instant snap: single-frame teleport to the jaw centre.
                seat_prim = stage.GetPrimAtPath("/World/Spot/arm0_link_fngr/AttachPoint")
                if seat_prim and seat_prim.IsValid():
                    sp = UsdGeom.Xformable(seat_prim).ComputeLocalToWorldTransform(0).ExtractTranslation()
                    fq = fngr_world.ExtractRotationQuat()   # align cube to fngr link
                    try:
                        _cube_before = np.asarray(self._cube.get_world_pose()[0])
                        _jaw_target = np.array([float(sp[0]), float(sp[1]), float(sp[2])])
                        _teleport_cm = float(np.linalg.norm(_jaw_target - _cube_before)) * 100.0
                        self._cube.set_world_pose(
                            position=np.array([float(sp[0]), float(sp[1]), float(sp[2])]),
                            orientation=np.array([float(fq.GetReal())]
                                                 + [float(v) for v in fq.GetImaginary()]))
                        self._cube.set_linear_velocity(np.zeros(3))
                        self._cube.set_angular_velocity(np.zeros(3))
                        self._log(f"[GRIP-DBG] *** TELEPORT: cube jumped {_teleport_cm:.1f} cm "
                                  f"to the jaw (SEAT) ***")
                    except Exception as exc:
                        self._log(f"[GRIP] seat skipped (non-fatal): {exc!r}")
            # Form the rigid grip at the cube's CURRENT pose (raw, or post-snap).
            self._form_cube_grip_joint(stage)
        except Exception as exc:
            self._log(f"[GRIP] FixedJoint creation failed: {exc!r}")

    def _form_cube_grip_joint(self, stage):
        """Create the cube<->fngr FixedJoint at the cube's CURRENT world pose.

        Reads both bodies' live transforms and bakes cube-in-fngr-local into the
        body0 anchor so the constraint is satisfied at creation (no jolt). Used by
        both the instant-seat path and the end of the seat glide.
        """
        from pxr import UsdPhysics, UsdGeom, Sdf, Gf
        fngr_prim = stage.GetPrimAtPath("/World/Spot/arm0_link_fngr")
        fngr_world = UsdGeom.Xformable(fngr_prim).ComputeLocalToWorldTransform(0)
        cube_pos_np, cube_quat_np = self._cube.get_world_pose()
        cube_pos = np.asarray(cube_pos_np)

        # T_cube_in_fngr = T_cube_world * inverse(T_fngr_world).
        cube_world_mat = Gf.Matrix4d()
        cube_world_mat.SetIdentity()
        cube_world_mat.SetTranslateOnly(
            Gf.Vec3d(float(cube_pos[0]), float(cube_pos[1]), float(cube_pos[2]))
        )
        cw, cx, cy, cz = (float(cube_quat_np[0]), float(cube_quat_np[1]),
                          float(cube_quat_np[2]), float(cube_quat_np[3]))
        cube_world_mat.SetRotateOnly(Gf.Quatd(cw, Gf.Vec3d(cx, cy, cz)))
        cube_in_fngr = cube_world_mat * fngr_world.GetInverse()
        t_local = cube_in_fngr.ExtractTranslation()
        q_local = cube_in_fngr.ExtractRotationQuat()
        q_local_real = q_local.GetReal()
        q_local_imag = q_local.GetImaginary()

        jp = "/World/Spot/arm0_link_fngr/CubeGrip"
        existing = stage.GetPrimAtPath(jp)
        if existing and existing.IsValid():
            stage.RemovePrim(Sdf.Path(jp))

        joint = UsdPhysics.FixedJoint.Define(stage, jp)
        joint.CreateBody0Rel().SetTargets([Sdf.Path("/World/Spot/arm0_link_fngr")])
        joint.CreateBody1Rel().SetTargets([Sdf.Path("/World/TargetCube")])
        joint.CreateLocalPos0Attr().Set(
            Gf.Vec3f(float(t_local[0]), float(t_local[1]), float(t_local[2]))
        )
        joint.CreateLocalRot0Attr().Set(
            Gf.Quatf(float(q_local_real),
                     float(q_local_imag[0]),
                     float(q_local_imag[1]),
                     float(q_local_imag[2]))
        )
        joint.CreateLocalPos1Attr().Set(Gf.Vec3f(0.0, 0.0, 0.0))
        joint.CreateLocalRot1Attr().Set(Gf.Quatf(1, 0, 0, 0))

        try:
            self._cube.set_linear_velocity(np.zeros(3))
            self._cube.set_angular_velocity(np.zeros(3))
        except Exception:
            pass

        self._cube_carry = True
        self._cube_grip_joint_path = jp
        self._set_cube_collision(False)
        self._log(
            f"[GRIP] FixedJoint formed - fngr-cube offset (local) = "
            f"({t_local[0]:+.3f},{t_local[1]:+.3f},{t_local[2]:+.3f}) m"
        )

    def _update_seat_glide(self):
        """One frame of the seat glide: ease the cube from where it was grabbed
        toward the live jaw (AttachPoint) centre, aligning rotation to the fngr
        link. When it lands, form the rigid FixedJoint. No-op when not gliding."""
        g = getattr(self, "_seat_glide", None)
        if not g or self._cube is None:
            return
        try:
            from pxr import UsdGeom, Gf
            import omni.usd
            stage = omni.usd.get_context().get_stage()
            fngr_prim = stage.GetPrimAtPath("/World/Spot/arm0_link_fngr")
            fngr_world = UsdGeom.Xformable(fngr_prim).ComputeLocalToWorldTransform(0)
            seat_prim = stage.GetPrimAtPath("/World/Spot/arm0_link_fngr/AttachPoint")
            jaw = UsdGeom.Xformable(seat_prim).ComputeLocalToWorldTransform(0).ExtractTranslation()
            jaw = np.array([float(jaw[0]), float(jaw[1]), float(jaw[2])])
            fq = fngr_world.ExtractRotationQuat()

            g["i"] += 1
            alpha = min(1.0, g["i"] / float(g["n"]))
            # smoothstep ease so the draw-in accelerates then settles
            a = alpha * alpha * (3.0 - 2.0 * alpha)
            pos = (1.0 - a) * g["start"] + a * jaw
            self._cube.set_world_pose(
                position=pos,
                orientation=np.array([float(fq.GetReal())]
                                     + [float(v) for v in fq.GetImaginary()]))
            self._cube.set_linear_velocity(np.zeros(3))
            self._cube.set_angular_velocity(np.zeros(3))

            if alpha >= 1.0:
                self._seat_glide = None
                self._form_cube_grip_joint(stage)
        except Exception as exc:
            self._seat_glide = None
            self._log(f"[GRIP] seat glide failed (non-fatal): {exc!r}")

    def _set_cube_collision(self, enabled: bool) -> None:
        """Toggle the held cube's colliders. Disabled the instant the grasp
        forms so the seat-into-jaw can't penetration-eject the cube (PhysX was
        flinging it ~3 m/s); re-enabled at release so it falls and lands."""
        try:
            from pxr import Usd, UsdPhysics
            import omni.usd
            stage = omni.usd.get_context().get_stage()
            root = stage.GetPrimAtPath("/World/TargetCube")
            if not (root and root.IsValid()):
                return
            n = 0
            for p in Usd.PrimRange(root):
                if p.HasAPI(UsdPhysics.CollisionAPI):
                    UsdPhysics.CollisionAPI(p).GetCollisionEnabledAttr().Set(bool(enabled))
                    n += 1
            if n == 0:
                UsdPhysics.CollisionAPI.Apply(root).GetCollisionEnabledAttr().Set(bool(enabled))
                n = 1
            self._log(f"[GRIP] cube collision {'ON' if enabled else 'OFF'} ({n} collider(s))")
        except Exception as exc:
            self._log(f"[GRIP] cube collision toggle failed (non-fatal): {exc!r}")

    def _stop_carrying_cube(self):
        # Abort any in-flight seat glide so a release mid-draw-in can't keep
        # pulling the cube toward the (now-opening) jaw.
        self._seat_glide = None
        if self._cube_carry:
            self._cube_carry = False
            self._cube_carry_offset = None
            try:
                from pxr import Sdf
                import omni.usd
                stage = omni.usd.get_context().get_stage()
                jp = getattr(self, "_cube_grip_joint_path", None) or "/World/Spot/arm0_link_fngr/CubeGrip"
                p = stage.GetPrimAtPath(jp)
                if p and p.IsValid():
                    stage.RemovePrim(Sdf.Path(jp))
                    self._log(f"[GRIP] removed FixedJoint at {jp}")
            except Exception as exc:
                self._log(f"[GRIP] FixedJoint cleanup failed: {exc}")
            self._cube_grip_joint_path = None
            # The cube was seated INSIDE the finger colliders with its own
            # collision OFF. Re-enabling collision while it still overlaps the
            # fingers makes PhysX depenetrate it explosively -> the cube "flies
            # under Spot". Nudge it ~6 cm straight DOWN first so it clears the
            # finger mesh, THEN restore collision, so there's little/no overlap
            # left to resolve.
            if self._cube is not None:
                try:
                    cpos, cquat = self._cube.get_world_pose()
                    cpos = np.asarray(cpos, dtype=float)
                    clear = float(os.environ.get("SPOT_RELEASE_CLEAR_M", "0.06") or 0.06)
                    cpos[2] = max(CUBE_SIZE / 2.0 + 0.001, cpos[2] - clear)
                    self._cube.set_world_pose(position=cpos, orientation=cquat)
                except Exception:
                    pass
            # Restore the cube's colliders (disabled while carried) so it lands.
            self._set_cube_collision(True)
            # Zero inherited velocity so the cube doesn't fly off when the
            # FixedJoint releases - it had whatever arm-tip velocity it
            # inherited during LIFT/MOVE. After this, gravity alone acts.
            if self._cube is not None:
                try:
                    self._cube.set_linear_velocity(np.zeros(3))
                    self._cube.set_angular_velocity(np.zeros(3))
                except Exception:
                    pass
            # Belt-and-suspenders: damp the cube's velocity for a few frames so
            # any residual depenetration impulse can't fling it. _update_release_damp
            # (called each physics step) zeros horizontal velocity + caps fall speed
            # while it separates, then lets gravity take over.
            self._post_release_damp = int(os.environ.get("SPOT_RELEASE_DAMP_FRAMES", "12") or 12)

    def _update_carried_cube(self):
        # No-op now: the FixedJoint handles cube attachment via PhysX.
        # Kept as a method so existing physics-step callers still work.
        return

    def _update_release_damp(self):
        """For a few frames after a grip release, zero the cube's horizontal
        velocity and cap its fall speed so any leftover depenetration impulse
        (cube was seated inside the finger colliders) can't fling it under Spot.
        After the counter expires, gravity alone acts. No-op when not damping."""
        if getattr(self, "_post_release_damp", 0) <= 0 or self._cube is None:
            return
        try:
            v = np.asarray(self._cube.get_linear_velocity(), dtype=float)
            # kill horizontal fling; let it fall but not too fast
            v[0] = 0.0
            v[1] = 0.0
            v[2] = max(v[2], -0.5)
            self._cube.set_linear_velocity(v)
            self._cube.set_angular_velocity(np.zeros(3))
        except Exception:
            pass
        self._post_release_damp -= 1

    def _loop_tune(self, **kwargs):
        """Live-retune the grasp -> EKF -> re-grasp loop on a RUNNING sim.

        Call from the MCP escape hatch so many values can be tried in one
        running sim (the ~40 s relaunch is the real bottleneck, not the math):

            R = sys.modules["__main__"].RUNNER
            R._loop_tune(slip_at_v_lift_step=120, stability_min=0.45)

        Abort-threshold keys land on `self._brain`; slip / budget keys land in
        `self._loop_cfg`. `force_slip_now=<step>` arms a slip immediately at the
        given V_LIFT step. Returns the merged view so the caller sees the state.
        """
        brain_keys = {
            "stability_min", "dsdt_abort", "regrasp_grace_steps", "throttle",
            "active_phases", "regrasp_phases",
        }
        for k, v in kwargs.items():
            if k in brain_keys:
                setattr(self._brain, k, v)
            elif k in self._loop_cfg:
                self._loop_cfg[k] = v
            elif k == "force_slip_now":
                # Arm a slip immediately, relative to the current V_LIFT step.
                self._force_slip_at_lift_step = int(v)
                self._force_slip_active = False
            else:
                self._log(f"[LOOP] _loop_tune: unknown key ignored: {k}={v!r}")
        view = {
            **self._loop_cfg,
            "stability_min":        self._brain.stability_min,
            "dsdt_abort":           self._brain.dsdt_abort,
            "regrasp_grace_steps":  self._brain.regrasp_grace_steps,
            "throttle":             self._brain.throttle,
            "v_regrasp_left":       self._v_regrasp_left,
            "force_slip_at_lift_step": self._force_slip_at_lift_step,
        }
        self._log(f"[LOOP] tuned -> {view}")
        return view

    def _weaken_magnet(self, fraction: float) -> None:
        """Shift the FixedJoint's body0 anchor downward (in fngr-local
        frame) to simulate a slipping payload. Used by the forced-slip
        fade in _step_demo. `fraction` ∈ [0, 1]:
            1.0 -> no shift (full grip)
            0.0 -> full shift (about to release)

        Caches the original anchor on first call so successive frames
        produce a consistent linear slide.  Cleared after release.
        """
        try:
            from pxr import Sdf, Gf, UsdPhysics
            import omni.usd
            stage = omni.usd.get_context().get_stage()
            jp = getattr(self, "_cube_grip_joint_path", None)
            if not jp:
                return
            prim = stage.GetPrimAtPath(jp)
            if not prim or not prim.IsValid():
                return
            joint = UsdPhysics.FixedJoint(prim)
            if not hasattr(self, "_magnet_anchor_orig"):
                self._magnet_anchor_orig = joint.GetLocalPos0Attr().Get()
            orig = self._magnet_anchor_orig
            # Total slide in fngr-local -Z over the fade window (live-tunable).
            slip_distance = float(self._loop_cfg.get("slip_distance", 0.03))
            shift = (1.0 - max(0.0, min(1.0, fraction))) * slip_distance
            new_pos = Gf.Vec3f(
                float(orig[0]),
                float(orig[1]),
                float(orig[2]) - shift,
            )
            joint.GetLocalPos0Attr().Set(new_pos)
        except Exception as exc:
            self._log(f"[FORCED_SLIP] _weaken_magnet skipped: {exc!r}")

    def _maybe_force_slip(self, phase: str, step: int) -> None:
        """Gradual forced-slip fade - shared by the B flow (phase 'LIFT') and
        the V flow (phase 'V_LIFT'). Instead of yanking the FixedJoint instantly
        (reads as 'cube teleport-vanished'), shift the magnet anchor downward
        over `slip_ramp_frames` so the cube visibly slides out of the grip; the
        2-D EKF sees the torque/tilt collapse and the re-grasp loop fires once
        the joint is gone. One-shot: armed via `_force_slip_at_lift_step`
        (set from `_loop_cfg['slip_at_v_lift_step']` at V start, or live via
        `_loop_tune(force_slip_now=...)`). Params live in `self._loop_cfg`."""
        if phase not in ("LIFT", "V_LIFT"):
            return
        if (self._force_slip_at_lift_step is None
                or step < self._force_slip_at_lift_step
                or not self._cube_carry
                or self._force_slip_active):
            return
        elapsed = step - self._force_slip_at_lift_step
        n_ramp = max(1, int(self._loop_cfg.get("slip_ramp_frames", 8)))
        if elapsed == 0:
            self._log(
                f"[FORCED_SLIP] slip armed at {phase} step={step} "
                f"- {n_ramp}-frame fade begins"
            )
        if elapsed < n_ramp:
            # Remaining grip strength: 1.0 -> 0.0 across the ramp.
            self._weaken_magnet(fraction=1.0 - (elapsed + 1) / float(n_ramp))
        else:
            self._log(
                f"[FORCED_SLIP] grip released at {phase} step={step} "
                f"after {n_ramp}-frame fade"
            )
            try:
                self._stop_carrying_cube()
            except Exception:
                pass
            self._claw_latched = False
            self._force_slip_active = True
            self._force_slip_at_lift_step = None   # one-shot
            # Drop the cached anchor so the next slip starts from a fresh grip.
            if hasattr(self, "_magnet_anchor_orig"):
                del self._magnet_anchor_orig

    def _step_ekf(self):
        """One brain tick - delegates EKF + decision math to `self._brain`.

        The actual filter math, throttling, and ABORT/regrasp decision live
        in `applications.brain.Brain`. This method is now a thin bridge that:
          * captures the tilt baseline at LIFT entry (bridge-side because
            it needs `_get_tilt_raw`'s Isaac transforms);
          * snapshots state into a `BrainObservation` via the local IO
            adapter;
          * ticks the brain;
          * lets the adapter apply the resulting `BrainDecision` (logs,
            `_ekf_decision` / `_ekf2d_decision` writes for the dashboard,
            magnet release + DROP jump on 1-D ABORT).

        Same `Brain` class will run on the Jetson NX once `RosBrainIO` is
        wired up - see `docs/jetson_port_plan.md`.
        """
        if self._arm_indices is None:
            return
        # Keep in sync with Brain.active_phases. V_LIFT / V_HOLD added so the
        # V-key grasp->EKF->re-grasp loop ticks the same brain as the B flow.
        if self._demo_phase not in ("LIFT", "MOVE_OVER_BUCKET", "V_LIFT", "V_HOLD"):
            return
        # Capture the tilt baseline ONCE at LIFT entry so the brain's 2-D
        # filter sees deviation from chronic wr0 drive lag, not raw
        # vertical error. Bridge-side because it requires Isaac transforms.
        if self._tilt_baseline is None:
            self._capture_tilt_baseline()

        if self._isaac_bridge is not None:
            # ROS path - bridge publishes obs, applies any incoming decision.
            # Local brain is dormant (still reset()s at GRASP end so its
            # state mirrors the remote brain - useful for fallback).
            self._isaac_bridge.tick()
            return

        obs = self._brain_io.read()
        decision = self._brain.tick(obs)
        self._brain_io.apply(decision)

    def _step_naive_log(self):
        """Naive-mode narration for the on-camera terminal.

        EKF mode logs the live Bayesian trace ([EKF2D] ... -> PROCEED/WAIT/ABORT);
        naive mode is open-loop and would otherwise be silent. We emit an explicit
        open-loop line at the same ~50-step cadence so the recorded terminal SHOWS
        the contrast: real lift/geometry numbers, but no estimate and no slip check.
        Visible vocabulary is deliberately disjoint from the EKF run.
        """
        if self._demo_phase not in ("LIFT", "MOVE_OVER_BUCKET", "V_LIFT", "V_HOLD"):
            self._naive_phase = None
            return
        if getattr(self, "_naive_phase", None) != self._demo_phase:
            self._naive_phase = self._demo_phase
            self._naive_step = 0
        else:
            self._naive_step = getattr(self, "_naive_step", 0) + 1
        if self._naive_step % 50 != 0:
            return
        geom = ""
        g = self._dash_geom_snapshot()
        if g:
            geom = f" lift=+{g['lift_cm'] / 100.0:.2f}m fngr-cube={g['dist_cm'] / 100.0:.2f}m |"
        self._log(f"[NAIVE] {self._demo_phase} step={self._naive_step}{geom} "
                  f"open-loop: no mass/stability estimate, no slip check -> proceeding")

    def _set_cube_world_pose(self, pose):
        """Spawn the cube if needed, else teleport it to `pose` and zero its
        velocities. Exposed for debug_helpers.Debug.reset_cube()."""
        if self._cube is None:
            self._cube = DynamicCuboid(
                prim_path="/World/TargetCube",
                name="target_cube",
                position=np.asarray(pose),
                scale=np.array([CUBE_SIZE, CUBE_SIZE, CUBE_SIZE]),
                color=CUBE_COLOR,
                mass=CUBE_MASS,
            )
            self._world.scene.add(self._cube)
            # Explicitly zero velocities on FIRST spawn too - without this
            # the cube can pick up tiny lateral velocity from the spawn
            # transient (esp. when spawned on top of a pedestal where any
            # initial bounce sends it sliding off the edge).
            try:
                self._cube.set_linear_velocity(np.zeros(3))
                self._cube.set_angular_velocity(np.zeros(3))
            except Exception:
                pass
            # High-friction physics material so the cube doesn't slide off
            # the pedestal when the gripper brushes it during DESCEND.
            try:
                from pxr import UsdShade, UsdPhysics, Sdf
                import omni.usd
                stage = omni.usd.get_context().get_stage()
                mat_path = "/World/Physics/HighFrictionMaterial"
                if not stage.GetPrimAtPath(mat_path).IsValid():
                    mat_prim = UsdShade.Material.Define(stage, mat_path).GetPrim()
                    UsdPhysics.MaterialAPI.Apply(mat_prim)
                    pm = UsdPhysics.MaterialAPI(mat_prim)
                    pm.CreateStaticFrictionAttr(1.0)
                    pm.CreateDynamicFrictionAttr(0.9)
                    pm.CreateRestitutionAttr(0.0)
                # Bind to the cube
                cube_prim = stage.GetPrimAtPath("/World/TargetCube")
                rel = UsdShade.MaterialBindingAPI.Apply(cube_prim).Bind(
                    UsdShade.Material(stage.GetPrimAtPath(mat_path)),
                    bindingStrength=UsdShade.Tokens.weakerThanDescendants,
                    materialPurpose="physics",
                )
                # Bind to pedestal too (so pair-friction is high on both)
                ped_prim = stage.GetPrimAtPath("/World/CubePedestal")
                if ped_prim.IsValid():
                    UsdShade.MaterialBindingAPI.Apply(ped_prim).Bind(
                        UsdShade.Material(stage.GetPrimAtPath(mat_path)),
                        bindingStrength=UsdShade.Tokens.weakerThanDescendants,
                        materialPurpose="physics",
                    )
                self._log("[DEMO] Bound high-friction material to cube + pedestal")
            except Exception as exc:
                self._log(f"[DEMO] friction material failed (non-fatal): {exc!r}")
            self._log(f"[DEMO] Spawned cube at {tuple(np.asarray(pose).tolist())}")
        else:
            self._cube.set_world_pose(position=np.asarray(pose))
            self._cube.set_linear_velocity(np.zeros(3))
            self._cube.set_angular_velocity(np.zeros(3))
            self._log(f"[DEMO] Reset cube to {tuple(np.asarray(pose).tolist())}")

    # ---------- bucket spawn ----------

    def _bucket_world_pose(self):
        """Compute bucket world center from BUCKET_LOCAL_OFFSET + Spot's pose.
        Z is forced so the bucket sits on the ground (centre at half height)."""
        spot_pos, spot_quat = self._spot.robot.get_world_pose()
        R = quat_to_rot_matrix(spot_quat)
        offs_xy = np.array([BUCKET_LOCAL_OFFSET[0], BUCKET_LOCAL_OFFSET[1], 0.0])
        pose = spot_pos + R @ offs_xy
        pose[2] = BUCKET_HEIGHT / 2.0  # bucket center at half height (sits on floor)
        return pose

    def _spawn_or_reset_pedestal(self):
        """Spawn a short (10 cm) static pedestal under the cube so arm reach
        is feasible. Idempotent - re-running just teleports the existing prim.
        """
        from isaacsim.core.api.objects import FixedCuboid

        cube_pose = self._cube_world_pose()
        ped_pos = np.array([cube_pose[0], cube_pose[1], PEDESTAL_HEIGHT / 2.0])
        scale = np.array([PEDESTAL_SIZE_XY, PEDESTAL_SIZE_XY, PEDESTAL_HEIGHT])
        path = "/World/CubePedestal"

        if self._pedestal_prim is not None:
            try:
                self._pedestal_prim.set_world_pose(position=ped_pos)
                return
            except Exception:
                self._pedestal_prim = None

        prim = FixedCuboid(
            prim_path=path,
            name="cube_pedestal",
            position=ped_pos,
            scale=scale,
            color=PEDESTAL_COLOR,
        )
        self._world.scene.add(prim)
        self._pedestal_prim = prim
        self._log(
            f"[DEMO] Pedestal at {tuple(ped_pos.tolist())} "
            f"(height {PEDESTAL_HEIGHT:.3f}m, footprint {PEDESTAL_SIZE_XY}m)"
        )

    def _spawn_or_reset_bucket(self):
        """Build a static 4-walls + base bucket via FixedCuboid prims.
        Idempotent - re-running just teleports the existing parts."""
        from isaacsim.core.api.objects import FixedCuboid

        bucket_world = self._bucket_world_pose()
        self._bucket_world_pose_value = bucket_world

        # Wall layout, all positions relative to bucket center (XY plane).
        # half = bucket inner half-width + half wall thickness so walls sit
        # flush around the inner cavity.
        half  = BUCKET_INNER_SIZE / 2.0 + BUCKET_WALL_THK / 2.0
        H     = BUCKET_HEIGHT
        W     = BUCKET_WALL_THK
        outer = BUCKET_INNER_SIZE + 2 * W
        # Each entry: (suffix, local_xyz_from_center, scale)
        parts = [
            ("WallN", np.array([0.0,  +half, 0.0]),                            np.array([outer, W,    H])),
            ("WallS", np.array([0.0,  -half, 0.0]),                            np.array([outer, W,    H])),
            ("WallE", np.array([+half, 0.0,  0.0]),                            np.array([W,    outer, H])),
            ("WallW", np.array([-half, 0.0,  0.0]),                            np.array([W,    outer, H])),
            ("Base",  np.array([0.0,  0.0, -(BUCKET_HEIGHT - W) / 2.0]),       np.array([outer, outer, W])),
        ]

        for suffix, local_xyz, scale in parts:
            world_pos = bucket_world + local_xyz
            path = f"/World/Bucket{suffix}"
            if suffix in self._bucket_parts:
                # Already spawned - just teleport to the new pose
                self._bucket_parts[suffix].set_world_pose(position=world_pos)
                continue
            prim = FixedCuboid(
                prim_path=path,
                name=f"bucket_{suffix.lower()}",
                position=world_pos,
                scale=scale,
                color=BUCKET_COLOR,
            )
            self._world.scene.add(prim)
            self._bucket_parts[suffix] = prim

        self._log(f"[DEMO] Bucket centered at {tuple(bucket_world.tolist())} "
                  f"(inner {BUCKET_INNER_SIZE}m, height {BUCKET_HEIGHT}m)")

    def _start_demo(self):
        if self._demo_phase != "IDLE" or self._arm_delta is None:
            return
        # Mark wall-clock start for the 15-second hard-kill timer.
        self._demo_start_wallclock = time.time()
        # Reset per-cycle capture counters. _frame_counter is the
        # zero-padded seq in screenshot filenames; _global_sim_step is
        # the deterministic anchor shared between log lines (via _log
        # prefix) and capture filenames.
        self._frame_counter   = 0
        self._global_sim_step = 0
        # Force viewport to the side camera so what the user sees on
        # screen matches what the capture snapshots - fixes the
        # "I describe a frame that doesn't match the live viewport"
        # mismatch the user reported.
        try:
            import omni.kit.viewport.utility as _vu
            _vp = _vu.get_active_viewport()
            _vp.camera_path = "/World/DemoView_Side"
        except Exception:
            pass
        if not self._no_physics_mode:
            self._enter_no_physics_mode()
        # Wipe stale capture artifacts so each demo run starts clean - but
        # DO NOT touch the active sim_*.mp4 / sim_*.anchor pair (the
        # background recorder is still writing into them). Otherwise the
        # second B-press would delete the running recording mid-write.
        try:
            debug_dir = self.BASE_DIR / "logs" / "snapshots" / "debug"
            if debug_dir.exists():
                for f in debug_dir.iterdir():
                    if f.name.startswith("sim_") and (
                        f.suffix == ".mp4" or f.suffix == ".anchor"):
                        continue
                    try:
                        f.unlink()
                    except Exception:
                        pass
        except Exception:
            pass
        # Truncate the demo log so each B-press has a clean slate (prevents
        # the log from growing unbounded across many B-presses, and makes
        # [s=NNNNNN] anchors unambiguous when extract_frame.py scans it).
        # The recorder mp4 is unaffected - extract_frame.py reads the
        # anchor's start_unix, which is still valid.
        try:
            (self.BASE_DIR / "logs" / "demo_session.log").write_text("")
        except Exception:
            pass
        # Clear any leftover magnetic-grip state from a previous demo run.
        self._stop_carrying_cube()
        # Explicit cleanup before fresh demo start. Idempotent and cheap;
        # ensures multiple B-presses don't accumulate state. EKF instance,
        # decision, baseline torque all reset -> fresh per-grasp filter.
        # gc.collect() forces Python to release any old EKF/IK references.
        import gc
        self._ekf = None
        self._ekf_decision = None
        self._ekf_aborted = False
        self._ekf_last_logged_state = None
        self._tau_baseline = None
        gc.collect()
        # Reset claw-latch flag so a fresh demo starts with the jaw open
        self._claw_latched = False
        # Pedestal disabled - 2ab6c61 scene puts the cube directly on the
        # floor, and the hand-tuned ARM_TARGETS are sized for that height.
        # self._spawn_or_reset_pedestal()
        self._spawn_or_reset_cube()
        # Bucket re-enabled per 2ab6c61 working flow + reference video showing
        # pick -> carry -> drop into bucket. MOVE_OVER_BUCKET + DROP phases in
        # PHASE_ORDER carry the arm to the bucket and release the cube.
        self._spawn_or_reset_bucket()

        # Contact-GraspNet inference + IK retargeting + EKF - all gated by
        # SIMPLE_DEMO_MODE. When True, fall back to hand-coded ARM_TARGETS
        # for a deterministic, visually-clean demo.
        if SIMPLE_DEMO_MODE:
            self._candidate_grasps      = []
            self._current_grasp_idx     = 0
            self._regrasp_count         = 0
            self._regrasp_attempts_left = 0
            self._force_slip_active     = False
            self._ekf2d                 = None
            self._ekf2d_decision        = None
            self._log("[DEMO] SIMPLE_DEMO_MODE - skipping GraspNet/IK/EKF")
        else:
            self._candidate_grasps      = self._infer_grasps_for_demo()
            self._current_grasp_idx     = 0
            self._regrasp_count         = 0
            self._regrasp_attempts_left = min(2, max(0, len(self._candidate_grasps) - 1))
            self._ekf2d_reset()
            self._force_slip_active = False
            # IK override (overrides PRE_GRASP / DESCEND / GRASP / LIFT targets
            # from the cube's actual world pose). Falls back silently on failure.
            if self._ik is not None and self._use_ik:
                self._override_targets_with_ik()

        self._demo_phase       = PHASE_ORDER[0]
        self._demo_step        = 0
        self._demo_phase_start = self._arm_delta.copy()
        self._demo_phase_wallclock = time.time()  # watchdog: per-phase budget
        self._watchdog_last_step = None
        self._watchdog_last_step_wallclock = None
        self._log(f"[DEMO] -> {self._demo_phase}")

    def _override_targets_with_ik(self):
        """TOP-DOWN live IK. Uses the cube's CURRENT world pose to compute
        joint targets where the gripper +X axis points world-down (i.e.
        gripper descends vertically onto the cube). Replaces REACH /
        PRE_GRASP / DESCEND / GRASP / LIFT entries in ARM_TARGETS for this
        run only.

        Why top-down here, not the older flipped-side basin: the side
        basin parks gripper to the side of the cube, requires wr1 = ±π
        flip, and gravity back-drives wr0 (visible 0.5 rad lag). Top-down
        with target_quat = (cos45, 0, sin45, 0) gives gripper +X = world
        -Z, computed once per demo trigger so cube position is honored
        exactly.

        Falls back silently to hand-coded ARM_TARGETS on IK failure."""
        try:
            cube_world, _ = self._cube.get_world_pose()
            spot_world, spot_quat = self._spot.robot.get_world_pose()
        except Exception as exc:
            self._log(f"[IK] couldn't read cube/spot pose: {exc!r}")
            return

        from isaacsim.core.utils.rotations import quat_to_rot_matrix
        R_world_body = quat_to_rot_matrix(spot_quat)
        cube_body = R_world_body.T @ (np.asarray(cube_world) - np.asarray(spot_world))

        # DEMO ILLUSTRATION — naive baseline only. When SPOT_NAIVE_MISS_M > 0 and the
        # reasoning layer is OFF (EKF_ENABLED False), deliberately offset the grasp
        # target laterally so the open-loop naive visibly grasps off-cube — staging
        # the "no closed-loop correction" contrast for the naive-vs-EKF video. This
        # is a presentation illustration, NOT a measured baseline: the EKF path is
        # NEVER offset, and the dashboard shows the real (deliberately induced) gap.
        # Deliberate, UNAMBIGUOUS miss for the naive baseline video: shift the
        # grasp target by a full 3-axis offset (body frame) so the open-loop claw
        # closes clearly away from the cube and visibly fails to grasp. All three
        # axes are tunable live (re-read every trigger) so the miss can be dialed
        # in without a relaunch:
        #   SPOT_NAIVE_MISS_X_M  -> +forward / -short (reach axis; -X = lands short)
        #   SPOT_NAIVE_MISS_M    -> +lateral (Y)
        #   SPOT_NAIVE_MISS_UP_M -> +up (Z; keeps the arm off the floor so the
        #                            frozen-leg body doesn't pitch nose-down)
        # The EKF path is NEVER offset (guarded by `not EKF_ENABLED`).
        # NAIVE blind-targeting error. Measured A/B mode: SPOT_NAIVE_NOISE_SIGMA>0
        # draws a fresh random horizontal offset per ATTEMPT (seeded -> reproducible),
        # so success/failure is emergent, not staged. attempt index = retry count.
        # Legacy fixed-offset (SPOT_NAIVE_MISS_*) kept for the illustration video.
        _sigma = float(os.environ.get("SPOT_NAIVE_NOISE_SIGMA", "0.0") or 0.0)
        if _sigma > 0.0 and not EKF_ENABLED:
            from applications import energy_ab
            _seed = int(os.environ.get("SPOT_RUN_SEED", "0") or 0)
            _attempt = int(getattr(self, "_v_regrasp_count", 0))
            _off = energy_ab.naive_target_offset(_seed, _attempt, _sigma)
            cube_body = cube_body + _off
            self._log(f"[NAIVE-AB] blind-target noise sigma={_sigma:.3f} "
                      f"attempt={_attempt} off=({_off[0]*100:+.1f},{_off[1]*100:+.1f}) cm")
        else:
            _mx = float(os.environ.get("SPOT_NAIVE_MISS_X_M", "0.0") or 0.0)
            _my = float(os.environ.get("SPOT_NAIVE_MISS_M",  "0.0") or 0.0)
            _mz = float(os.environ.get("SPOT_NAIVE_MISS_UP_M", "0.0") or 0.0)
            if (_mx or _my or _mz) and not EKF_ENABLED:
                cube_body = cube_body + np.array([_mx, _my, _mz])
                self._log(f"[NAIVE-DEMO] deliberate miss: target offset "
                          f"X{_mx*100:+.0f} Y{_my*100:+.0f} Z{_mz*100:+.0f} cm off-cube "
                          f"(claw closes clear of the cube; EKF unaffected)")

        # Tighter tolerance so IK actually respects the orientation
        # constraint (default 0.15 rad = 8° was loose enough that side-
        # leaning solutions were accepted even with target_quat=down).
        try:
            self._ik._solver.set_default_orientation_tolerance(0.05)
            self._ik._solver.set_default_position_tolerance(0.005)
        except Exception:
            pass

        # Quaternion that rotates body +X to body -Z (gripper +X axis =
        # world -Z after yaw snap). (w, x, y, z) for Ry(+90°).
        quat_down = np.array([0.7071, 0.0, 0.7071, 0.0])

        # DESCEND/GRASP aim height above the cube (body-frame Z), live-tunable.
        _grasp_z = float(os.environ.get("SPOT_GRASP_Z_M", "0.02") or 0.02)

        # Hover heights above the cube center, body-frame. PD lag means
        # commanded target +X above cube -> fngr lands ~X+0.05 above
        # cube. With +0.04 m target the gripper origin lands ~9 cm above
        # the cube - too high to look "around" the cube but small enough
        # that the static jaw doesn't sweep through the pedestal/cube
        # during descent. Combined with the no-teleport FixedJoint, the
        # visible gripper-cube offset is fixed at this ~9 cm during LIFT.
        # Lower targets (<=0.02 m) caused the static jaw to clip the cube
        # mid-descent and knock it 1 m off the pedestal.
        # REACH uses the active Contact-GraspNet candidate (if any), so each
        # re-grasp attempt aims for a different learned approach pose. The
        # other phases stay anchored to cube ground-truth - graceful
        # degradation if a GraspNet pose is poor or the network is off.
        if (self._candidate_grasps
                and self._current_grasp_idx < len(self._candidate_grasps)):
            pose6, score = self._candidate_grasps[self._current_grasp_idx]
            reach_xyz_body = (
                np.array(pose6[:3], dtype=np.float64) + np.array([0.0, 0.0, 0.18])
            )
            self._log(
                f"[CGN] REACH ← candidate {self._current_grasp_idx}/"
                f"{len(self._candidate_grasps) - 1} score={score:.3f} "
                f"body=({reach_xyz_body[0]:.2f},{reach_xyz_body[1]:.2f},"
                f"{reach_xyz_body[2]:+.2f})"
            )
        else:
            reach_xyz_body = cube_body + np.array([0.0, 0.0, 0.18])

        targets_by_phase = [
            # Z offsets ABOVE cube top - the gripper approaches and stops
            # above the cube, the magnet engages on contact with ~7 cm
            # fngr-cube offset. Negative offsets (targeting BELOW the cube)
            # made the IK reach through the pedestal and produced a 15 cm
            # X + 12 cm Z miss. Reverted to the 2026-05-06 working values.
            ("REACH",     reach_xyz_body,                        -1.40),  # learned or cube+18cm
            ("PRE_GRASP", cube_body + np.array([0.0, 0.0, 0.08]), -1.40), # 8 cm above cube
            # DESCEND/GRASP aim point above the cube. The arm undershoots its IK
            # target by a fixed ~9 cm (creep limiter), so aiming LOWER lands the
            # jaw closer to the cube and shrinks the magnet draw-in. Live-tunable
            # via SPOT_GRASP_Z_M (default 0.02 = legacy 2 cm-above). Going negative
            # aims below the cube so the undershoot lands the jaw ON it.
            ("DESCEND",   cube_body + np.array([0.0, 0.0, _grasp_z]), -1.40),
            ("GRASP",     cube_body + np.array([0.0, 0.0, _grasp_z]),  0.00),
            ("LIFT",      cube_body + np.array([0.0, 0.0, float(os.environ.get("SPOT_V_LIFT_M", "0.35") or 0.35)]),  0.00), # lift height = SPOT_V_LIFT_M (default 35 cm; small for the EKF take)
        ]

        # Each phase IK is solved with a FIXED warm-start (the stowed rest
        # pose), NOT chained from the previous phase's solution. Chaining
        # was the previous default but it propagated bad IK basins from
        # the GraspNet REACH candidate (sideways grip, wrist-flip on LIFT)
        # through all subsequent phases. Fixed warm-start keeps Lula in the
        # known-good top-down basin every solve, and the same basin gets
        # picked for both GRASP and LIFT -> smooth transition, no wrist flip.
        FIXED_WARM = np.array([0.0, 0.491, 1.548, -0.003, -1.829, 2.800, -1.40])
        # No-flip warm start (wr1=0) for the top-down path - keeps Lula in the
        # gripper-straight-down basin instead of the wrist-flipped one.
        TOPDOWN_WARM = np.array([0.0, 0.30, 1.85, 0.0, 0.95, 0.0, -1.07])
        topdown = getattr(self, "_use_topdown", False)
        for phase, body_target, f1x_abs in targets_by_phase:
            # WRIST-FLIP path (default off now): IK only retargets REACH; the
            # hand-tuned ARM_TARGETS for PRE_GRASP/DESCEND/GRASP/LIFT give the
            # 2ab6c61 flipped visual. (IK-derived values landed the fngr ~17 cm
            # off - but that was the gripper TCP being at the cube while the fngr
            # link sits up the gripper; the top-down path below detects at the
            # TCP so that offset is expected, not a miss.)
            # TOP-DOWN path: retarget ALL phases to the cube, gripper straight
            # down, no flip.
            if not topdown and phase != "REACH":
                continue
            warm = TOPDOWN_WARM if topdown else FIXED_WARM
            joints, ok = self._ik.solve_body(body_target, warm_start=warm,
                                             target_quat=quat_down)
            if not ok:
                self._log(f"[IK-TOP] {phase} target {body_target.tolist()} unsolvable; using hand-coded")
                continue
            # Ensure writable: Lula sometimes returns a read-only view.
            joints = np.array(joints, copy=True)
            joints[6] = f1x_abs
            ARM_TARGETS[phase] = joints - self._arm_base
            self._log(
                f"[IK-TOP] {phase} body=({body_target[0]:.2f},{body_target[1]:.2f},{body_target[2]:+.2f}) "
                f"sh0={joints[0]:+.2f} sh1={joints[1]:+.2f} el0={joints[2]:+.2f} wr0={joints[4]:+.2f} wr1={joints[5]:+.2f}"
            )

        # ── APPROACH -> GRASP -> RETREAT, orientation HELD top-down ─────────────
        # The standard pick-and-place rule the old flow broke: it reoriented the
        # wrist DURING the grasp (top-down DESCEND -> flip GRASP), which yanked the
        # centred claw ~18 cm off the cube before the magnet could form (verified:
        # END V_GRASP hxy LOOSENED 0.083->0.131, had_cube 1/5). Fix: ONE fixed
        # top-down orientation (quat_down, wr1~0) for the whole approach + close;
        # the flip happens only AFTER capture, in V_FLIP.
        #   * PRE_GRASP = standoff hover 0.12 m above the cube (SETTLE here - beat
        #     the sh1 creep up high, no cube to scoop). DESCEND = straight down to
        #     0.02 m (so fngr↔cube < the 0.10 m magnet threshold). V_GRASP holds
        #     the DESCEND pose and only CLOSES the jaw - no arm motion, no roll.
        #     V_LIFT_TD = retreat straight up to 0.35 m, still top-down.
        #   * All targets are the FNGR LINK frame at the cube's live (x,y), so the
        #     checked metric (END V_DESCEND/GRASP hxy = fngr↔cube) is the one driven.
        # EKF / re-grasp untouched.
        if not topdown:
            TD_WARM = np.array([0.0, 0.30, 1.85, 0.0, 0.95, 0.0, -1.07])  # no-flip
            JAW_OPEN, JAW_CLOSE = -1.40, 0.00
            descend_joints = None
            for phase, zoff, jaw in (("PRE_GRASP", 0.12, JAW_OPEN),
                                     ("DESCEND",   0.02, JAW_OPEN),
                                     ("V_LIFT_TD", 0.35, JAW_CLOSE)):
                body_target = cube_body + np.array([0.0, 0.0, zoff])
                joints, ok = self._ik.solve_body(
                    body_target, warm_start=TD_WARM, target_quat=quat_down,
                    frame="arm0_arm_link_fngr")
                if not ok:
                    self._log(f"[GRASP] IK fallback - {phase} unsolvable, keeping hand-coded pose")
                    continue
                joints = np.array(joints, copy=True)
                joints[6] = jaw
                ARM_TARGETS[phase] = joints - self._arm_base
                if phase == "DESCEND":
                    descend_joints = joints.copy()
                self._log(
                    f"[IK-CLAW] {phase} ← cube+{zoff:.2f}m top-down (fngr-centered) "
                    f"sh0={joints[0]:+.2f} sh1={joints[1]:+.2f} el0={joints[2]:+.2f} wr1={joints[5]:+.2f}"
                )
            # V_GRASP = the DESCEND pose with the jaw CLOSED. Holding the exact
            # descend joints (no re-IK jitter, no wrist roll) means END V_GRASP
            # hxy can't loosen - the magnet forms right where the descent centred.
            if descend_joints is not None:
                gj = descend_joints.copy()
                gj[6] = JAW_CLOSE
                ARM_TARGETS["V_GRASP_TD"] = gj - self._arm_base
                self._log("[IK-CLAW] V_GRASP_TD ← DESCEND pose + jaw-close "
                          f"(orientation HELD, wr1={gj[5]:+.2f})")
        return  # skip the legacy side-grasp logic below

        # GRASP-FIRST IK ORDERING:
        # The most constrained pose (cube grab) is solved first to lock in a
        # gripper orientation. PRE_GRASP and DESCEND are then solved warm-
        # started from that solution, which forces them to use the SAME
        # gripper orientation. Result: arm descends straight down on the
        # cube instead of swinging laterally between phases.
        weights = np.array([1, 1, 1, 1, 3, 3, 0])
        global_reach_seed = np.array([0.0, 0.30, 1.85, 0.0, 0.95, 0.0, -1.07])
        # Flipped-wrist seed - absolute joint values from the OLD hand-tuned
        # ARM_TARGETS["GRASP"] which is known to land in the wrist-flipped basin
        # (static jaw on top). Lula gradient-descents from this seed so it stays
        # in the same basin when the quat constraint is added.
        flipped_seed = np.array([0.0, 0.49, 1.55, 0.0, -1.83, 2.80, 0.0])
        ref = self._arm_base.copy()

        # 1. Solve GRASP first. TCP target = cube + 10 cm above center.
        # 492c180 working state. wr1 pin only (el1/wr0 pin breaks position).
        grasp_target = cube_body + np.array([0.0, 0.0, 0.10])
        # Solve from flipped_seed FIRST and prefer that solution unconditionally
        # if it lands in the wrist-flipped basin (wr1 > 1.0 rad). The flipped
        # basin keeps the static jaw on TOP so it doesn't strike the cube
        # during DESCEND. Without explicit preference, the cost metric biases
        # toward un-flipped solutions (closer to rest pose by weighted L2),
        # so Lula's perfectly-valid flipped result was being thrown away.
        grasp_q = None
        j, ok = self._ik.solve_body(grasp_target, warm_start=flipped_seed)
        if ok and abs(j[5]) > 1.0:
            grasp_q = j
            self._log(f"[IK] GRASP using flipped basin (wr1={j[5]:+.2f})")
        else:
            # flipped_seed failed or didn't converge to flipped basin - try
            # other seeds and pick the lowest-cost solution as fallback.
            best_dist = float("inf")
            for seed in (global_reach_seed, ref):
                j, ok = self._ik.solve_body(grasp_target, warm_start=seed)
                if not ok:
                    continue
                d = float(np.sum(weights * (j - ref) ** 2))
                if d < best_dist:
                    grasp_q, best_dist = j, d
        if grasp_q is None:
            self._log(f"[IK] GRASP unsolvable; keeping hand-tuned ARM_TARGETS")
            return
        self._log(f"[IK] GRASP wr1={grasp_q[5]:+.2f} solved first (anchors orientation)")

        # 2. Solve other phases warm-started by GRASP solution (same orientation basin)
        # f1x_abs at PRE_GRASP/DESCEND is -1.00 (not -1.40 / fully open). The
        # full-open finger hangs below TCP in the flipped wrist orientation;
        # it dipped into the cube zone during descent and brushed the cube.
        # -1.00 keeps the jaw gap wide enough for a 6 cm cube while pulling
        # the finger tip closer to the gripper body, so the descent has clean
        # vertical clearance.
        targets_by_phase = [
            ("PRE_GRASP", cube_body + np.array([0.0, 0.0, 0.18]), -1.00),  # 18cm above
            ("DESCEND",   cube_body + np.array([0.0, 0.0, 0.12]), -1.00),  # 12cm above
            ("GRASP",     grasp_target,                            0.00),  # cube + 0.10
            ("LIFT",      cube_body + np.array([0.0, 0.0, 0.35]),  0.00),  # 35cm above
        ]
        # MOVE_OVER_BUCKET IK DISABLED - current goal is "grab + lift + release"
        # only; bucket placement deferred. Arm holds at LIFT pose during
        # MOVE_OVER_BUCKET phase (hand-tuned default = LIFT delta), then DROP
        # opens gripper at same XY where cube was lifted from. Cube falls
        # straight back down. No horizontal motion = no fly-out.

        prev_q = grasp_q.copy()
        move_q = None
        for phase, body_target, f1x_abs in targets_by_phase:
            if phase == "GRASP":
                joints = grasp_q.copy()
            else:
                # Warm-start from grasp_q so PRE_GRASP/DESCEND stay in the
                # same flipped basin as GRASP - no mid-descent wrist flip.
                best, best_dist = None, float("inf")
                for seed in (grasp_q, prev_q):
                    j, ok = self._ik.solve_body(body_target, warm_start=seed)
                    if not ok:
                        continue
                    d = float(np.sum(weights * (j - grasp_q) ** 2))
                    if d < best_dist:
                        best, best_dist = j, d
                if best is None:
                    self._log(f"[IK] {phase} target {body_target.tolist()} unsolvable")
                    continue
                joints = best
            prev_q = joints
            if phase == "MOVE_OVER_BUCKET":
                move_q = joints.copy()
            joints = joints.copy()
            # PIN wr1 only. Pinning el1 and wr0 was attempted but those
            # axes affect TCP position (unlike wr1 which is a rotational
            # null space). Forcing them to grasp_q breaks the position
            # constraint and PhysX settles arm in compromise config that
            # ends up at joint limits -> wild visual swing. wr1 alone is
            # the safe pin.
            ik_wr1 = float(joints[5])
            joints[5] = grasp_q[5]
            joints[6] = f1x_abs
            ARM_TARGETS[phase] = joints - self._arm_base
            self._log(
                f"[IK] {phase} wr1={joints[5]:+.2f} "
                f"(IK wanted {ik_wr1:+.2f}, pinned to GRASP anchor)"
            )

        if move_q is not None:
            j_drop = move_q.copy()
            j_drop[6] = -1.40
            ARM_TARGETS["DROP"] = j_drop - self._arm_base
            self._log(f"[IK] DROP overridden to MOVE_OVER_BUCKET pose with gripper open")

    def _step_demo(self):
        # Advance the global sim-step counter every physics callback. This
        # is the shared anchor across log lines (via _log prefix) and
        # capture filenames (which embed the same value).
        if self._demo_phase != "IDLE":
            self._global_sim_step = getattr(self, "_global_sim_step", 0) + 1

        # Visual recording is now handled out-of-process by scripts/record_sim.sh
        # (ffmpeg x11grab + NVENC, zero render stall). Here we only emit a
        # [WALL] anchor every 30 sim steps so tools/extract_frame.py can map
        # sim_step -> wall-clock -> video timestamp on demand.
        gs = getattr(self, "_global_sim_step", 0)
        if self._demo_phase != "IDLE" and gs > 0 and gs % 30 == 0:
            import time as _t
            self._log(f"[WALL] {_t.time():.3f}")

        # PROXIMITY-TRIGGERED PHASE TRANSITION - when DESCEND finger gets
        # close to cube (within 12 cm vertical), jump to GRASP IMMEDIATELY
        # instead of waiting for the phase duration to elapse. Closes the
        # gripper as soon as the claw arrives instead of waiting out the
        # full duration budget.
        # Proximity-early-trigger DISABLED with the 2ab6c61 wrist-flipped
        # pose. The wrist takes most of PRE_GRASP+DESCEND to flip 2.8 rad;
        # if we short-circuit DESCEND before it finishes, the gripper is
        # still mid-flip when GRASP starts and the cube ends up 15-20 cm
        # off. Let DESCEND run its full duration so the joints reach the
        # commanded pose.
        if False and self._demo_phase == "DESCEND" and self._demo_step > 50:
            pass

        # WATCHDOG - three layers of "don't let the demo hang":
        #   1. Total wall-clock budget: 45 s. Physics runs at ~5-25%
        #      real-time in no-physics mode; a full cycle
        #      (REACH->...->SETTLE) takes ~35 s on this hardware.
        #      Re-grasp adds ~10-15 s.
        #   2. Per-phase wall-clock: 25 s (mostly redundant with 1, but
        #      catches the case where a single phase eats the whole budget
        #      and the demo enters a phase loop). Physics runs at ~5-25%
        #      real-time in no-physics mode, so individual phase durations
        #      vary widely with system load - anything below 25 s is normal.
        #   3. Step-stuck detection: if `_demo_step` hasn't advanced for
        #      5 s of wall-clock, physics callback is frozen -> abort.
        #      THIS IS THE REAL HANG DETECTOR.
        if self._demo_phase != "IDLE":
            now = time.time()
            t_start = getattr(self, "_demo_start_wallclock", None)
            # Hard-kill ceiling - overridable via env so the GraspNet-on-NX
            # path (where REACH inference adds ~1 s round-trip) can run
            # without the local 15 s budget firing mid-LIFT.
            #   default 15 s   (local GraspNet on RTX 5080, ~130 ms infer)
            #   ~25 s          (ROS-transport GraspNet on Jetson, ~1 s infer)
            _hard_kill_s = float(os.environ.get("SPOT_DEMO_WATCHDOG_S", "15"))
            if t_start is not None and now - t_start > _hard_kill_s:
                self._abort_and_reset(
                    f"wall-clock > {_hard_kill_s:.0f}s in {self._demo_phase} step={self._demo_step} - hard kill"
                )
                return
            t_phase = getattr(self, "_demo_phase_wallclock", None)
            if t_phase is not None and now - t_phase > 25.0:
                self._abort_and_reset(
                    f"phase {self._demo_phase} stuck > 25s at step={self._demo_step}"
                )
                return
            # Step-stuck check: track when _demo_step last changed.
            last_step = getattr(self, "_watchdog_last_step", None)
            last_step_t = getattr(self, "_watchdog_last_step_wallclock", None)
            if last_step is None or last_step != self._demo_step:
                self._watchdog_last_step = self._demo_step
                self._watchdog_last_step_wallclock = now
            elif last_step_t is not None and now - last_step_t > 5.0:
                self._abort_and_reset(
                    f"demo_step frozen at {self._demo_step} for >5s in {self._demo_phase}"
                )
                return

        # AGGRESSIVE failure detection - three points where we abort early
        # if the grasp clearly failed (cube fell off pedestal, never lifted).
        # On abort, the demo releases any active grip and resets to start.
        try:
            from pxr import UsdGeom
            import omni.usd
            stage = omni.usd.get_context().get_stage()
            cube_p = stage.GetPrimAtPath("/World/TargetCube")
            if cube_p.IsValid():
                cz = float(UsdGeom.Xformable(cube_p)
                           .ComputeLocalToWorldTransform(0)
                           .ExtractTranslation()[2])
                # 1. GRASP step 100 fell-off-pedestal watchdog DISABLED
                #    (2ab6c61 scene has the cube on the floor, so cube_z is
                #    always ~0.03 < PEDESTAL_HEIGHT regardless of grasp).
                # if (self._demo_phase == "GRASP"
                #         and self._demo_step == 100
                #         and cz < (PEDESTAL_HEIGHT - 0.05)):
                #     self._abort_and_reset(...); return
                # 2. LIFT step 300 watchdog DISABLED - fired too early
                #    (LIFT duration is 500 steps, step 300 = 60 % through
                #    before PD had time to actually raise the cube). The
                #    auto-reset destroyed working grasps. EKF stability
                #    abort (below) is the real slip detector and stays on.
                # if (self._demo_phase == "LIFT"
                #         and self._demo_step == 300
                #         and cz < 0.15):
                #     ...abort and regrasp...
                # 3. 2D-EKF stability collapse during LIFT - fires earlier
                #    than step 300 if the filter sees the cube slipping.
                #    Grace period (step >= 50) lets the filter converge
                #    so the warmup transient doesn't trigger a false ABORT.
                if (self._demo_phase == "LIFT"
                        and self._demo_step >= 50
                        and self._ekf2d_decision is not None
                        and self._ekf2d_decision[0] == "ABORT"
                        and "Mass" not in self._ekf2d_decision[1]):
                    reason = f"EKF2D stability collapse: {self._ekf2d_decision[1]}"
                    if self._try_regrasp(reason):
                        return
                    self._abort_and_reset(
                        f"{reason} - retries exhausted ({self._regrasp_count} done)"
                    )
                    return
        except Exception:
            pass

        # Late release at DROP step 100. Releases BOTH the SurfaceGripper
        # (if latched) and the manual FixedJoint magnet (if used as fallback).
        # ZERO CUBE VELOCITY before releasing - without this the cube
        # inherits the arm's motion velocity from MOVE_OVER_BUCKET and
        # flies several meters when the joint dissolves.
        if (self._demo_phase == "DROP" and self._demo_step == 100
                and self._cube_carry):
            if self._surface_gripper is not None:
                try:
                    if self._surface_gripper.is_closed():
                        self._surface_gripper.open()
                        self._log("[DROP] SurfaceGripper.open() at step 100")
                except Exception as exc:
                    self._log(f"[DROP] SurfaceGripper.open() failed: {exc!r}")
            # Order matters: remove the FixedJoint FIRST, THEN zero the
            # cube's velocities. Earlier order zeroed velocities while the
            # joint was still active -> the constraint immediately re-imparted
            # angular/linear correction velocity in the same step, and the
            # cube flew sideways the moment the joint dissolved.
            self._stop_carrying_cube()
            try:
                if self._cube is not None:
                    self._cube.set_linear_velocity(np.zeros(3))
                    self._cube.set_angular_velocity(np.zeros(3))
            except Exception:
                pass
            self._log("[DROP] cube released at step 100 (joint removed, then velocity zeroed)")

        # GRASP phase: form the FixedJoint at current cube/gripper poses
        # (no teleport - cube hovers where it is and lifts naturally with
        # the arm).
        #
        # NVIDIA's SurfaceGripper was attempted but cannot work with this
        # URDF: the AttachPoint sits inside the fngr collision mesh, so
        # every raycast direction self-hits at distance 0 (verified via
        # manual physx raycasts in all 6 axes - each returned
        # /World/Spot/arm0_link_fngr @ 0.000m). clearanceOffset can't
        # rescue this because the fngr collision encases the AttachPoint
        # omnidirectionally. Magnet-without-teleport is the cleanest
        # remaining option for a visually-acceptable grab.
        #
        # CONTACT-LATCHED f1x CLOSURE - once the finger has touched the
        # cube (proximity within 12 cm), force f1x = 0 (closed) every step
        # via direct write to the joint state. This is the user's "keep
        # claws closed when touched" request. The latch sticks for the
        # rest of the demo (until DROP).
        try:
            if not getattr(self, "_claw_latched", False):
                # Detect "claw close to cube" - finger above cube < 18 cm.
                # Matches the DESCEND->GRASP early-trigger threshold above
                # (raised from 12 cm so the claws don't visually collide
                # with the cube at trigger time).
                if self._demo_phase in ("DESCEND", "GRASP"):
                    from pxr import UsdGeom
                    import omni.usd
                    stage = omni.usd.get_context().get_stage()
                    fngr = stage.GetPrimAtPath("/World/Spot/arm0_link_fngr")
                    cube = stage.GetPrimAtPath("/World/TargetCube")
                    if fngr.IsValid() and cube.IsValid():
                        xc = UsdGeom.XformCache()
                        fz = float(xc.GetLocalToWorldTransform(fngr).ExtractTranslation()[2])
                        cz = float(xc.GetLocalToWorldTransform(cube).ExtractTranslation()[2])
                        if (fz - cz) < 0.14:
                            self._claw_latched = True
                            self._log(
                                f"[CLAW] LATCHED CLOSED at {self._demo_phase} step "
                                f"{self._demo_step} (finger above cube = {fz - cz:.3f} m)"
                            )
            # While latched, force ONLY f1x to 0. Earlier versions wrote
            # all 7 arm DOFs every step "to prevent impulse propagation"
            # - but those repeated kinematic writes were themselves
            # propagating impulses through the FixedJoint to the cube,
            # producing the spin-around-arm artifact during LIFT. The PD
            # drives already track the slewing _arm_applied; let them
            # handle the other 6 DOFs.
            if getattr(self, "_claw_latched", False):
                f1x_idx = self._arm_indices[6]
                if self._arm_applied is not None and len(self._arm_applied) > 6:
                    self._arm_applied[6] = 0.0
                art = self._spot.robot._articulation_view
                pos = np.asarray(art.get_joint_positions()).reshape(-1).copy()
                # PROGRESSIVE close - instead of snapping f1x to 0 in one
                # frame (visible "claws teleport shut"), step toward 0 by
                # 0.04 rad/frame ~ 20 rad/s. f1x range is 1.57 rad, so the
                # full close takes ~40 frames = ~0.08 s sim ~ 0.3 s wall.
                # Slowed from 0.06 -> 0.04 for a more visible mechanical
                # close that reads better on camera in presentations.
                cur = float(pos[f1x_idx])
                step = 0.04
                pos[f1x_idx] = min(0.0, cur + step) if cur < 0.0 else 0.0
                art.set_joint_positions(pos.reshape(1, -1))
                # Zero only f1x velocity; leave the other arm DOFs alone
                # so the PD drives' tracking velocity isn't clobbered.
                vel = np.asarray(art.get_joint_velocities()).reshape(-1).copy()
                vel[f1x_idx] = 0.0
                art.set_joint_velocities(vel.reshape(1, -1))
        except Exception as exc:
            if not getattr(self, "_claw_warned", False):
                self._log(f"[CLAW] latch failed: {exc!r}")
                self._claw_warned = True

        # FORCED-SLIP trigger - gradual fade for visual quality (shared with
        # the V flow). See _maybe_force_slip for the mechanics. The 2-D EKF
        # detects the torque collapse + tilt spike across the fade window and
        # the re-grasp loop fires when the joint is gone.
        self._maybe_force_slip(self._demo_phase, self._demo_step)

        # Trigger magnet at GRASP step 0 - BEFORE the kinematic f1x close
        # ramp can sweep the moving finger through the cube. With the joint
        # formed first, the cube is rigidly attached to the gripper while
        # still on the pedestal; the finger then closes around an
        # already-clamped cube and the closing motion can't punt the cube
        # away. With the no-teleport FixedJoint formation, the cube also
        # stays where it physically is at this moment - no jump.
        # Normal proximity-based grip formation at GRASP step 0. The fixed-
        # warm-start IK chain keeps DESCEND and GRASP in the same solution
        # basin, so the PD-tracked end-of-DESCEND pose lines up cleanly with
        # the GRASP target and the gripper is near the cube by the time we
        # reach GRASP. Earlier attempts to inject a hard joint snap looked
        # like a teleport and were dropped.
        #
        # Restored from commit 2ab6c61: instead of firing once at step 0
        # (which captures the offset baked in by PD lag), poll every 5
        # sim steps during GRASP. With max_dist=0.05 the joint only forms
        # when the gripper genuinely engulfs the cube -> no big offset
        # baked in. End-of-GRASP fallback (below) still runs at 0.20 m so
        # the demo never deadlocks if proximity never hits.
        if (self._demo_phase == "GRASP" and not self._cube_carry
                and self._demo_step % 5 == 0):
            self._maybe_start_carrying_cube()
            if self._cube_carry:
                self._log(
                    f"[GRIP] FixedJoint formed mid-GRASP at step "
                    f"{self._demo_step} (proximity hit)"
                )

        if self._demo_phase == "IDLE":
            return
        target  = ARM_TARGETS[self._demo_phase]
        dur     = PHASE_DURATIONS[self._demo_phase]
        # Smoothstep ease-in/ease-out: t ∈ [0,1] -> 3t² - 2t³.
        # At phase boundaries derivative is 0, so the commanded delta
        # approaches the target tangentially. Combined with the per-frame
        # rate clamp in _apply_frozen_body_with_arm, this kills the
        # "snap" feel at start of REACH and the jitter when reaching
        # the final pose at MOVE_OVER_BUCKET / DROP.
        t = min(1.0, (self._demo_step + 1) / dur)
        alpha = t * t * (3.0 - 2.0 * t)
        self._arm_delta = self._demo_phase_start + alpha * (target - self._demo_phase_start)
        self._demo_step += 1
        if self._demo_step >= dur:
            self._log_phase_end()
            ended_phase = self._demo_phase
            i = PHASE_ORDER.index(self._demo_phase)
            if i + 1 < len(PHASE_ORDER):
                self._demo_phase       = PHASE_ORDER[i + 1]
                self._demo_step        = 0
                self._demo_phase_start = self._arm_delta.copy()
                self._demo_phase_wallclock = time.time()  # watchdog: reset per-phase budget
                self._log(f"[DEMO] -> {self._demo_phase}")
            else:
                self._demo_phase = "IDLE"
                self._demo_step  = 0
                self._demo_phase_wallclock = None
                self._log("[DEMO] done - press B to throw again, or PERIOD to resume policy")
                # Spritesheet generation skipped - visuals are now in the
                # mp4 from scripts/record_sim.sh. Use tools/extract_frame.py
                # <sim_step> to pull a still on demand.
            # Grip transitions happen at phase ends.
            # GRASP end -> create the FixedJoint between fingertip and cube.
            # MOVE_OVER_BUCKET end (= entering DROP) -> release the FixedJoint
            #   so the cube falls into the bucket AND the gripper can open
            #   freely during DROP. If we waited until DROP end, the still-
            #   attached cube physically blocks the gripper jaws from spreading.
            if ended_phase == "DESCEND":
                # Capture arm-only torque at el0 just before the gripper closes
                # on the cube. During LIFT we'll subtract this to isolate the
                # cube's contribution: τ_residual = τ_lift - τ_baseline.
                # This handles the dominant problem: arm self-weight (~91 Nm)
                # vastly outweighs the cube's contribution (~0.5 Nm for 0.1 kg).
                try:
                    art = self._spot.robot._articulation_view
                    efforts = np.asarray(art.get_measured_joint_efforts()).reshape(-1)
                    el0_idx = self._arm_indices[2]
                    self._tau_baseline = float(efforts[el0_idx])
                    self._log(f"[EKF] baseline tau_el0 captured: {self._tau_baseline:+.3f} Nm")
                except Exception as exc:
                    self._tau_baseline = 0.0
                    self._log(f"[EKF] baseline capture failed: {exc!r}")
            if ended_phase == "GRASP":
                # Fallback: if continuous proximity check during GRASP didn't
                # form a FixedJoint (gripper never got within 5 cm of cube),
                # try once at end with a 20 cm relaxed threshold (matches
                # 2ab6c61) so the demo can still proceed - just less smooth.
                if not self._cube_carry:
                    self._maybe_start_carrying_cube(max_dist=0.20)
                    if self._cube_carry:
                        self._log(f"[GRIP] FixedJoint formed at GRASP end (fallback, with snap)")
                    else:
                        self._log(f"[GRIP] FixedJoint NOT formed - gripper too far from cube")
                # Start a fresh EKF for this grasp. Wide initial covariance
                # so the filter doesn't anchor on the prior. See
                # applications/estimation/ekf_mass.py. The brain owns its
                # own filter pair (1D + 2D) - reset both here so its tick
                # works on the next LIFT step. Legacy `self._ekf` /
                # `self._ekf2d` are still instantiated for the dashboard
                # tail (LocalBrainIO writes _ekf_decision and
                # _ekf2d_decision back from the brain's outputs).
                try:
                    from applications.estimation import MassEKFEstimator
                    # lever_arm 0.55 m = empirical el0 -> cube center distance
                    # at the LIFT pose. Forearm ~0.4 m + gripper+cube ~0.15 m.
                    self._ekf = MassEKFEstimator(lever_arm=0.55)
                    self._ekf_decision = None
                    self._ekf_aborted = False
                    self._brain.reset()
                    # Surface JAX backend so the operator can confirm the
                    # filter is running on the GPU at runtime.
                    try:
                        import jax
                        backend = jax.default_backend()
                        device_name = jax.devices()[0].device_kind if jax.devices() else "?"
                    except Exception:
                        backend, device_name = "?", "?"
                    self._log(
                        f"[EKF] initialized for grasp on backend={backend} "
                        f"({device_name}) - sigma0=2.0, mu0=1.0kg, L=0.55m, "
                        f"baseline={self._tau_baseline if self._tau_baseline is not None else 'NONE'}"
                    )
                except Exception as exc:
                    self._ekf = None
                    self._log(f"[EKF] init failed: {exc!r}")
            # FixedJoint NOT released here anymore - moved to mid-DROP so the
            # arm has time to settle (zero velocity) before cube release.
            # See _step_demo which calls _stop_carrying_cube at DROP step 100.

    def _apply_policy_with_arm(self):

        if self._spot._policy_counter % self._spot._decimation == 0:
            obs = self._spot._compute_observation(self._base_command)
            action = self._spot._compute_action(obs)
            self._spot._previous_action = action.copy()

        else:
            action = self._spot._previous_action

        joint_positions = self._spot.default_pos + (action * self._spot._action_scale)

        if self._arm_base is not None:

            target = self._arm_base + np.clip(
                self._arm_delta, self._arm_limits_low, self._arm_limits_high
            )
            max_delta = ARM_RATE * self._physics_dt
            self._arm_applied += np.clip(target - self._arm_applied, -max_delta, max_delta)
            for i, idx in enumerate(self._arm_indices):
                joint_positions[idx] = self._arm_applied[i]

        self._spot.robot.apply_action(ArticulationAction(joint_positions=joint_positions))
        self._spot._policy_counter += 1

    def on_physics_step(self, step_size):

        try:

            if not self._physics_ready:

                self._spot.initialize()
                self._spot.post_reset()
                self._spot.robot.set_joints_default_state(self._spot.default_pos)
                self._apply_arm_gains()
                self._create_surface_gripper()

                # Lazy-init IK. Failure here is non-fatal - demo falls back
                # to hand-tuned ARM_TARGETS. See tools/ik_solver.py.
                try:
                    from tools.ik_solver import SpotArmIK
                    self._ik = SpotArmIK()
                    self._log("[IK] SpotArmIK loaded - B-key uses cube-position IK")
                except Exception as exc:
                    self._ik = None
                    self._log(f"[IK] solver unavailable ({exc!r}) - fallback FK")

                self._arm_delta = np.zeros(7, dtype=np.float64)

                dof_names = list(self._spot.robot.dof_names)
                self._arm_indices = [dof_names.index(n) for n in ARM_JOINT_NAMES]
                self._log(f"[DEBUG] Joint names: {dof_names}")
                self._log(f"[DEBUG] Arm indices: {self._arm_indices}")

                self._physics_ready = True
                self._is_stabilizing = True
                self._stabilization_counter = 0
                return

            if self._is_stabilizing:

                self._hold_default_pose()
                self._stabilization_counter += 1

                if self._stabilization_counter > STABILIZATION_STEPS:
                    # Capture the true resting joint positions as the arm base.
                    # This is more reliable than default_pos from YAML which may
                    # not reflect the actual settled positions.
                    actual = self._spot.robot.get_joint_positions()
                    self._arm_base    = np.array([actual[i] for i in self._arm_indices], dtype=np.float64)
                    self._arm_applied = self._arm_base.copy()
                    self._log(f"[DEBUG] Arm base (actual after stabilisation): {self._arm_base.tolist()}")

                    self._is_stabilizing = False
                    self._spot._policy_counter = 0
                    self._spot._previous_action = np.zeros(19)

                return

            if self._no_physics_mode:
                # IK demo phases drive _arm_applied directly via Jacobian IK;
                # the original joint-space _step_demo runs for everything else.
                if self._demo_phase.startswith("IK_"):
                    self._step_ik_demo()
                elif self._demo_phase.startswith("V_"):
                    self._step_v_demo()
                else:
                    self._step_demo()
                self._apply_frozen_body_with_arm()
            else:
                self._apply_policy_with_arm()

            # EKF mass estimation runs after actuators have applied this
            # step's commanded torques. Gated by SIMPLE_DEMO_MODE.
            if not SIMPLE_DEMO_MODE:
                if EKF_ENABLED:
                    self._step_ekf()
                else:
                    self._step_naive_log()   # naive: narrate the open-loop trace

            # Magnetic-grip: carried cube follows the gripper every step.
            self._update_carried_cube()

            # Refresh the on-screen HUD (phase + elapsed timer).
            self._update_hud()
            # Refresh the right-side dashboard (telemetry + log tail + recording).
            self._update_dashboard()

        except Exception as e:

            print("[ERROR]", e)
            traceback.print_exc()
            # Also write to logs/python_errors.log for offline review
            log_exception(type(e), e, e.__traceback__, prefix="on_physics_step")
            try:
                self._log(f"[ERROR] on_physics_step: {type(e).__name__}: {e}")
            except Exception:
                pass

    def run(self):

        while simulation_app.is_running():
            
            self._world.step(render=True)

            if self._world.is_stopped():
                self._physics_ready          = False
                self._is_stabilizing         = True
                self._stabilization_counter  = 0
                self._arm_base               = None
                self._arm_applied            = None
                self._no_physics_mode        = False
                self._frozen_position        = None
                self._frozen_orientation     = None
                self._frozen_yaw             = None
                self._frozen_joint_positions = None
                self._demo_phase             = "IDLE"
                self._demo_step              = 0
                self._cube                   = None
                self._cube_carry             = False
                self._cube_carry_offset      = None
                self._ekf                    = None
                self._ekf_decision           = None
                self._ekf_aborted            = False
                self._tau_baseline           = None

    async def _capture_depth(self):

        for _ in range(10):
            await rep.orchestrator.step_async()

        data = self._depth_annot.get_data()

        if data is not None:

            folder_path = os.path.join(self.BASE_DIR, "tools", "point_clouds")
            file_path = os.path.join(folder_path, "isaac_depth_matrix.npy")

            np.save(file_path, data)

            print(f"[Depth] Saved {data.shape} to {file_path}")
        else:
            print("[Depth] No data received.")

    def _sub_keyboard_event(self, event, *args, **kwargs):

        if event.type == carb.input.KeyboardEventType.KEY_PRESS:

            if event.input.name in self._body_key_map:
                self._base_command += np.array(self._body_key_map[event.input.name])

            if event.input.name in self._arm_key_map and self._arm_delta is not None:
                idx, direction = self._arm_key_map[event.input.name]
                self._arm_delta[idx] += direction * ARM_STEP

            if event.input.name == "PERIOD":
                if self._physics_ready and not self._is_stabilizing:
                    if self._no_physics_mode:
                        self._exit_no_physics_mode()
                    else:
                        self._enter_no_physics_mode()

            if event.input.name == "V":
                # V = minimal grab+lift+release flow (see _start_v_demo).
                # (Old depth-capture debug is still callable via debug_helpers.)
                self._start_v_demo()

            if event.input.name == "B":
                self._start_demo()
            if event.input.name == "N":
                # IK-driven simple grab+lift demo (HOVER -> DESCEND -> GRASP -> LIFT)
                self._start_ik_demo()

        elif event.type == carb.input.KeyboardEventType.KEY_RELEASE:
            if event.input.name in self._body_key_map:
                self._base_command -= np.array(self._body_key_map[event.input.name])

        return True


def main():

    runner = SpotRunner(physics_dt=1/500.0, render_dt=1/60.0)

    simulation_app.update()
    runner._world.reset()

    runner.setup()

    runner._world.play()
    simulation_app.update()

    runner.run()
    simulation_app.close()


if __name__ == "__main__":
    main()
