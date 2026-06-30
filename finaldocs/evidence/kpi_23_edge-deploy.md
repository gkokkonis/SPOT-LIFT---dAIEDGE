# KPI 2.3 — Deployment on Jetson Xavier NX (edge intelligence)

**Validated:** 2026-06-02 (live, this session)
**Verdict:** COMPLETE — now LIVE-verified, not just documented
**Confidence:** high

---

## Claim

The edge-intelligence deployment is real: Contact-GraspNet (perception) and the
EKF Bayesian decision brain run as live Docker containers on a Jetson Xavier NX,
reachable over cross-machine ROS 2 (CycloneDDS unicast, `ROS_DOMAIN_ID=42`).
The desktop Isaac Sim offloads grasp inference to the Tegra over the wire and
gets top-k candidates back. User confirmed the live pipeline.

---

## What I verified (LIVE this session, via SSH to jetson@192.168.2.140)

All commands run non-interactively over SSH key (no Isaac launched, no container
restart/rebuild — read + measure only, per gentle mode). SSH is intermittent
(~retries needed); ICMP ping unreliable on this link, so liveness judged by SSH/TCP.

### 1. Host + both containers UP

```
$ ssh ... "echo HOST=\$(hostname); uptime; docker ps --format '{{.Names}}: {{.Status}} ({{.Image}})'"
HOST=jetson-x
 23:05:43 up 2 days, 11:14,  1 user,  load average: 0,21, 0,18, 0,11
spot_graspnet: Up 7 hours (spot_graspnet:latest)
spot_brain: Up 26 years (eb3cec887daa)
```

- `spot_graspnet` UP 7 hours.
- `spot_brain` "Up 26 years" — NOT an error: the brain container's clock is set
  to ~1999 epoch (see its log timestamps `0946688489.x`), so Docker's uptime math
  is garbage. The process is genuinely alive (proven below).

### 2. Both ROS nodes are LIVE processes (not zombie containers)

```
$ ssh ... "docker top spot_brain; docker top spot_graspnet"
spot_brain:
  PID 2419  PPID 2396  STIME Μαΐ31  TIME 03:47:34  CMD python3 /workspace/applications/ros2/brain_node.py
spot_graspnet:
  PID 39261 PPID 39237 STIME 16:23  TIME 00:01:00  CMD python3 /workspace/applications/ros2/graspnet_node.py
```

- Brain has accumulated **3h47m of CPU time** since May 31 → genuinely running.
- GraspNet started 16:23 today (matches the "Up 7 hours" in docker ps).

### 3. GraspInfer loaded + REAL inference happened (spot_graspnet logs)

```
$ ssh ... "docker logs --tail 60 spot_graspnet 2>&1"
[graspnet_node] pre-warming GraspInfer …
[tf_vram_guard] fp16=False xla=False (GRASPNET_FP16=set, GRASPNET_XLA=set to toggle)
[GraspInfer] Loading Contact-GraspNet (TF 2.12 / TF1 Session API)...
('loading ', '.../checkpoints/scene_test_2048_bs3_hor_sigma_001/model.ckpt-54054')
[GraspInfer] Weights loaded. Ready for inference.
[graspnet_node] GraspInfer load took 31.8s
[INFO] [...] [spot_graspnet]: spot_graspnet online — sub /spot/perception/cloud, pub /spot/perception/candidates
[GraspInfer] Running top-5 inference on 2048-point cloud...
Generated 200 grasps
[GraspInfer] Returning 5/5 candidates (top score 0.464 → 0.396)
[INFO] [...] [spot_graspnet]: cloud #1: 2048 pts → 5 candidates (13632 ms)
[INFO] [...] [spot_graspnet]: cloud #2: 2048 pts → 5 candidates (563 ms)
[GraspInfer] Returning 5/5 candidates (top score 0.405 → 0.306)
[INFO] [...] [spot_graspnet]: cloud #3: 2048 pts → 5 candidates (629 ms)
```

