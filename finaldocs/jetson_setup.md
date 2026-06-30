# Jetson NX deployment — single source of truth

Everything about the Jetson side: specs, deps, Docker setup, networking,
daily commands, troubleshooting. **This file is the one place to look
before SSHing into the NX.** Update it as we change things.

> **Architecture in one paragraph.** The desktop runs the dev tools
> (VSCode, Isaac Sim, git). The Jetson is a *dumb compute box* whose
> only job is to run `applications/ros2/brain_node.py` inside a Docker
> container. Code is edited on the desktop and synced to the Jetson
> over WiFi in ~200 ms via `scripts/dev_sync.sh`. The brain talks to
> Isaac Sim across ROS 2 topics (DDS over LAN). You never edit code on
> the Jetson; you never `pip install` on it; you only SSH in once a
> day to start/restart the brain container.

---

## 0. Bootstrap from a fresh flash

If you ever wipe the Jetson and reflash JetPack 5.1.5 (or get a new
NX), copy-paste this top-to-bottom. Each step is independent and
idempotent — re-running a step is safe.

### 0.1 First SSH into the freshly-flashed Jetson

```bash
# From your desktop:
ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519 -N ""  # if you don't have a key yet
ssh-copy-id -i ~/.ssh/id_ed25519.pub jetson@192.168.2.140
# (type the Jetson's `jetson` user password once — set in the OEM first-boot wizard)
ssh jetson@192.168.2.140 hostname   # verify passwordless
```

### 0.2 Bootstrap the Jetson host (sudo password = `jetson`)

```bash
ssh jetson@192.168.2.140 'bash -s' <<'EOF'
set -e
echo "jetson" | sudo -S apt-get update
echo "jetson" | sudo -S DEBIAN_FRONTEND=noninteractive apt-get install -y \
    python3-pip docker.io
echo "jetson" | sudo -S python3 -m pip install -U jetson-stats
echo "jetson" | sudo -S usermod -aG docker $USER
echo "jetson" | sudo -S systemctl enable --now docker
echo "DONE — log out + back in for docker group, then verify:"
echo "  ssh jetson@192.168.2.140 'docker ps'"
EOF

# After it finishes, prove docker is passwordless:
ssh jetson@192.168.2.140 'docker ps'   # should print empty container list, no permission error
```

### 0.3 Pull the base ROS image (~5.2 GB, ~10 min on 74 Mbps WiFi)

```bash
ssh jetson@192.168.2.140 'docker pull dustynv/ros:humble-ros-base-l4t-r35.3.1'
```

### 0.4 Sync the repo to the Jetson

```bash
# From the desktop, inside the repo root:
sudo apt install -y inotify-tools rsync
./scripts/dev_sync.sh
# First sync is full (~10 MB); subsequent syncs are deltas only.
# Leave this running in a terminal — every save pushes in ~200 ms.
```

### 0.5 Build the brain image on the Jetson

```bash
ssh jetson@192.168.2.140 'cd ~/SPOT-ARM-REPOSITORY && bash scripts/nx_build_brain.sh'
# Adds JAX[cpu] + dynamax + numpy on top of dustynv/ros base.
# ~3 min if base image is already pulled.
```

### 0.6 Verify ROS networking end-to-end

```bash
# On both machines, source the cyclonedds env:
source <(cat <<'EOF'
export RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
export ROS_DOMAIN_ID=42
export CYCLONEDDS_URI=file:///path/to/repo/config/cyclonedds.xml
EOF
)

# On Jetson, start the brain container:
ssh jetson@192.168.2.140 'bash ~/SPOT-ARM-REPOSITORY/scripts/nx_run_brain.sh'

# On desktop:
SPOT_BRAIN_TRANSPORT=ros ./scripts/start_isaac_sim_with_mcp.sh
# Press B in the Isaac viewport. Watch the brain log on the Jetson — you
# should see [BRAIN] tick messages during LIFT/MOVE_OVER_BUCKET.
```

If step 0.6 works end-to-end, the whole stack is operational. If it
fails, jump to §9 Troubleshooting.

### 0.7 Recovery — "I broke the brain container"

```bash
ssh jetson@192.168.2.140 'docker rm -f spot_brain; bash ~/SPOT-ARM-REPOSITORY/scripts/nx_run_brain.sh'
# Container is throwaway — rebuild from the image, mount the synced repo.
```

