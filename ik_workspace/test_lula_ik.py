"""Standalone test: load our URDF + robot_description.yaml into LulaKinematicsSolver
and run a forward + inverse kinematics sanity check.

Run with Isaac Sim's bundled Python:
    /home/spot/Desktop/isaac-sim-standalone-5.1.0-linux-x86_64/python.sh \\
        /home/spot/Desktop/SPOT-ARM-REPOSITORY/ik_workspace/test_lula_ik.py

Output goes to /tmp/iklog.txt (line-buffered) so it survives Lula segfaults.
"""
# Write all results to a file, line-buffered, so output survives crashes.
LOGFILE = open("/tmp/iklog.txt", "w", buffering=1)
def log(*args, **kw):
    msg = " ".join(str(a) for a in args)
    print(msg, **kw)
    LOGFILE.write(msg + "\n")
    LOGFILE.flush()

log("=== Lula IK test starting ===")
from isaacsim import SimulationApp
app = SimulationApp({"headless": True})
log("SimulationApp booted")

import numpy as np

URDF = "/home/spot/Desktop/SPOT-ARM-REPOSITORY/ik_workspace/spot_arm.urdf"
YAML = "/home/spot/Desktop/SPOT-ARM-REPOSITORY/ik_workspace/spot_arm_robot_description.yaml"
EE   = "arm0_arm_link_fngr"

# Try modern import path; fall back to the legacy one.
try:
    from isaacsim.robot_motion.motion_generation import LulaKinematicsSolver
    print("[import] isaacsim.robot_motion.motion_generation.LulaKinematicsSolver")
except Exception as e:
    print(f"[import] modern path failed: {e}")
    from omni.isaac.motion_generation.lula import LulaKinematicsSolver
    print("[import] omni.isaac.motion_generation.lula.LulaKinematicsSolver (legacy)")

log(f"[load] URDF: {URDF}")
log(f"[load] YAML: {YAML}")
solver = LulaKinematicsSolver(robot_description_path=YAML, urdf_path=URDF)
log("[load] solver created OK")

frames = solver.get_all_frame_names()
log(f"[frames] total: {len(frames)}")
log(f"[frames] first 5: {frames[:5]}")
log(f"[frames] '{EE}' present? {EE in frames}")

# Forward kinematics — what world pose does the rest pose put the EE at?
log()
default_q = np.array([0.0, -3.11, 3.10, 0.0, 0.0, 0.0, 0.0])
log(f"[FK]  q = {default_q.tolist()}  (rest pose)")
pos, rot = solver.compute_forward_kinematics(EE, default_q)
log(f"[FK]  EE pos: {pos.tolist()}")
log(f"[FK]  EE rot: {rot.tolist()}")

# Inverse kinematics — ask for a target ahead of body and below shoulder.
# Spot body origin is at the body link; the cube spawns at body-frame
# +0.30 forward, +0.06 side, on the ground (z = -shoulder height ≈ -0.7)
# Try a target that the GRASP waypoint reached: world (-14.59, +0.26, +0.13)
# in our previous test, but in body frame that's (+0.29, +0.16, -0.78).
log()
target_pos  = np.array([0.50, 0.0, -0.40])      # 50 cm forward, 40 cm below body
target_quat = np.array([1.0, 0.0, 0.0, 0.0])     # identity orientation (WXYZ)
log(f"[IK]  target pos:  {target_pos.tolist()}")
log(f"[IK]  target quat: {target_quat.tolist()}")
solver.set_robot_base_pose(np.zeros(3), np.array([1.0, 0.0, 0.0, 0.0]))
joint_positions, success = solver.compute_inverse_kinematics(
    EE, target_pos, target_quat,
)
log(f"[IK]  success: {success}")
if success:
    log(f"[IK]  joint q: {[round(float(v), 3) for v in joint_positions]}")
    pos2, _ = solver.compute_forward_kinematics(EE, joint_positions)
    err = float(np.linalg.norm(pos2 - target_pos))
    log(f"[IK]  FK of solution: pos={pos2.tolist()}")
    log(f"[IK]  position error: {err*1000:.2f} mm")