All live latency samples pulled from the FULL log (`grep 'candidates ('`):

| cloud | candidates | latency  | note                    |
|-------|-----------|----------|-------------------------|
| #1    | 5         | 14115 ms | cold start (graph JIT)  |
| #2    | 5         |   587 ms | warm                    |
| #1    | 5         | 13632 ms | cold start (2nd boot)   |
| #2    | 5         |   563 ms | warm                    |
| #3    | 5         |   629 ms | warm                    |

- **Steady-state (warm) inference on Tegra: 563 / 587 / 629 ms.**
- The `cloud #3: ... 5 candidates (629 ms)` line is the SAME line documented in
  the journal (2026-06-02, line 180) — my live capture reproduces it verbatim.
- Cold-start ~13–14 s is the PTX-JIT first inference (journal line 164 says "~16 s").

### 4. Brain alive + EKF variant (spot_brain logs)

```
$ ssh ... "docker logs --tail 40 spot_brain 2>&1"
... (many CycloneDDS 'ddsi_udp_conn_write ... failed retcode -1' lines — DDS
     retrying stale peers 192.168.11.31 / 192.168.2.140; benign discovery noise)
[INFO] [0946688489.x] [spot_brain]: brain variant: ekf
[INFO] [0946688489.x] [spot_brain]: spot_brain online — waiting for observations…
```

- Brain reports **`brain variant: ekf`** and **`spot_brain online`**.
- It is "waiting for observations" because no Isaac B-press is feeding it right
  now (gentle mode = no sim). That is the expected idle state of a live node, not
  a failure. No live mass-estimate line is present in the current idle log; the
  2% mass-error figure is from the smoke test (journal line 169), not reproduced
  here because reproducing it requires launching Isaac (forbidden this session).

### 5. Cross-machine ROS config matches the documented setup

```
$ ssh ... "docker exec spot_graspnet env | grep -E 'ROS_|CYCLO|RMW'"
RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
ROS_DOMAIN_ID=42
CYCLONEDDS_URI=file:///workspace/config/cyclonedds.xml
ROS_DISTRO=humble
ROS_ROOT=/opt/ros/humble
ROS_PYTHON_VERSION=3

$ ssh ... "docker exec spot_brain env | grep -E 'ROS_DOMAIN|RMW|CYCLO'"
ROS_DOMAIN_ID=42
CYCLONEDDS_URI=file:///workspace/config/cyclonedds.xml
RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
```

- Both containers: ROS 2 Humble, `ROS_DOMAIN_ID=42`, `rmw_cyclonedds_cpp`, unicast
  `cyclonedds.xml` — exactly the cross-machine config the task describes.

### 6. Live image footprint

```
$ ssh ... "docker images | grep -E 'spot_graspnet|spot_brain|dustynv'"
spot_graspnet:latest                       13GB   (created 10 hours ago)
spot_brain:latest                          10.9GB (created 2 weeks ago)
dustynv/ros:humble-ros-base-l4t-r35.3.1    10.9GB (created 2 years ago)
```

### 7. Git commits referenced by the journal exist

```
$ git log --oneline -1 <sha>
e7c7aa5 feat(jetson): GraspNet on NX — Phase 1+2 working end-to-end via ROS
f952b27 feat(jetson): launcher exports vendored ROS env + CycloneDDS unicast
c219aea feat(jetson): GraspNet on NX — Phase 1 scaffolding (container + ROS node)
acc0863 perf(cgn): FP16 + XLA toggles, fresh-subprocess bench, measured 7% speedup
```

---

## Cross-check vs docs/journal.md (2026-06-02 NX entry, lines 80–214)

