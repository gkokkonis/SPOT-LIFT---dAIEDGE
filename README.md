# SPOT-LIFT — Bayesian Grasping on the Edge

**dAIEDGE Open Call · Milestone 2.1**

An end-to-end perception → reasoning → control pipeline for a Boston Dynamics Spot
arm, deployed on an NVIDIA Jetson Orin NX. Contact-GraspNet proposes 6-DoF grasps,
a 2-D Extended Kalman Filter estimates payload mass and grasp stability and gates the
action (PROCEED / WAIT / ABORT), and a scripted state machine executes the grasp in
NVIDIA Isaac Sim. The contribution is the **software architecture** that integrates
pre-trained models into a reliable, observable, edge-deployable system.

---

## Architecture at a glance

```
   Workstation (x86, RTX 5080)                 Jetson Orin NX (aarch64, edge)
   ┌─────────────────────────────┐             ┌──────────────────────────────┐
   │  Isaac Sim 5.1 / PhysX       │   ROS 2     │  spot_graspnet (container)   │
   │  scene · contact · truth     │  Cyclone-   │   Contact-GraspNet inference │
   │  depth → 2048-pt cloud  ─────┼──  DDS   ───┼─► top-k 6-DoF candidates     │
   │  viewport · dashboard        │  domain 42  │  spot_brain (container)      │
   │                         ◄────┼─────────────┼─  EKF reasoning + gate       │
   └─────────────────────────────┘             └──────────────────────────────┘
```

The workstation simulates; the Jetson reasons. They are linked by ROS 2 (CycloneDDS,
domain 42). The whole pipeline also runs locally on the workstation for development.

---

## The three environments (different machines, different dependencies)

This project spans **three** runtime environments. Each has its own dependency set;
do not mix them.

| # | Environment | Machine | Python | Dependencies pinned in |
|---|-------------|---------|--------|------------------------|
| 1 | Host tooling + analysis | desktop (x86) | 3.10 | `requirements.txt` |
| 2 | Simulation runtime | desktop (x86) | Isaac Sim bundled | NVIDIA Isaac Sim 5.1 (external) |
| 3 | On-device nodes | Jetson Orin NX (aarch64) | 3.8 | `docker/Dockerfile.nx_graspnet`, `docker/Dockerfile.nx_brain` |

### 1 · Host tooling + analysis (desktop)
The pip-reproducible part: the KPI analysis (energy A/B, statistics) and the figure /
deck / report builders.
```bash
python3.10 -m venv venv
./venv/bin/pip install -r requirements.txt
```

### 2 · Simulation runtime (desktop)
The demo runs inside **NVIDIA Isaac Sim 5.1** (its own bundled Python, CUDA, PhysX),
which is installed separately from NVIDIA — it is not a pip package. The launcher
resolves the Isaac install and runs `applications/spot_setup.py`:
```bash
./scripts/start_isaac_sim_with_mcp.sh        # kills any running sim, launches fresh
# wait for: "Isaac Sim MCP server started on localhost:8766"
# then press B in the viewport to run the grasp demo
```
Contact-GraspNet's desktop dependencies (TensorFlow, the PointNet++ tf_ops, trimesh,
h5py …) live inside the Isaac Sim Python environment; see the NX Dockerfiles for the
exact, pinned versions of the same stack on the device.

### 3 · On-device nodes (Jetson Orin NX, aarch64)
Two containers, each layered on the dustynv ROS Humble (L4T r35) base. All deps are
pinned in the Dockerfiles (TF 2.12 + nv23.06 wheel, ROS Humble, numpy ≥1.24, etc.).
```bash
# on the Jetson:
bash scripts/nx_build_graspnet.sh            # build perception container
bash scripts/nx_compile_pointnet2_ops.sh     # compile the custom tf_ops (one-off)
bash scripts/nx_run_graspnet.sh              # run perception node
bash scripts/nx_run_brain.sh                 # run the EKF brain node
```

---

## Reproduce the KPI benchmarks

| KPI | What it measures | Command |
|-----|------------------|---------|
| 2.5 energy A/B | energy per successful lift, naive vs EKF | `./venv/bin/python tools/energy_ab_report.py` |
| 2.5 on-device parity | the same A/B recomputed on the Jetson | `python3 tools/nx_energy_check.py` (on the NX) |
| 2.4 FP16 A/B | FP16 vs FP32 latency + memory | `python3 finaldocs/tools/nx_fp16_probe.py` (in the container) |
| 2.4 TensorRT probe | custom-op convertibility | `python3 finaldocs/tools/nx_tftrt_probe.py` (in the container) |
| 2.1 perception latency | Contact-GraspNet inference bench | `./scripts/bench_cgn_optim.sh` |
| end-to-end | full grasp-cycle KPI logger | `./scripts/run_kpi_benchmark.sh` |

Energy runs use pinned seeds (0–19) and numpy's seeded RNG, so they are deterministic
and reproduce the reported **−33.4%** exactly. Raw data and the master measurement
map live in `finaldocs/metrics/METRICS.md`.

---

## Repository layout

```
applications/      runtime: spot_setup.py (demo + state machine), estimation/ (EKF, energy_ab),
                   ros2/ (graspnet_node, brain_node), policies
docker/            Jetson NX container definitions (perception + brain)
scripts/           launch, build, run and benchmark scripts (desktop + NX)
config/            cyclonedds.xml and run configuration
tools/             figure/deck/report builders, on-device probes, sim_exec helper
finaldocs/         single source of truth: KPI status, metrics, evidence, deliverables/
tests/             offline test suite (EKF, energy parity)
assets/            robot + environment USD files
```

`finaldocs/` is the only docs source to trust (`old_docs/` is historical and may hold
stale numbers).

---

## KPI status (Milestone 2.1)

| KPI | Wt | What is delivered and measured |
|-----|----|--------------------------------|
| 2.1 Perception | 15% | logged top-5 6-DoF candidates, desktop and NX |
| 2.2 Bayesian EKF | 15% | 2-D EKF · mass 2% error · 0/12 false alarms |
| 2.3 Edge deployment | 20% | full pipeline live on the NX over ROS 2 |
| 2.4 HW optimisation | 15% | FP16 −16% latency / −32% memory / 0% accuracy |
| 2.5 Challenge A/B | 25% | accuracy 0% · energy −33.4% per lift · latency ~1.4× (open) |
| 2.6 Software release | 10% | containers + reproducible benchmark + README/deps/licence + tag; clean-build verified (both containers rebuilt `--no-cache`), final version tag pending |

The committee deck and per-slide analysis (EN + EL) are in
`finaldocs/deliverables/v6/`.

---

## Third-party components

This repository integrates pre-trained / third-party software that retains **its own
licence**, separate from this project's licence:

- **Contact-GraspNet** (perception model + PointNet++ tf_ops, `pointnet_util`,
  `tf_util`, `provider`, …) — NVIDIA, under its own (non-commercial) licence.
- **NVIDIA Isaac Sim 5.1** — NVIDIA, used under its own EULA (installed separately).
- **Boston Dynamics Spot description / USD assets** — under their respective licences.
- ROS 2 (Humble), TensorFlow, JAX/Dynamax, numpy — under their respective open licences.

Verify the upstream licence terms before any redistribution or commercial use.

---

## Licence

The original code in this repository (the integration architecture, the EKF port, the
state machine, the tooling) is released under the MIT Licence — see [`LICENSE`](LICENSE).
Third-party components listed above are **not** covered by it and keep their own terms.

## Version

Tagged release: `v0.2.1-m2.1`. See `finaldocs/journal.md` for the development log.
