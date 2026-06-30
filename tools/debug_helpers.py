"""Debug helpers for fast iteration on the Spot arm grab demo.

Designed to be called from `mcp__isaac-sim__execute_script` (or any other
in-process Python entry point) to drive the demo, override waypoints, and
capture screenshots without restarting Isaac Sim.

Usage from MCP execute_script:

    from tools.debug_helpers import Debug
    d = Debug.instance()
    d.ensure_cameras()
    d.reset_cube([-14.5, 0.0, 0.04])
    d.set_target("GRASP", [-0.1, 3.65, -2.50, 0, -1.40, 0, 0.0])
    d.run_demo()                       # fires; per-phase JSON + PNG land in
                                       # logs/snapshots/ via on_phase_end
    print(d.dump_state())
"""
from __future__ import annotations

import json
import time
import traceback
from pathlib import Path
from typing import Optional, Tuple

import numpy as np


# ---------------------------------------------------------------------------
# Error log helper — same path as spot_setup.py's logger. Use this in MCP
# scripts when you want to wrap risky code:
#
#     from tools.debug_helpers import log_error
#     try:
#         risky_thing()
#     except Exception as e:
#         log_error("doing risky thing", e)
#         raise
# ---------------------------------------------------------------------------
_ERR_LOG = Path("/home/spot/Desktop/SPOT-ARM-REPOSITORY/logs/python_errors.log")
_ERR_LOG.parent.mkdir(parents=True, exist_ok=True)


def log_error(context: str, exc: BaseException) -> None:
    """Append context + full traceback to logs/python_errors.log.
    Safe to call even if the file is unwritable (silently noops)."""
    try:
        with open(_ERR_LOG, "a") as f:
            f.write(f"\n=== [debug_helpers/{context}] {time.strftime('%H:%M:%S')} "
                    f"{type(exc).__name__}: {exc} ===\n")
            traceback.print_exception(type(exc), exc, exc.__traceback__, file=f)
            f.flush()
    except Exception:
        pass


