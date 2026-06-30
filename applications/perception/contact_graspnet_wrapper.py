# ==============================================================================
# FILE: src/perception/contact_graspnet_wrapper.py
# PURPOSE: Canonical inference wrapper for Contact-GraspNet (NVIDIA Labs).
#          Canonical replacement for contact_graspnet_engine.py.
#          Uses TensorFlow v1 Session API (tensorflow.compat.v1).
#          Predicts 6-DoF grasps from a point cloud via contact-point regression.
# ==============================================================================

# VRAM rules must be enforced before any TF/CUDA import.
from . import _tf_vram_guard  # noqa: F401 — sets TF_FORCE_GPU_ALLOW_GROWTH + XLA envvars

import os
import sys
import numpy as np

# --- PATH SETUP: allow Python to resolve Contact-GraspNet internal modules ---
_PERCEPTION_DIR   = os.path.dirname(os.path.abspath(__file__))
_CGN_DIR          = os.path.join(_PERCEPTION_DIR, 'contact_graspnet')
_CGN_MODULE_DIR   = os.path.join(_CGN_DIR, 'contact_graspnet')
_CGN_POINTNET_DIR = os.path.join(_CGN_DIR, 'pointnet2', 'utils')

for _p in [_CGN_DIR, _CGN_MODULE_DIR, _CGN_POINTNET_DIR]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    import tensorflow.compat.v1 as tf
    #tf.disable_eager_execution()
except ImportError as e:
    print(f"[ContactGraspNetWrapper] TensorFlow not found: {e}")
    print("  Install via: pip install tensorflow==2.12.0")
    tf = None

try:
    from contact_grasp_estimator import GraspEstimator
    import config_utils
except ImportError as e:
    print(f"[ContactGraspNetWrapper] Could not import GraspEstimator: {e}")
    print("  Ensure 'contact_graspnet/' submodule exists in src/perception/")
    GraspEstimator = None
    config_utils   = None

try:
    import open3d as o3d
except ImportError:
    o3d = None


_DEFAULT_CHECKPOINT = os.path.join(
    _PERCEPTION_DIR,
    "contact_graspnet",
    "checkpoints",
    "scene_test_2048_bs3_hor_sigma_001",
)