### 0.8 Nuclear recovery — "I broke the whole Jetson"

```bash
# 1. Re-flash JetPack 5.1.5 from SDK Manager on the desktop.
# 2. OEM first-boot wizard: pick username `jetson`, password `jetson`.
# 3. Run §0.1 through §0.5 above.
# Total time from scratch: ~45 min, mostly waiting on the BSP flash
# and the docker pull.
```

---

## 1. Hardware + OS (Jetson side)

Captured live 2026-05-19 via `ssh jetson@192.168.2.140 'jetson_release'`.

| | |
|---|---|
| **Model** | NVIDIA Jetson Xavier NX Developer Kit (p3668-0003, 16 GB module) |
| **SoC** | Tegra T194, 6-core ARM Carmel, sm_72 |
| **RAM** | 15 GB usable + 7 GB swap |
| **Storage** | 117 GB NVMe (`/dev/nvme0n1p1`), 95 GB free |
| **OS** | Ubuntu 20.04.6 LTS (focal) |
| **Kernel** | 5.10.216-tegra (Jan 2026 build) |
| **JetPack** | **5.1.5** (L4T R35.6.4) — **note: docs/jetson_port_plan.md said 5.1.6, that was wrong** |
| **Host Python** | 3.8.10 (system) — **JAX needs ≥3.10, so JAX runs INSIDE the Docker container, never on host** |
| **CUDA** | 11.4 (runtime present at `/usr/local/cuda`, `nvcc` not on PATH) |
| **Power mode** | Currently **MODE_20W_6CORE (mode 8)** — for the edge-energy KPI we'll switch to 15W later (`sudo nvpmodel -m 2` = 15W_6CORE) |

## 2. Network — both machines

| | Desktop | Jetson |
|---|---|---|
| IP | `192.168.11.31` | **`192.168.1.5`** (wired `eth0`, **primary** for ROS) · `192.168.2.140` (WiFi `wlan0`, fallback + mgmt) |
| Interface | wired (`enp129s0`) | wired (`eth0`) primary · WiFi (`wlan0`) fallback |
| Subnet | `192.168.11.0/24` | `192.168.1.0/24` (eth0) · `192.168.2.0/24` (wlan0) |
| Reachability | desktop↔Jetson routed via the gateways (`192.168.11.1` ↔ `192.168.1.1`); both Jetson IPs reachable from the desktop. **ICMP is heavily dropped on this LAN — judge liveness by SSH/TCP, not ping.** |
| Latency (desktop→Jetson) | **wired `192.168.1.5` ≈ 1.2 ms, 0.2 ms jitter** · WiFi `192.168.2.140` 35 ms avg, **219 ms spikes** (measured 2026-06-03) |
| Download | ~74 Mbps measured at the Jetson (WiFi) |

> **2026-06-03 — ROS data path on wired Ethernet.** `config/cyclonedds.xml` peer,
> `dev_sync.sh`, and `run_kpi_benchmark.sh` default to the Jetson's wired `eth0`
> (`192.168.1.5`) — ~1.2 ms vs WiFi's 35 ms / 219 ms spikes, which kills brain-tick
> jitter. **WiFi `wlan0` (`192.168.2.140`) stays up** as fallback + management; the SSH
> command examples elsewhere in this doc use it and still work. Revert those three
> defaults to `192.168.2.140` to put ROS back on WiFi. ⚠️ `192.168.1.5` is a DHCP lease —
> if it changes, update the three defaults or pin it (static `eth0` / router reservation).

**Implication for ROS 2:** multicast won't traverse the router → we use
**CycloneDDS with explicit unicast peers** ([config/cyclonedds.xml](../config/cyclonedds.xml)).

## 3. Host-level dependencies installed on the Jetson

What's already on the bare NX (do not reinstall):

```
docker                26.1.3 (system apt)
nvidia-container      5.1.6-b5 (ships with JetPack)
python3-pip           20.0.2 (system apt — installed 2026-05-19)
jetson-stats          4.3.2 (pip, system Python — installed 2026-05-19)
```

`jetson` user is in groups: `adm cdrom sudo audio dip video plugdev render i2c lpadmin sambashare gdm docker weston-launch gpio` — including `docker` (added 2026-05-19, requires fresh SSH session to take effect).

Sudo password (for the rare manual command): `jetson` (same as username).

**Re-install commands (in case we ever need to rebuild the host):**