class Debug:
    _inst: "Optional[Debug]" = None

    @classmethod
    def instance(cls) -> "Debug":
        if cls._inst is None:
            cls._inst = cls()
        return cls._inst

    def __init__(self):
        # spot_setup is the running module. It runs as __main__ (Isaac Sim's
        # python.sh script.py pattern), so look for the module that has both
        # RUNNER and ARM_TARGETS on it — that's the live one.
        import sys
        spot_setup = None
        # Try __main__ first (the most common case).
        m = sys.modules.get("__main__")
        if m is not None and hasattr(m, "RUNNER") and hasattr(m, "ARM_TARGETS"):
            spot_setup = m
        # Fall back: scan all loaded modules.
        if spot_setup is None:
            for mod in sys.modules.values():
                if mod is None:
                    continue
                if hasattr(mod, "RUNNER") and hasattr(mod, "ARM_TARGETS"):
                    spot_setup = mod
                    break
        if spot_setup is None:
            raise RuntimeError(
                "Can't find the live spot_setup module — sim may still be "
                "booting. Look for [DEBUG] Arm base in the log, then retry."
            )
        self._spot_setup = spot_setup
        self._snap_dir: Path = Path(spot_setup.RUNNER._snapshot_dir)
        self._cameras: dict = {}
        self._render_product_path: Optional[str] = None
        self._viewport = None

    # -------------------------------------------------------------- runner

    def runner(self):
        if not hasattr(self._spot_setup, "RUNNER"):
            raise RuntimeError("SpotRunner not initialised yet")
        return self._spot_setup.RUNNER

    # ------------------------------------------------------------- cube

    def reset_cube(self, world_xyz) -> dict:
        """Teleport the target cube to a fixed world position. Spawns it if
        the demo hasn't been run yet."""
        r = self.runner()
        # Make sure the cube exists (DynamicCuboid needs the world stepping)
        if r._cube is None:
            # Fall back to body-frame spawn so the prim exists, then teleport.
            r._spawn_or_reset_cube()
        r._set_cube_world_pose(np.asarray(world_xyz, dtype=np.float64))
        return {"cube_pose": list(world_xyz)}

    # ------------------------------------------------------------- targets

    def set_target(self, phase: str, delta7) -> dict:
        if phase not in self._spot_setup.ARM_TARGETS:
            raise ValueError(
                f"unknown phase {phase!r}; valid: "
                f"{list(self._spot_setup.ARM_TARGETS)}"
            )
        arr = np.asarray(delta7, dtype=np.float64)
        if arr.shape != (7,):
            raise ValueError(f"delta7 must have shape (7,), got {arr.shape}")
        self._spot_setup.ARM_TARGETS[phase] = arr
        self.runner()._log(
            f"[DEBUG_HELPER] override ARM_TARGETS[{phase}] = {arr.tolist()}"
        )
        return {"phase": phase, "target": arr.tolist()}

    def get_targets(self) -> dict:
        return {p: t.tolist() for p, t in self._spot_setup.ARM_TARGETS.items()}

    # ------------------------------------------------------------- demo

    def run_demo(self) -> dict:
        """Trigger _start_demo. Non-blocking: the demo runs autonomously in
        the physics callback. Per-phase snapshots land in logs/snapshots/
        via the on_phase_end hook in spot_setup."""
        r = self.runner()
        if r._arm_base is None:
            return {"error": "stabilization not done yet"}
        r._start_demo()
        return {"status": "demo started", "phase": r._demo_phase}

    def run_ik_demo(self) -> dict:
        """Trigger the simple IK-driven grab+lift demo. Same trigger as the
        N key but callable from MCP. Non-blocking; demo runs in the physics
        callback. Use Bash sleep ~3s and then dump_state() / screenshot() to
        see how it went."""
        r = self.runner()
        if r._arm_base is None:
            return {"error": "stabilization not done yet"}
        if not hasattr(r, "_start_ik_demo"):
            return {"error": "_start_ik_demo not in runner — restart needed?"}
        r._start_ik_demo()
        return {"status": "IK demo started", "phase": r._demo_phase}

    def arm_to(self, delta7) -> dict:
        """Set the live arm delta directly (auto-enters no-physics mode).
        Use to probe a single pose without running the full state machine."""
        r = self.runner()
        if not r._no_physics_mode:
            r._enter_no_physics_mode()
        arr = np.asarray(delta7, dtype=np.float64)
        if arr.shape != (7,):
            raise ValueError(f"delta7 must have shape (7,), got {arr.shape}")
        r._arm_delta = arr
        r._log(f"[DEBUG_HELPER] arm_to {arr.tolist()}")
        return {"arm_delta": arr.tolist()}

    def stop_demo(self) -> dict:
        r = self.runner()
        r._demo_phase = "IDLE"
        r._demo_step = 0
        return {"phase": "IDLE"}

    # -------------------------------------- inverse kinematics (Jacobian)

    # Joint limits in absolute radians, indexed in _arm_indices order
    # (sh0, sh1, el0, el1, wr0, wr1, f1x). From Boston Dynamics SDK spec.
    _ARM_LIM_LO = np.array([-2.62, -3.14, 0.00, -2.79, -1.83, -2.88, -1.57])
    _ARM_LIM_HI = np.array([ 3.14,  0.52, 3.14,  2.79,  1.83,  2.88,  0.00])

    def ik_step(self, target_world_xyz, lam=0.10, step=0.4) -> dict:
        """Single Jacobian IK step toward `target_world_xyz`. Computes the
        joint targets that would move the fingertip toward the target, then
        sets the live arm via arm_to() (auto-enters no_physics_mode).

        Returns dict with current error and the computed delta. Intended to
        be called repeatedly from MCP — physics needs to run between calls
        for the arm to actually slew, so use a Bash sleep ~3 s between
        execute_script calls. Five iterations usually converges.

        Damped least squares: dq = J^T (J J^T + λ²I)^-1 * error
        with `step` as the gain (smaller = more stable but slower).
        """
        r = self.runner()
        art = r._spot.robot._articulation_view
        finger_body_idx = art.body_names.index('arm0_link_fngr')
        # Articulation Jacobian columns are (6 floating base) + (19 dofs).
        arm_jac_cols = [6 + i for i in r._arm_indices]

        finger_pos, _ = r._gripper_world_pose()
        target = np.asarray(target_world_xyz, dtype=np.float64)
        error = target - finger_pos
        err_norm = float(np.linalg.norm(error))

        J_full = art.get_jacobians()[0, finger_body_idx, :3, :]   # (3, 25)
        J_arm = J_full[:, arm_jac_cols]                            # (3, 7)
        delta_q = J_arm.T @ np.linalg.solve(
            J_arm @ J_arm.T + (lam ** 2) * np.eye(3), error
        )

        current_q = np.array(
            [float(art.get_joint_positions()[0][i]) for i in r._arm_indices]
        )
        target_q = np.clip(current_q + step * delta_q, self._ARM_LIM_LO, self._ARM_LIM_HI)

        # Apply via arm_to (auto-enters no-physics mode if needed)
        self.arm_to((target_q - r._arm_base).tolist())
        return {
            "err_norm": err_norm,
            "finger_world": finger_pos.tolist(),
            "target_world": target.tolist(),
            "joint_target_abs": target_q.tolist(),
            "joint_target_delta": (target_q - r._arm_base).tolist(),
        }


    # ------------------------------------------------------------- state

    def dump_state(self) -> dict:
        r = self.runner()
        finger, cube = self._world_finger_cube()
        joints = r._spot.robot.get_joint_positions()
        arm = [round(float(joints[i]), 4) for i in r._arm_indices]
        return {
            "demo_phase": r._demo_phase,
            "demo_step": r._demo_step,
            "no_physics_mode": r._no_physics_mode,
            "finger_world": list(finger),
            "cube_world": list(cube) if cube is not None else None,
            "delta_cube_minus_finger": (
                [cube[0] - finger[0], cube[1] - finger[1], cube[2] - finger[2]]
                if cube is not None else None
            ),
            "arm_actual": arm,
            "arm_delta": (
                r._arm_delta.tolist() if r._arm_delta is not None else None
            ),
        }

    # ------------------------------------------------------------- screenshots

    # Camera definitions (path, world position, rotation degrees XYZ).
    # Side cam: at +Y of action area, looking toward -Y.
    # Top cam:  above looking straight down.
    # Side cam: at -Y of action area, looking +Y toward Spot, slight tilt down.
    # Rotation is XYZ Euler (degrees). 80° around X makes the camera's -Z
    # forward point at world +Y with a small downward tilt.
    _CAM_DEFS = {
        "side": ("/World/DebugCam_side", (-14.7, -2.0, 0.9), (80.0, 0.0, 0.0)),
        "top":  ("/World/DebugCam_top",  (-14.7,  0.15, 2.5), (0.0, 0.0, 0.0)),
    }

    def ensure_cameras(self) -> dict:
        """Create the debug camera prims if missing and prep capture pipeline.
        Idempotent."""
        from pxr import UsdGeom, Gf
        import omni.usd
        stage = omni.usd.get_context().get_stage()

        for _name, (path, pos, rot) in self._CAM_DEFS.items():
            prim = stage.GetPrimAtPath(path)
            if not prim or not prim.IsValid():
                cam_prim = UsdGeom.Camera.Define(stage, path)
            else:
                cam_prim = UsdGeom.Camera(prim)
            # Always (re)set the transform so updates to _CAM_DEFS take effect
            # on next ensure_cameras() call.
            xf = UsdGeom.XformCommonAPI(cam_prim)
            xf.SetTranslate(Gf.Vec3d(*pos))
            xf.SetRotate(Gf.Vec3f(*rot))

        # Cache viewport + render product (shared across captures)
        if self._viewport is None:
            from omni.kit.viewport.utility import get_active_viewport
            self._viewport = get_active_viewport()
            self._render_product_path = self._viewport.get_render_product_path()

        return {
            "cameras": list(self._CAM_DEFS),
            "render_product": self._render_product_path,
        }

    def screenshot(self, cam: str = "side", tag: Optional[str] = None) -> str:
        """Kick off a viewport capture. Returns the path the PNG WILL be
        written to — write happens asynchronously after the viewport renders
        a frame with the new active camera (~50ms). Caller should poll for
        file existence (e.g. via Bash `ls`) after a short delay.

        SAFE inside execute_script (no event-loop reentry); not safe inside
        a physics callback. Also: do NOT call this while a demo is actively
        stepping — the async HDR helper can fire its callback during a
        physics step and crash Kit. Use this when the demo is IDLE.
        """
        self.ensure_cameras()
        if cam not in self._CAM_DEFS:
            raise ValueError(f"unknown camera {cam!r}; have {list(self._CAM_DEFS)}")
        path = self._CAM_DEFS[cam][0]
        self._viewport.set_active_camera(path)

        if tag is None:
            tag = time.strftime("%H%M%S")
        out = self._snap_dir / f"{tag}_{cam}.png"
        try:
            if out.exists():
                out.unlink()
        except Exception:
            pass

        from omni.kit.viewport.utility import capture_viewport_to_file
        # Don't keep a Python reference to the HdrCaptureHelper — let it
        # complete and be garbage collected immediately.
        capture_viewport_to_file(self._viewport, str(out))
        return str(out)

    def safe_screenshot(self, cam: str = "side", tag: Optional[str] = None) -> str:
        """Like screenshot() but refuses to fire while a demo is running.
        Returns an error string instead of risking a Kit crash."""
        r = self.runner()
        if r._demo_phase != "IDLE":
            return f"ERROR: demo is running (phase={r._demo_phase}); wait for IDLE"
        return self.screenshot(cam, tag)

    def snapshot(self, label: str) -> dict:
        """One-shot: dump state JSON + capture all cameras with the same tag."""
        state = self.dump_state()
        json_path = self._snap_dir / f"{label}.json"
        try:
            with open(json_path, "w") as f:
                json.dump(state, f, indent=2)
        except Exception as exc:
            return {"error": f"json write: {exc}"}
        pngs = {}
        for cam in self._CAM_DEFS:
            try:
                pngs[cam] = self.screenshot(cam, tag=label)
            except Exception as exc:
                pngs[cam] = f"error: {exc}"
        return {"json": str(json_path), "pngs": pngs, "state": state}

    # ------------------------------------------------------- spot_setup hook

    def on_phase_end(self, phase, finger, cube, arm_actual, arm_cmd,
                     distance_m=None, horizontal_xy_m=None,
                     vertical_dz_m=None, target_delta=None):
        """Called from spot_setup._log_phase_end (which runs INSIDE the
        physics callback). Writes JSON only — must NOT touch Camera /
        viewport / replicator from this context, those re-enter Kit's main
        loop and crash it. Screenshots are taken later from MCP context via
        snapshot().

        New kwargs are optional so this stays compatible with the older
        spot_setup signature. When present they expose scalar finger-to-cube
        error and the configured target_delta directly in the JSON, rather
        than requiring downstream consumers to recompute from finger_world
        and cube_world."""
        state = {
            "phase": phase,
            "finger_world": list(finger),
            "cube_world": list(cube),
            "delta_cube_minus_finger": [
                cube[0] - finger[0], cube[1] - finger[1], cube[2] - finger[2]
            ],
            "arm_actual": arm_actual,
            "arm_cmd": arm_cmd,
        }
        # New scalar error fields (positive vertical_dz_m = finger ABOVE cube,
        # the usual failure mode). Distances in metres.
        if distance_m is not None:
            state["distance_m"] = float(distance_m)
        if horizontal_xy_m is not None:
            state["horizontal_xy_m"] = float(horizontal_xy_m)
        if vertical_dz_m is not None:
            state["vertical_dz_m"] = float(vertical_dz_m)
        if target_delta is not None:
            state["target_delta"] = list(target_delta)
        try:
            with open(self._snap_dir / f"phase_{phase}.json", "w") as f:
                json.dump(state, f, indent=2)
        except Exception:
            pass

    # ------------------------------------------------------------- internals

    def _world_finger_cube(self) -> Tuple[Tuple[float, float, float], Optional[Tuple[float, float, float]]]:
        from pxr import UsdGeom
        import omni.usd
        stage = omni.usd.get_context().get_stage()
        f_prim = stage.GetPrimAtPath("/World/Spot/arm0_link_fngr")
        c_prim = stage.GetPrimAtPath("/World/TargetCube")
        fp = UsdGeom.Xformable(f_prim).ComputeLocalToWorldTransform(0).ExtractTranslation()
        finger = (float(fp[0]), float(fp[1]), float(fp[2]))
        if c_prim and c_prim.IsValid():
            cp = UsdGeom.Xformable(c_prim).ComputeLocalToWorldTransform(0).ExtractTranslation()
            cube = (float(cp[0]), float(cp[1]), float(cp[2]))
        else:
            cube = None
        return finger, cube