class ContactGraspNetWrapper:
    """
    Thin inference wrapper around the Contact-GraspNet TF1 model.

    Usage:
        wrapper = ContactGraspNetWrapper()
        grasp_pose, score = wrapper.infer(point_cloud_np)  # (N,3) float32
    """

    def __init__(self, checkpoint_dir: str = _DEFAULT_CHECKPOINT):
        print("[ContactGraspNetWrapper] Initializing TF1 inference session...")

        self.sess             = None
        self.grasp_estimator  = None

        if tf is None or GraspEstimator is None:
            return

        # 1. Load YAML config
        try:
            global_config = config_utils.load_config(
                checkpoint_dir, batch_size=1, arg_configs=[]
            )
        except Exception as e:
            print(f"[ContactGraspNetWrapper] Cannot load config from '{checkpoint_dir}': {e}")
            return

        # 2. Build network graph
        try:
            self.grasp_estimator = GraspEstimator(global_config)
            self.grasp_estimator.build_network()
        except Exception as e:
            print(f"[ContactGraspNetWrapper] Error building network: {e}")
            self.grasp_estimator = None
            return

        # 3. Create TF session — allow_growth mirrors the envvar set by config.py
        tf_config = tf.ConfigProto()
        tf_config.gpu_options.allow_growth = True
        tf_config.allow_soft_placement     = True
        self.sess = tf.Session(config=tf_config)

        # 4. Restore pre-trained weights
        saver = tf.train.Saver(save_relative_paths=True)
        try:
            self.grasp_estimator.load_weights(
                self.sess, saver, checkpoint_dir, mode='test'
            )
            print("[ContactGraspNetWrapper] Weights loaded successfully.")
        except Exception as e:
            print(f"[ContactGraspNetWrapper] Error loading checkpoint: {e}")
            self.grasp_estimator = None

    # ------------------------------------------------------------------
    def _preprocess(self, points: np.ndarray) -> np.ndarray:
        """Voxel-downsample if the cloud is too large, then cast to float32."""
        if len(points) > 20_000 and o3d is not None:
            pcd = o3d.geometry.PointCloud()
            pcd.points = o3d.utility.Vector3dVector(points)
            pcd = pcd.voxel_down_sample(voxel_size=0.005)
            points = np.asarray(pcd.points)
        return points.astype(np.float32)

    # ------------------------------------------------------------------
    def infer_topk(
        self,
        point_cloud_np: np.ndarray,
        k: int = 5,
        min_score: float = 0.1,
        nms_radius: float = 0.02,
    ):
        """
        Run Contact-GraspNet inference and return the top-k candidates,
        ranked by score and pruned with non-max suppression.

        Args:
            point_cloud_np : (N, 3) numpy array, camera/world coordinates.
            k              : max candidates to return.
            min_score      : drop anything below this confidence.
            nms_radius     : drop candidates within this many metres of a
                             higher-scoring one (default 2 cm).

        Returns:
            list of (pose6, score) tuples, sorted by score descending.
                pose6 : np.ndarray (6,) — [x, y, z, 0, π/2, 0] (top-down)
                score : float in [0, 1]
            Empty list if model unavailable or no candidate clears min_score.
        """
        if self.grasp_estimator is None or self.sess is None:
            print("[ContactGraspNetWrapper] Model not loaded — top-k unavailable.")
            return []

        pc_full = self._preprocess(point_cloud_np)
        print(f"[ContactGraspNetWrapper] Analysing cloud ({len(pc_full)} pts)...")

        try:
            pred_grasps_cam, scores, contact_pts, _ = (
                self.grasp_estimator.predict_scene_grasps(
                    self.sess, pc_full,
                    pc_segments={},
                    local_regions=False,
                    filter_grasps=False,
                    forward_passes=1,
                )
            )

            grasps       = pred_grasps_cam.get(-1, np.array([]))
            grasp_scores = scores.get(-1, np.array([]))

            if len(grasp_scores) == 0:
                print("[ContactGraspNetWrapper] No valid grasps found.")
                return []

            order = np.argsort(-grasp_scores)
            kept = []
            for idx in order:
                s = float(grasp_scores[idx])
                if s < min_score:
                    break
                center = grasps[idx][:3, 3]
                too_close = any(
                    np.linalg.norm(center - kp[0][:3]) < nms_radius for kp in kept
                )
                if too_close:
                    continue
                pose6 = np.array(
                    [center[0], center[1], center[2], 0.0, 1.57, 0.0],
                    dtype=np.float32,
                )
                kept.append((pose6, s))
                if len(kept) >= k:
                    break

            if kept:
                print(f"[ContactGraspNetWrapper] {len(kept)}/{k} candidates "
                      f"(top {kept[0][1]:.3f} → {kept[-1][1]:.3f})")
            else:
                print("[ContactGraspNetWrapper] No candidates above min_score.")
            return kept

        except Exception as e:
            print(f"[ContactGraspNetWrapper] Inference error: {e}")
            return []

    # ------------------------------------------------------------------
    def infer(self, point_cloud_np: np.ndarray):
        """
        Run Contact-GraspNet inference, return the best grasp.

        Backward-compatible thin wrapper around `infer_topk(k=1)`.

        Returns:
            grasp_pose: np.ndarray (6,) — [x, y, z, roll, pitch, yaw]
            score:      float — confidence in [0, 1].
            Returns a safe-default pose on failure.
        """
        candidates = self.infer_topk(point_cloud_np, k=1)
        if not candidates:
            return np.array([0.5, 0.0, 0.2, 0.0, 1.57, 0.0]), 0.0
        pose6, score = candidates[0]
        print(f"[ContactGraspNetWrapper] Best grasp at {pose6[:3]}, score={score:.3f}")
        return pose6, score

    # ------------------------------------------------------------------
    def __del__(self) -> None:
        """Close the TF Session. Guards with hasattr in case __init__ raised
        before self.sess was assigned (avoids AttributeError on GC)."""
        if hasattr(self, 'sess') and self.sess is not None:
            self.sess.close()
