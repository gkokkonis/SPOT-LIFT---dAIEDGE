# ==============================================================================
# FILE: src/perception/grasp_infer.py
# PURPOSE: Grasp prediction module for the SPOT-LIFT perception pipeline.
#          Accepts a preprocessed (N, 3) point cloud from CameraHandler and
#          outputs the best 6-DoF grasp pose via Contact-GraspNet (TF 2.12).
#
# VRAM RULE (constitution §3 — The Golden Rule of Memory Management):
#   `import config` MUST be the very first import in this file.
#   It sets TF_FORCE_GPU_ALLOW_GROWTH=true and XLA_PYTHON_CLIENT_PREALLOCATE=false
#   before any TensorFlow symbol is resolved by the Python import system.
#   Moving or removing this line will cause VRAM pre-allocation and OOM errors.
# ==============================================================================

# PEP 563: defer evaluation of all annotations to strings. Required so
# the same file can be parsed on the desktop's Python 3.10 (.cgn_venv,
# where `tuple[X, Y]` works fine as an annotation) AND on the Jetson
# container's Python 3.8 (where the same subscript raises
# `TypeError: 'type' object is not subscriptable`). The __future__
# import MUST come before any other import. It loads no module — just
# changes how the compiler treats annotations — so it's safe to put
# above the VRAM guard.
from __future__ import annotations

from . import _tf_vram_guard  # noqa: F401 — VRAM guard; MUST precede ALL TF/CUDA imports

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

# TensorFlow 2.12 accessed via the v1 compatibility API (required by Contact-GraspNet).
# The env vars set by config.py above ensure allow_growth is active before this import.
try:
    import tensorflow.compat.v1 as tf
    tf.disable_eager_execution()
except ImportError as e:
    print(f"[GraspInfer] TensorFlow not found: {e}")
    print("  Install via: pip install tensorflow==2.12.0")
    tf = None

try:
    from contact_grasp_estimator import GraspEstimator
    import config_utils
except ImportError as e:
    print(f"[GraspInfer] Could not import GraspEstimator: {e}")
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

# Points above this threshold trigger a safety downsample before inference.
# The cloud is already preprocessed by CameraHandler, so this is a guard only.
_MAX_CLOUD_POINTS  = 20_000
_DOWNSAMPLE_VOXEL  = 0.005   # metres — fine voxel preserves grasp-quality detail

# Safe fallback pose returned when the model is unavailable or inference fails.
_SAFE_DEFAULT_POSE = np.array([0.5, 0.0, 0.2, 0.0, 1.57, 0.0], dtype=np.float32)