```bash
sudo apt install -y python3-pip docker.io
sudo python3 -m pip install -U jetson-stats
sudo usermod -aG docker $USER
# log out + back in
```

## 4. Docker image — what we pull from Docker Hub

| | |
|---|---|
| **Base image** | `dustynv/ros:humble-ros-base-l4t-r35.3.1` |
| **Size** | ~5.2 GB |
| **Source** | https://hub.docker.com/r/dustynv/ros (community Jetson ROS images by dusty-nv) |
| **Compatibility** | L4T R35.x containers run on any R35.x JetPack per dustynv's matrix; works on our JP 5.1.5 (R35.6.4) |
| **Why this one** | "ros-base" = no desktop tools (rviz etc); smallest variant that still includes rclpy + std_msgs |
| **Container Python** | TBD — verified by `docker run --rm $IMG python3 --version` after pull completes |

**Pull command** (already running in background as of 2026-05-19):

```bash
docker pull dustynv/ros:humble-ros-base-l4t-r35.3.1
```

Status check from desktop:

```bash
ssh jetson@192.168.2.140 'tail -3 /tmp/docker_pull.log'
```

## 5. Brain container — what we build on top

A small Dockerfile layers `jax[cpu]` + `dynamax` + our repo on top of
the base ROS image. **This Dockerfile and its build/run scripts will
live at:**

- `docker/Dockerfile.nx_brain` — the recipe
- `scripts/nx_build_brain.sh` — build it on the Jetson
- `scripts/nx_run_brain.sh` — `docker run` wrapper with bind mount + ROS env

(These will be added once the base-image pull finishes and we've
confirmed its Python version. **Current status: pending base pull.**)

The container mounts the repo at `/workspace`:

```bash
docker run --rm -it \
  --network host \
  -v /home/jetson/SPOT-ARM-REPOSITORY:/workspace:ro \
  -e RMW_IMPLEMENTATION=rmw_cyclonedds_cpp \
  -e ROS_DOMAIN_ID=42 \
  -e CYCLONEDDS_URI=file:///workspace/config/cyclonedds.xml \
  spot_brain:latest \
  python3 /workspace/applications/ros2/brain_node.py
```

`--network host` is important — gives the container direct access to the
WiFi interface so DDS discovery sees the desktop directly (no Docker NAT
in the way).

## 6. ROS 2 networking — CycloneDDS unicast

Same config file ([config/cyclonedds.xml](../config/cyclonedds.xml))
lives on both machines. Edit it whenever the desktop or Jetson IP
changes (DHCP renewal, router swap, etc).

**Activate on either machine before launching anything ROS:**

```bash
export RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
export ROS_DOMAIN_ID=42
export CYCLONEDDS_URI=file://$(pwd)/config/cyclonedds.xml
```

On the desktop, the Isaac launch script doesn't set these yet — TBD,
add a flag like `--ros-cross` that exports them before launching Isaac
in `SPOT_BRAIN_TRANSPORT=ros` mode.

## 7. dev_sync — push code edits in ~200 ms

[scripts/dev_sync.sh](../scripts/dev_sync.sh) uses `inotifywait` +
`rsync` to push every file save from the desktop to the Jetson.

```bash
# One-time setup (on desktop):
sudo apt install inotify-tools
ssh-copy-id jetson@192.168.2.140      # already done

# Day-to-day:
./scripts/dev_sync.sh                  # watches forever, Ctrl-C to stop
```

Excludes: `venv/`, `.cgn_venv/`, `logs/`, `assets/*.mov`, `*.mp4`,
`docs/*.pdf`, `__pycache__/`, `.git/`. Container only needs `applications/`
+ `config/` + `tools/` realistically; the excludes keep the sync small.

Remote path: `/home/jetson/SPOT-ARM-REPOSITORY/`.

## 8. Daily commands

```bash
# --- DESKTOP --------------------------------------------------------------
# Start Isaac with ROS bridge enabled, on the wired LAN:
RMW_IMPLEMENTATION=rmw_cyclonedds_cpp \
ROS_DOMAIN_ID=42 \
CYCLONEDDS_URI=file://$PWD/config/cyclonedds.xml \
SPOT_BRAIN_TRANSPORT=ros \
./scripts/start_isaac_sim_with_mcp.sh

# In another terminal — start the file-sync watcher:
./scripts/dev_sync.sh

# --- JETSON ---------------------------------------------------------------
# Start the brain container (TBD — script to write):
ssh jetson@192.168.2.140 'docker start -ai spot_brain'

# Check status:
ssh jetson@192.168.2.140 'docker ps; tail -20 /tmp/brain.log'

# Restart the brain after a code change:
ssh jetson@192.168.2.140 'docker restart spot_brain'

# SoC power for the energy KPI:
ssh jetson@192.168.2.140 'sudo jtop --json | head -30'
```