# Second IK test: a target the previous demo's GRASP waypoint reached.
# Previous GRASP fingertip at world (-14.59, +0.26, +0.13). With Spot at
# world ≈ (-14.87, +0.10, +0.70) and yawed 22°, body-frame target is
# roughly (+0.30, +0.06, -0.57). Try it.
log()
log("=== IK test #2: previous demo's GRASP target in body frame ===")
target2_pos = np.array([0.30, 0.06, -0.57])
target2_quat = np.array([1.0, 0.0, 0.0, 0.0])
log(f"[IK2] target pos:  {target2_pos.tolist()}")
joint2, success2 = solver.compute_inverse_kinematics(EE, target2_pos, target2_quat)
log(f"[IK2] success: {success2}")
if success2:
    log(f"[IK2] joint q: {[round(float(v), 3) for v in joint2]}")
    pos3, _ = solver.compute_forward_kinematics(EE, joint2)
    err2 = float(np.linalg.norm(pos3 - target2_pos))
    log(f"[IK2] FK of solution: pos={pos3.tolist()}")
    log(f"[IK2] position error: {err2*1000:.2f} mm")

# Sweep several body-frame targets to learn what's reachable. The arm's
# shoulder is at body+(0.292, 0, 0.188); max reach is ~0.85 m from there.
log()
log("=== reachability sweep (cube-like targets in body frame) ===")
log(f"{'target (x,y,z) m':<25} {'orient':<10} {'success':<8} {'err mm':<10} {'q':<60}")
for target_pos in [
    np.array([0.50, 0.00, -0.40]),  # baseline that worked
    np.array([0.40, 0.00, -0.50]),  # cube spawn area, gripper points down
    np.array([0.30, 0.06, -0.50]),  # closer, cube-spawn body offset
    np.array([0.30, 0.06, -0.65]),  # lower
    np.array([0.30, 0.06, -0.70]),  # near the ground from a 0.7 m shoulder
    np.array([0.55, 0.00, -0.30]),  # further forward, less down
    np.array([0.45, 0.15, -0.45]),  # 15 cm to the side
]:
    # Try multiple warm-starts; Lula's BFGS gets stuck in local minima at
    # low+close targets. Sample a few diverse seeds and pick the first that
    # converges. Each seed is a known-reasonable arm pose.
    seeds = [
        np.array([0.0, 0.30, 1.85, 0.0, 0.95, 0.0, -1.07]),  # extended forward
        np.array([0.0, 0.50, 2.50, 0.0, -1.50, 0.0, -1.07]), # bent down (our FK GRASP)
        np.array([0.0, -0.10, 1.20, 0.0, -1.00, 0.0, -1.07]),# moderate reach
        np.array([0.0,  0.40, 2.00, 0.0,  0.50, 0.0, -1.07]),# alt config
    ]
    j, ok = None, False
    for seed in seeds:
        j, ok = solver.compute_inverse_kinematics(EE, target_pos, None, warm_start=seed)
        if ok:
            break
    if ok:
        p, _ = solver.compute_forward_kinematics(EE, j)
        err = float(np.linalg.norm(p - target_pos)) * 1000
        qstr = "[" + ", ".join(f"{v:+.2f}" for v in j) + "]"
        log(f"{str(target_pos.tolist()):<25} {'free':<10} {'YES':<8} {err:<10.2f} {qstr:<60}")
    else:
        log(f"{str(target_pos.tolist()):<25} {'free':<10} {'NO':<8}")

log()
log("=== FK reality check: where does our FK demo's GRASP pose actually reach? ===")
# From the prior FK tuning, GRASP arm_actual = [0, 0.486, 1.548, 0, -1.829, 2.88, 0]
# (sh0, sh1, el0, el1, wr0, wr1, f1x). Run FK, see body-frame EE pos.
fk_demo_grasp_q = np.array([0.0, 0.486, 1.548, 0.0, -1.829, 2.880, 0.0])
pos_fk_grasp, _ = solver.compute_forward_kinematics(EE, fk_demo_grasp_q)
log(f"[FK_DEMO] q (GRASP):  {fk_demo_grasp_q.tolist()}")
log(f"[FK_DEMO] EE body pos: {pos_fk_grasp.tolist()}")
log()
log("Now let's IK-solve THIS body position and see if Lula finds q close to original:")
j_back, ok_back = solver.compute_inverse_kinematics(
    EE, np.asarray(pos_fk_grasp), None, warm_start=fk_demo_grasp_q,
)
log(f"[IK_BACK] success: {ok_back}")
if ok_back:
    log(f"[IK_BACK] joint q: {[round(float(v), 3) for v in j_back]}")
    log(f"[IK_BACK] q diff from original: {[round(float(j_back[i] - fk_demo_grasp_q[i]), 3) for i in range(7)]}")
    pos_back, _ = solver.compute_forward_kinematics(EE, j_back)
    log(f"[IK_BACK] FK of solution: {pos_back.tolist()}")

log()
log("[done]")
app.close()
