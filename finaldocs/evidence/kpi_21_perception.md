# KPI 2.1 — Perception pipeline (Contact-GraspNet 6-DoF top-k)

**Validated:** 2026-06-02
**Repo:** /home/spot/Desktop/SPOT-ARM-REPOSITORY (branch `demo`)
**Verdict:** COMPLETE (high confidence)

Convention below: **[VERIFIED-NOW]** = I checked the file/log/artifact in this
session. **[DOC]** = stated in the repo (journal/summary) but not independently
re-run by me (e.g. the on-NX `docker logs`, which live on the Jetson).

---

## Claim (from docs/kpi_math_summary.md:14-44)

The robot does not REACH blind. It (1) builds a scene point cloud, (2) runs
Contact-GraspNet (NVIDIA Labs, TF 2.12), (3) gets `(grasps_SE3[N], scores[N])`,
(4) ranks by contact-confidence score, applies a `score >= 0.10` floor + 2 cm
translation NMS, takes top `k = 5`, and (5) feeds the top candidate to the REACH
waypoint. The pipeline must run BOTH locally (`.cgn_venv` subprocess on the
desktop GPU) AND on the Jetson Xavier NX over ROS 2.

---

## What I verified

### A. The pipeline turns a point cloud into RANKED top-k 6-DoF candidates

**[VERIFIED-NOW]** Ranking + filtering logic — `applications/perception/grasp_infer.py:180-268`
(`GraspInfer.infer_topk`):
- Calls the real Contact-GraspNet network:
  `pred_grasps, scores, _, _ = self.grasp_estimator.predict_scene_grasps(self.sess, pc, ...)`
  (line 224). I confirmed this method exists with a matching signature at
  `applications/perception/contact_graspnet/contact_grasp_estimator.py:230`
  (`def predict_scene_grasps(self, sess, pc_full, pc_segments={}, local_regions=False, filter_grasps=False, forward_passes=1)`).
- `order = np.argsort(-grasp_scores)` (line 240) — descending score rank.
- `if s < min_score: break` (line 244) — score floor (default 0.10).
- NMS: `np.linalg.norm(center - kp[0][:3]) < nms_radius` drop (lines 248-251, default 0.02 m = 2 cm).
- `if len(kept) >= k: break` (line 258) — cap at k=5.
- Each output is a 6-vector `[x, y, z, 0.0, 1.57, 0.0]` (line 253-256) = 6-DoF pose
  (translation from the network grasp SE3 `grasps[idx][:3,3]`, top-down π/2 pitch).
- Returns `List[(pose6, score)]` sorted descending; empty list on no-model /
  empty-cloud / nothing-above-floor (lines 212-218, 235-237).
This matches the math in the summary exactly (argsort → score>=0.10 → 2cm NMS → k=5).

**[VERIFIED-NOW]** Real model artifacts are present (not a stub):
- Checkpoint `applications/perception/contact_graspnet/checkpoints/scene_test_2048_bs3_hor_sigma_001/`
  contains `model.ckpt-144144.data-00000-of-00001` (27.86 MB), `.index`, `config.yaml`,
  and a 2.5 MB `log_train.txt` — the published NVlabs CGN weights.
- CGN module present: `contact_grasp_estimator.py`, `contact_graspnet.py`, `config_utils.py`, etc.
- Compiled PointNet2 GPU ops present (the GPU-only custom ops CGN needs):
  `pointnet2/tf_ops/{sampling/tf_sampling_so.so, grouping/tf_grouping_so.so, 3d_interpolation/tf_interpolate_so.so}`.
- The local TF venv exists: `.cgn_venv/bin/python -> python3.10`.

**[VERIFIED-NOW]** Cloud generation feeds the network a body-frame cloud —
`applications/spot_setup.py:1013-1114` (`_capture_cloud_for_graspnet`):
- Raycasts PhysX through a workspace camera (`raycast_closest`), collects world
  hits, transforms world→body via `body_inv @ hits_hom`, resamples to exactly
  **2048 points** (CGN input size). Returns None / synthetic fallback if <256 hits.