## 9. Troubleshooting

**Topics don't appear on the desktop after starting the brain on Jetson.**
- Check `ros2 topic list` on both machines. If the desktop sees only its
  own topics, DDS discovery is failing.
- Verify CycloneDDS env vars are set on BOTH sides: `echo $RMW_IMPLEMENTATION`
  → should be `rmw_cyclonedds_cpp`.
- Verify the peers in `cyclonedds.xml` match the current IPs of both
  machines (`hostname -I`).
- If a peer's IP changed, edit `config/cyclonedds.xml`, dev_sync will
  push it; restart the brain container to re-read.

**`docker: permission denied` on Jetson.**
- The `jetson` user was just added to the `docker` group; SSH out and
  back in to refresh group membership. Or use `sg docker -c "docker ps"`
  as a one-shot.

**`jtop` says "Jetpack missing".**
- jetson-stats 4.3.2 doesn't recognize JP 5.1.5's `nv_tegra_release`
  format. Cosmetic. The Python API still returns correct power readings.

**Container won't start after `docker restart`.**
- `docker logs spot_brain --tail 50` — most failures are CycloneDDS
  env not set or repo not bind-mounted (check the `-v` arg).

**WiFi latency spike kills a brain tick.**
- Brain is throttled to 6 Hz (~167 ms per tick). One dropped obs =
  brain skips one decision, next tick recovers. No cascade. If it
  becomes routinely visible in logs, consider switching the Jetson to
  ethernet.

## 10. File map (anything Jetson-specific)

```
docs/
├── jetson_setup.md            ← YOU ARE HERE (operational doc)
├── jetson_port_plan.md        ← original Jetson port plan (forward-looking design)
└── jetson.html                ← KPI dashboard (rendered later from kpi CSVs)

config/
└── cyclonedds.xml             ← CycloneDDS unicast peers (deployed to both machines)

scripts/
├── dev_sync.sh                ← rsync watcher (run on desktop)
├── nx_build_brain.sh          ← (TBD) build brain Docker image on Jetson
└── nx_run_brain.sh            ← (TBD) docker run wrapper

docker/
└── Dockerfile.nx_brain        ← (TBD) brain image on top of dustynv/ros base

applications/
├── brain/                     ← Brain class + Protocol — runs both local and on NX
│   ├── io.py                  ← BrainObservation/BrainDecision dataclasses
│   ├── brain.py               ← Brain decision logic
│   ├── io_local.py            ← in-process adapter
│   └── io_ros.py              ← ROS adapter (used by brain_node)
└── ros2/
    ├── brain_node.py          ← entry point on the Jetson (`docker run` invokes this)
    ├── isaac_bridge.py        ← desktop-side ROS endpoint (loaded by Isaac process)
    └── _ros_env.py            ← Isaac-vendored rclpy path helper

logs/
└── jetson_baseline_2026-05-19.txt  ← Phase 0 baseline capture (the raw ssh output)
```

## 11. State as of 2026-05-19

| Phase | Status |
|---|---|
| Phase 0 — Jetson reachable + baseline captured | ✅ done |
| Phase 1 — Brain extraction (`applications/brain/`) | ✅ done (commit `ecd9383`) |
| Phase 2 — ROS transport + desktop loopback test | ✅ done (commit `47a80a6`, 22/22 pytest) |
| Phase 3a — Sudo bootstrap (docker group, jetson-stats) | ✅ done |
| Phase 3b — Pull base Docker image | 🔄 in progress (5.2 GB, ~10 min) |
| Phase 3c — Write Dockerfile.nx_brain + scripts | ⏳ next (waiting on 3b) |
| Phase 3d — Cross-machine loopback (Isaac on desktop ↔ brain on Jetson) | ⏳ pending |
| Phase 4 — KPI logger node (per-grasp J/SoC capture) | ⏳ pending |
| Phase 5 — Render `docs/jetson.html` from KPI data | ⏳ pending |