class GraspInfer:
    """
    Contact-GraspNet inference module for SPOT-LIFT.

    Accepts a preprocessed (N, 3) float32 point cloud — already floor-cropped
    and voxel-downsampled by CameraHandler — and returns the best 6-DoF grasp
    pose predicted by Contact-GraspNet.

    Usage
    -----
        gi = GraspInfer()
        grasp_pose, score = gi.infer(point_cloud_np)   # (N, 3) float32

    Returns
    -------
    grasp_pose : np.ndarray, shape (6,)
        [x, y, z, roll, pitch, yaw].  pitch is fixed to π/2 (top-down approach).
    score : float
        Contact-GraspNet confidence in [0, 1].  0.0 on failure or no model.
    """

    def __init__(self, checkpoint_dir: str = _DEFAULT_CHECKPOINT) -> None:
        print("[GraspInfer] Loading Contact-GraspNet (TF 2.12 / TF1 Session API)...")

        self.sess            = None
        self.grasp_estimator = None

        if tf is None or GraspEstimator is None:
            print("[GraspInfer] Dependencies missing — inference will return safe defaults.")
            return

        # 1. Load YAML config from checkpoint directory
        try:
            global_config = config_utils.load_config(
                checkpoint_dir, batch_size=1, arg_configs=[]
            )
        except Exception as e:
            print(f"[GraspInfer] Cannot load config from '{checkpoint_dir}': {e}")
            return

        # 2. Build network graph
        try:
            self.grasp_estimator = GraspEstimator(global_config)
            self.grasp_estimator.build_network()
        except Exception as e:
            print(f"[GraspInfer] Error building network: {e}")
            self.grasp_estimator = None
            return

        # 3. Create TF1 Session — allow_growth mirrors the envvar already set by config.py
        tf_cfg = tf.ConfigProto()
        tf_cfg.gpu_options.allow_growth = True
        tf_cfg.allow_soft_placement     = True

        # Optional FP16 mixed-precision graph rewrite (env: GRASPNET_FP16=1).
        # Defense-in-depth: _tf_vram_guard already sets the env var, but the
        # ConfigProto rewriter flag is what the in-process grappler reads.
        if os.environ.get('GRASPNET_FP16', '').strip().lower() in ('1', 'true', 'yes', 'on'):
            from tensorflow.core.protobuf import rewriter_config_pb2
            tf_cfg.graph_options.rewrite_options.auto_mixed_precision = (
                rewriter_config_pb2.RewriterConfig.ON
            )
            print("[GraspInfer] FP16 auto mixed-precision graph rewrite: ON")

        # Optional XLA session-level JIT (env: GRASPNET_XLA=1).
        if os.environ.get('GRASPNET_XLA', '').strip().lower() in ('1', 'true', 'yes', 'on'):
            tf_cfg.graph_options.optimizer_options.global_jit_level = (
                tf.OptimizerOptions.ON_1
            )
            print("[GraspInfer] XLA session-level JIT: ON_1")

        self.sess = tf.Session(config=tf_cfg)

        # 4. Restore pre-trained weights
        saver = tf.train.Saver(save_relative_paths=True)
        try:
            self.grasp_estimator.load_weights(
                self.sess, saver, checkpoint_dir, mode='test'
            )
            print("[GraspInfer] Weights loaded. Ready for inference.")
        except Exception as e:
            print(f"[GraspInfer] Error loading checkpoint: {e}")
            self.grasp_estimator = None

    # ------------------------------------------------------------------
    def _maybe_downsample(self, points: np.ndarray) -> np.ndarray:
        """
        Safety guard: voxel-downsample only when the cloud exceeds
        _MAX_CLOUD_POINTS.  CameraHandler normally handles this upstream;
        this path fires only if an unusually dense cloud is passed in.
        """
        if len(points) > _MAX_CLOUD_POINTS and o3d is not None:
            pcd = o3d.geometry.PointCloud()
            pcd.points = o3d.utility.Vector3dVector(points)
            pcd = pcd.voxel_down_sample(voxel_size=_DOWNSAMPLE_VOXEL)
            points = np.asarray(pcd.points)
        return points.astype(np.float32)

    # ------------------------------------------------------------------
    def infer_topk(
        self,
        point_cloud: np.ndarray,
        k: int = 5,
        min_score: float = 0.1,
        nms_radius: float = 0.02,
    ) -> "list[tuple[np.ndarray, float]]":
        """
        Predict the top-k 6-DoF grasps for a point cloud, ranked by score
        and pruned with non-max suppression.

        Parameters
        ----------
        point_cloud : np.ndarray, shape (N, 3), float32
            Preprocessed object point cloud from CameraHandler.
        k : int
            Maximum number of candidates to return.
        min_score : float
            Minimum confidence to keep a candidate.
        nms_radius : float
            Drop any candidate whose translation lies within this many
            metres of a higher-scoring one (default 2 cm).

        Returns
        -------
        list of (grasp_pose, score) tuples, sorted by score descending.
            grasp_pose : np.ndarray, shape (6,)  — [x, y, z, roll, pitch, yaw]
                          pitch fixed to π/2 (top-down approach).
            score      : float                    — confidence in [0, 1].
        Empty list if the model is unavailable, the cloud is empty, or
        no candidate clears `min_score`.
        """
        if self.grasp_estimator is None or self.sess is None:
            print("[GraspInfer] Model not loaded — top-k inference unavailable.")
            return []

        if len(point_cloud) == 0:
            print("[GraspInfer] Empty point cloud received.")
            return []

        pc = self._maybe_downsample(point_cloud)
        print(f"[GraspInfer] Running top-{k} inference on {len(pc)}-point cloud...")

        try:
            pred_grasps, scores, _, _ = self.grasp_estimator.predict_scene_grasps(
                self.sess, pc,
                pc_segments={},
                local_regions=False,
                filter_grasps=False,
                forward_passes=1,
            )

            grasps       = pred_grasps.get(-1, np.array([]))
            grasp_scores = scores.get(-1, np.array([]))

            if len(grasp_scores) == 0:
                print("[GraspInfer] No valid grasps predicted.")
                return []

            # Sort by score descending
            order = np.argsort(-grasp_scores)
            kept: "list[tuple[np.ndarray, float]]" = []
            for idx in order:
                s = float(grasp_scores[idx])
                if s < min_score:
                    break  # remaining scores are even lower
                center = grasps[idx][:3, 3]
                # Non-max suppression: drop if too close to an already-kept candidate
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

            print(f"[GraspInfer] Returning {len(kept)}/{k} candidates "
                  f"(top score {kept[0][1]:.3f} → {kept[-1][1]:.3f})"
                  if kept else "[GraspInfer] No candidates above min_score.")
            return kept

        except Exception as e:
            print(f"[GraspInfer] Inference error: {e}")
            return []

    # ------------------------------------------------------------------
    def infer(self, point_cloud: np.ndarray) -> tuple[np.ndarray, float]:
        """
        Predict the single best 6-DoF grasp for a point cloud.

        Backward-compatible thin wrapper around `infer_topk(k=1)`.

        Returns
        -------
        grasp_pose : np.ndarray, shape (6,)  — [x, y, z, roll, pitch, yaw]
        score      : float                    — Contact-GraspNet confidence.
        Returns a safe-default pose on failure.
        """
        candidates = self.infer_topk(point_cloud, k=1)
        if not candidates:
            return _SAFE_DEFAULT_POSE.copy(), 0.0
        pose6, score = candidates[0]
        print(f"[GraspInfer] Best grasp: xyz={pose6[:3]}  score={score:.3f}")
        return pose6, score

    # ------------------------------------------------------------------
    def __del__(self) -> None:
        """Close the TF Session. hasattr guard prevents AttributeError if
        __init__ raised before self.sess was assigned (e.g. missing TF)."""
        if hasattr(self, 'sess') and self.sess is not None:
            self.sess.close()