| Journal claim | Live finding | Match? |
|---|---|---|
| `cloud #3: 2048 pts → 5 candidates (629 ms)` (line 180) | identical line in live log | ✅ exact |
| Steady-state inference 476 ms (line 165) | live warm = 563/587/629 ms | ⚠️ same order, ~20–30% higher (see Gaps) |
| GraspInfer cold load ~33 s (line 163) | live "load took 31.8s" / "33.3s" | ✅ |
| First inference (PTX JIT) ~16 s (line 164) | live cold = 13.6 / 14.1 s | ✅ ~ |
| brain variant ekf, "online" (line 418) | live `brain variant: ekf` + `online` | ✅ |
| Brain mass 0.102 vs 0.10 = 2% err (line 169) | NOT reproduced (idle brain, no sim) | ➖ documented-only |
| Live B-press transport=ros, user-confirmed (lines 172–202) | NOT re-run (gentle mode) | ➖ documented-only |
| containers `spot_brain ~88 MB`, `spot_graspnet ~700 MB` (line 206) | live: 10.9 GB / 13 GB total | ❌ journal MB figure is layer-delta, not total image size |

Journal status (line 203): **"✅ Pipeline confirmed by user"** with the user's own
words "ναι τρέχει μέσα από nx" ("yes it runs through nx"). Visual "smooth grasp"
still pending (separate V-key workstream — NOT a deployment concern).

---

## STALE-DOC FLAG

`docs/kpi_math_summary.md:218` states:

> **Jetson Xavier execution.** *In flight — see `docs/jetson_port_plan.md` for
> phased rollout.*

This is **STALE and contradicts reality**: the NX containers are live, the
pipeline is user-confirmed, and four commits (c219aea, acc0863, e7c7aa5, f952b27)
landed the deployment. Per the validation hierarchy (journal.md is authoritative
and newer than kpi_math_summary.md), the journal's ✅ wins. The summary line
should be updated to "Done / live on jetson-x" with the 476–629 ms figures.

---

## Gaps (what is NOT verified this session)

1. **Live inference latency is 563–629 ms warm, vs the journal's headline 476 ms.**
   Same ballpark and clearly real, but the exact 476 ms was not reproduced — likely
   a best-case warm run or measured before extra overhead. The 476 ms figure should
   be treated as a documented best-case, not a guaranteed steady-state; 550–650 ms
   is the honest live range.
2. **End-to-end live B-press (Isaac → NX → candidates → REACH) NOT re-run** — gentle
   mode forbids launching Isaac. The graspnet node IS actively serving (cloud
   #1/#2/#3 processed), but the desktop-side `[CGN] REACH ← candidate ...` loop was
   not re-observed live; it rests on the journal + user confirmation.
3. **Brain 2% mass error NOT reproduced** — the brain is idle ("waiting for
   observations"); reproducing the estimate needs a live observation stream from Isaac.
4. **`ros2 topic list` from inside the container could not be run** — the dustynv
   image has no `/opt/ros/humble/setup.bash` (custom layout) and `ros2` is not on
   the default exec PATH; the nodes use rclpy directly. Topic liveness is instead
   proven by the node's own log ("sub /spot/perception/cloud, pub
   /spot/perception/candidates" + 3 clouds served).
5. **Journal container-size figures (~88 MB / ~700 MB) are wrong vs live (10.9 / 13 GB)** —
   minor doc inaccuracy; the MB numbers are the layer delta over the shared base,
   not total image size. Does not affect the deployment verdict.

---

## What closes it to 100%

- Re-run the live B-press with `GRASPNET_TRANSPORT=ros SPOT_BRAIN_TRANSPORT=ros
  SPOT_DEMO_WATCHDOG_S=25 ./scripts/start_isaac_sim_with_mcp.sh` and capture, in
  one session: the desktop `[CGN] REACH ← candidate ...` line, a fresh NX
  `cloud #N → 5 candidates (NNN ms)`, and a live brain mass-estimate line. (Blocked
  this session by gentle mode / no-Isaac rule.)
- Fix `docs/kpi_math_summary.md:218` ("In flight" → live) and the journal's
  container-size figures (MB → GB).
- Pin down the 476 ms vs 563–629 ms discrepancy (was 476 ms FP16 or a single
  best sample?).