- numpy-2.x-safe (bypasses the renderer) — a deliberate fix away from the broken
  depth-annotator path (kept as `_capture_cloud_for_graspnet_legacy_depth`).

### B. The top candidate CAN feed the REACH waypoint

**[VERIFIED-NOW]** `applications/spot_setup.py:_override_targets_with_ik`
(lines 2920-2933, 2956-2980): when `self._candidate_grasps` is non-empty it sets
`reach_xyz_body = pose6[:3] + [0,0,0.18]` from the active candidate, logs
`[CGN] REACH ← candidate i/N score=...`, and solves IK for the REACH joint
target from that pose. Only REACH is retargeted; PRE_GRASP/DESCEND/GRASP/LIFT stay
cube-anchored (graceful degradation — documented at lines 2916-2919).

**[VERIFIED-NOW]** This actually happened in real logs (CGN-steered REACH):
- `logs/grasp_runs/20260602T210527_V/run1/manifest.json:86-87`:
  `"[CGN] REACH ← candidate 0/4 score=0.449 body=(0.27,0.04,-0.18)"` then
  `"[IK-TOP] REACH body=(0.27,0.04,-0.18) sh0=+0.13 sh1=-1.29 el0=+2.44 ..."`
- `logs/grasp_runs/20260602T204005/run1/manifest.json:74`:
  `"[CGN] REACH ← candidate 0/4 score=0.378 body=(0.27,-0.05,-0.26)"`
So the candidate→REACH→IK→joint-target path is exercised end-to-end with real numbers.

### C. Runs LOCALLY (.cgn_venv subprocess) — VERIFIED

