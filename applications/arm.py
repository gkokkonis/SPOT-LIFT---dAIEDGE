# 1. Εκκίνηση του SimulationApp (ΠΡΕΠΕΙ να είναι στην αρχή)
from omni.isaac.kit import SimulationApp
simulation_app = SimulationApp({"headless": False})

# Εισαγωγή των απαραίτητων βιβλιοθηκών του Isaac Sim
from omni.isaac.core import World
from omni.isaac.core.utils.nucleus import get_assets_root_path
from omni.isaac.core.utils.stage import add_reference_to_stage
from omni.isaac.core.articulations import Articulation
from omni.isaac.motion_generation import LulaKinematicsSolver
from omni.isaac.core.objects import VisualSphere
import numpy as np
import sys

# 2. Ρύθμιση του Κόσμου
world = World(stage_units_in_meters=1.0)
world.scene.add_default_ground_plane()

# 3. Φόρτωση του Spot (Asset)
assets_root_path = get_assets_root_path()
if assets_root_path is None:
    print("Σφάλμα: Δεν βρέθηκε το Nucleus server. Βεβαιώσου ότι το Omniverse Nucleus είναι ανοιχτό.")
    simulation_app.close()
    sys.exit()

spot_usd_path = assets_root_path + "/Isaac/Robots/BostonDynamics/spot_arm.usd"
add_reference_to_stage(usd_path=spot_usd_path, prim_path="/World/Spot")

# 4. Ορισμός του ρομπότ ως Articulation (σύστημα αρθρώσεων που δέχεται εντολές)
spot_robot = Articulation("/World/Spot")
world.scene.add(spot_robot)

# 5. Δημιουργία Οπτικού Στόχου (Εκεί που θέλουμε να πάει η δαγκάνα)
# Τον βάζουμε μπροστά και λίγο ψηλά
target_pos = np.array([0.7, 0.0, 0.6])
target_visual = VisualSphere(
    prim_path="/World/Target", 
    name="target", 
    position=target_pos, 
    radius=0.03, 
    color=np.array([1.0, 0.0, 0.0]) # Κόκκινο χρώμα
)

# 6. Αρχικοποίηση του Κόσμου (Απαραίτητο πριν ρυθμίσουμε τον solver)
world.reset()

# 7. Ρύθμιση του Inverse Kinematics Solver (Lula)
# Το "arm_link_wr1" είναι συνήθως το τελευταίο link πριν τη δαγκάνα στον Spot
end_effector_name = "arm_link_wr1" 

solver = LulaKinematicsSolver(
    robot_description_path=None, 
    urdf_path=None, 
    container_path="/World/Spot"
)

print("Ο κώδικας εκτελείται επιτυχώς! Το simulation ξεκινάει...")

# 8. Το Simulation Loop
while simulation_app.is_running():
    # Προώθηση της φυσικής κατά ένα βήμα και rendering της εικόνας
    world.step(render=True)
    
    # Ζητάμε από τον αλγόριθμο να υπολογίσει τις γωνίες
    joint_targets, success = solver.compute_inverse_kinematics(
        target_position=target_pos,
        target_orientation=None, 
        end_effector_frame_name=end_effector_name
    )
    
    # Αν ο αλγόριθμος βρει λύση (δηλαδή ο στόχος είναι εντός εμβέλειας)
    if success:
        spot_robot.set_joint_position_targets(joint_targets)
    
# Τερματισμός όταν κλείσουμε το παράθυρο
simulation_app.close()