**[VERIFIED-NOW]** Factory `applications/perception/__init__.py:25-35` selects
`ContactGraspNetClient` (local) by default. Local client
`applications/perception/cgn_client.py` lazy-spawns `.cgn_venv` Python running
`-m applications.perception.cgn_server` with a CLEAN env (avoids Isaac's Py3.11
stdlib leaking into the venv's Py3.10) and injects the nvidia-* wheel lib dirs into
`LD_LIBRARY_PATH` so TF finds CUDA (lines 79-105). Talks line-delimited JSON;
keeps the model loaded between calls.

**[VERIFIED-NOW]** Server `applications/perception/cgn_server.py` saves real stdout,
redirects all incidental prints to stderr (clean JSON channel), and dispatches
`ping`/`init`/`infer_topk` → `GraspInfer.infer_topk` (lines 70-88).

**[VERIFIED-NOW]** Live local-transport logs (the actual desktop session):
- `logs/launch3.log:602-607`:
  ```
  [CGN] lazy-spawning Contact-GraspNet client (transport=local)...
  [CGN] Contact-GraspNet client ready (transport=local).
  [CGN] RAYCAST cloud 2048 pts (11ms), mean body=(+0.66,+0.05,-0.50)
  [CGN] 5 candidate(s) (top 0.404 → 0.298)
  ...
  [IK-TOP] REACH body=(0.36,0.05,-0.48) sh0=+0.12 ...
  ```
- `logs/launch3.log` has **5 distinct inference cycles**; candidate counts vary
  (8× "5 candidate(s)", 2× "4 candidate(s)") with varying top/bottom scores
  (0.404→0.298, 0.667→0.478, 0.538→0.355, 0.656→0.575, 0.356→0.264). Variable
  count + variable scores = real network + NMS output, not a hardcoded stub.
- Same `transport=local` + ranked candidates also in `logs/demo_session.log:2-5`
  and four `logs/grasp_runs/*/run1/manifest.json` files.

### D. Runs on the NX over ROS — DOCUMENTED + USER-CONFIRMED (code verified by me)

**[VERIFIED-NOW]** ROS transport is fully wired and present in source:
- Factory returns `ContactGraspNetRosClient` when `GRASPNET_TRANSPORT=ros`
  (`__init__.py:28-32`).
- Desktop ROS client `applications/perception/cgn_client_ros.py` (committed in
  `e7c7aa5`, now tracked + clean): publishes the flat 2048×3 cloud as
  `Float32MultiArray` with seq tag `layout.dim[0].label="req:<seq>"`, waits up to
  8 s for cross-subnet DDS discovery, condvar-waits on the MATCHING seq, drops
  stale responses (lines 168-245). Identical public interface to the local client.
- NX node `applications/ros2/graspnet_node.py`: pre-warms `GraspInfer` before
  spin, parses the Float32MultiArray cloud, runs `gi.infer_topk(cloud, k=5,
  min_score=0.1, nms_radius=0.02)` (line 131), echoes the request seq back, logs
  `cloud #i: N pts → M candidates (ms)` (lines 149-152).
- Topic constants `CLOUD_TOPIC=/spot/perception/cloud`,
  `CAND_TOPIC=/spot/perception/candidates` in `applications/ros2/__init__.py`.
- `e7c7aa5` is confirmed an ancestor of HEAD (`git merge-base --is-ancestor` → YES).
- All 7 perception/ROS modules `py_compile` clean.

**[DOC]** Live NX round-trip — `docs/journal.md:172-205` (2026-06-02), live
B-press with `GRASPNET_TRANSPORT=ros SPOT_BRAIN_TRANSPORT=ros`:
```
[CGN] Contact-GraspNet client ready (transport=ros).
[CGN] RAYCAST cloud 2048 pts (11ms)
[CGN] 5 candidate(s) (top 0.405 → 0.306)
[CGN] REACH ← candidate 0/4 score=0.405 body=(0.22,0.00,-0.21)
```
and on the NX: `cloud #3: 2048 pts → 5 candidates (629 ms)`. Demo progressed
REACH→PRE_GRASP→DESCEND→GRASP.
**Status in journal: ✅ "Pipeline confirmed by user"** — user wrote
"ναι τρέχει μέσα από nx" ("yes it runs through the NX"), journal.md:200-203.
NX steady-state inference **476 ms** (vs 129 ms RTX 5080, 3.7× slowdown);
ROS round-trip **816 ms** (journal.md:165-171).

I could not independently re-run the NX side from this desktop (the NX `docker
logs` live on the Jetson, and the rule forbids launching Isaac here). The desktop
`logs/` dir therefore has no `transport=ros` lines — expected, because NX-side
inference logs to the container on the Jetson, not to this repo's logs/. Code
path + journal + explicit user confirmation are the basis for the ROS half.

### E. The V-flow "cube-truth" steering is a grasp-accuracy choice, NOT a perception failure

**[VERIFIED-NOW]** This is the key correctness point. In the new V-key flow the
perception pipeline STILL RUNS every cycle and STILL produces ranked top-k — only
the *steering* of REACH is switched to cube ground-truth:
- `logs/launch3.log:604-607` (V-flow run):
  ```
  [CGN] RAYCAST cloud 2048 pts (11ms) ...
  [CGN] 5 candidate(s) (top 0.404 → 0.298)
  [V] GraspNet detected 5 candidate(s); approach uses cube ground-truth (candidate not steering)
  [IK-TOP] REACH body=(0.36,0.05,-0.48) ...
  ```
  Perception emitted 5 ranked candidates; the demo logged them, then chose to aim
  REACH at the cube's true pose instead.
- Rationale in `docs/journal.md:43-78` + `:182-189`: the CGN top candidate steered
  REACH ~14-30 cm off the cube, so the grasp missed. Journal explicitly states
  "**NOT a ROS-pipeline issue** ... the model output itself is what's spurious"
  (line 186-189) — i.e. a downstream grasp-accuracy/quality decision, exactly as
  the KPI framing says. Perception (cloud → ranked 6-DoF top-k) is unaffected.
- Code: `applications/spot_setup.py:2269-2272` runs `_infer_grasps_for_demo()`
  (logs `[CGN]`) then forces `self._candidate_grasps = []` so `_override` falls
  back to `cube_body + 18 cm`.

---

## Evidence with numbers (summary table)

| Item | Value | Source (clickable) |
|------|-------|--------------------|
| Top-k pipeline (rank+floor+NMS+k) | argsort → score≥0.10 → 2cm NMS → k=5 | grasp_infer.py:240-258 |
| CGN network call | `predict_scene_grasps(...)` | grasp_infer.py:224 / contact_grasp_estimator.py:230 |
| Cloud size into network | 2048 pts, body-frame, PhysX raycast | spot_setup.py:1100-1114 |
| Checkpoint | model.ckpt-144144 (27.86 MB) | .../checkpoints/scene_test_2048_bs3_hor_sigma_001/ |
| PointNet2 ops | 3 compiled .so present | .../pointnet2/tf_ops/{sampling,grouping,3d_interpolation}/ |
| Local transport (live) | `transport=local`, 5 cycles, 4-5 cands each | logs/launch3.log:602-607 |
| Candidate score ranges (local) | 0.404→0.298, 0.667→0.478, 0.538→0.355, 0.656→0.575, 0.356→0.264 | logs/launch3.log |
| CGN-steered REACH (live) | `REACH ← candidate 0/4 score=0.449 body=(0.27,0.04,-0.18)` | logs/grasp_runs/20260602T210527_V/run1/manifest.json:86 |
| ROS transport (live, doc) | `transport=ros`; NX `cloud #3: 2048 pts → 5 candidates (629 ms)` | docs/journal.md:176-180 |
| NX inference latency | 476 ms steady (3.7× RTX 5080's 129 ms) | docs/journal.md:165-167 |
| ROS round-trip | 816 ms (476 infer + 340 ROS/DDS) | docs/journal.md:170-171 |
| Desktop steady-state | ~119-129 ms FP32, RTX 5080 | kpi_math_summary.md:43-44 |
| ROS client committed | e7c7aa5 (ancestor of HEAD) | git log / merge-base |
| Syntax | 7/7 perception+ROS modules py_compile OK | this session |

---

## Gaps

1. **NX live round-trip not independently re-run by me.** The `transport=ros`
   evidence is journal text + an explicit user confirmation ("ναι τρέχει μέσα από
   nx", journal.md:200), not a log I produced this session — the NX is a separate
   machine and the harness rule forbids launching Isaac here. Code path is fully
   present and syntax-clean; this is a "could not re-execute", not a "missing".
2. **k / min_score / nms_radius are hardcoded on the NX side** in Phase 2
   (`cgn_client_ros.py:211-220` warns if caller overrides differ from
   k=5/min=0.1/nms=0.02; `graspnet_node.py:131` bakes them in). The desktop client
   forwards them; the NX ignores them. Cosmetic for the demo (defaults match), but
   the two transports are not 100% parameter-symmetric. Phase 3 TODO per the code.
3. **kpi_math_summary.md is partly STALE** vs the authoritative journal: its live
   excerpt (line 38) shows a SYNTHETIC cloud and says steady-state "119 ms"; the
   current default path is the PhysX RAYCAST cloud (spot_setup.py:1013) and the
   journal records 129 ms FP32 / 120 ms FP16 on desktop, 476 ms on NX. Numbers are
   the same order; the summary just predates the raycast switch + NX bring-up.
4. **Candidate score quality is low (~0.3-0.67 top score) and spatially spurious**
   — the reason the V-flow stopped steering with it. This is a grasp-QUALITY issue
   (out of scope for "perception pipeline runs / produces ranked top-k"), but worth
   flagging: the pipeline works mechanically; the *usefulness* of its top pose on
   this floor-cube scene is poor.

## What closes it to 100%

- Re-run one live `GRASPNET_TRANSPORT=ros` B-press and capture BOTH the desktop
  `[CGN] ... (transport=ros)` lines AND the NX-side `docker logs spot_graspnet`
  (`cloud #N: 2048 pts → 5 candidates (...ms)`) into this repo's logs/ — so the
  ROS half has self-produced log evidence, not just journal + verbal confirmation.
- Plumb k/min_score/nms_radius through the ROS wire (remove the Phase-2 hardcode)
  so both transports are parameter-symmetric.
- Refresh kpi_math_summary.md KPI 2.1 to the raycast cloud + current latencies.

These are polish items. The KPI as scoped — point cloud → ranked top-k 6-DoF
candidates → feeds REACH, running both locally and on the NX over ROS — is
**COMPLETE**: local path verified live by me, ROS path verified in code + confirmed
live by the user.
