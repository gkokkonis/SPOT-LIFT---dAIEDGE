# SPOT-LIFT — Deployment & Evaluation Guide (Milestone 2.1)

This is the operator-facing entry point for the dAIEDGE Milestone 2.1 deliverable:
how to deploy the Bayesian grasping pipeline on the edge device, how to reproduce
the KPI measurements, and where the evidence lives.

The authoritative, reviewer-facing results are in
[`KPI_VALIDATION_REPORT.md`](KPI_VALIDATION_REPORT.md) (and its generated
`KPI_REPORT.docx`). This guide is the *how to run it yourself* companion.

---

## 1. What ships in this release

| Component | What it is | Where |
|---|---|---|
| `spot_brain` container | EKF mass/stability decision block (numpy port) over ROS 2 | `docker/Dockerfile.nx_brain` |
| `spot_graspnet` container | Contact-GraspNet 6-DoF perception (TF 2.12) over ROS 2 | `docker/Dockerfile.nx_graspnet` |
| Desktop / Isaac side | Isaac Sim 5.1 scene + state machine + ROS bridge | `applications/`, `run_simulation.py` |
| Cross-machine ROS config | CycloneDDS unicast peers (domain 42) | `config/cyclonedds.xml` |
| Reproducible benchmark | one command reruns the KPI measurements | `scripts/run_kpi_benchmark.sh` |
| On-device probes | FP16 latency+memory, TF-TRT feasibility, downsample | `finaldocs/tools/nx_*.py` |
| KPI report (source + docx) | scorecard, A/B tables, honest conclusion | `finaldocs/KPI_VALIDATION_REPORT.md` |

Architecture: the desktop runs Isaac Sim (pure physics simulator + scene); the
Jetson Xavier NX is the edge compute box running **both** the perception and the
decision containers. They communicate over ROS 2 (CycloneDDS unicast, domain 42).
Full Jetson operational detail (specs, networking, bootstrap-from-flash, daily
commands, troubleshooting) is in [`jetson_setup.md`](jetson_setup.md).

---

## 2. Reproduce the KPI benchmark (one command)

```bash
bash scripts/run_kpi_benchmark.sh
```

Each stage skips gracefully if its prerequisite is absent, so the script is safe
to run on the desktop alone, or with the NX reachable for the on-device stages:

| Stage | KPI | Needs | Output |
|---|---|---|---|
| `cgn_desktop` | 2.1 / 2.4 | desktop `.cgn_venv` | `finaldocs/metrics/cgn_bench_<ts>.csv` (FP32 vs FP16, N=20) |
| `ekf` | 2.2 | `python3 -m pytest` | `finaldocs/metrics/pytest_<ts>.txt` |
| `ablation` | 2.5 | committed ablation CSVs | EKF-vs-naive energy A/B (stdout) |
| `nx_fp16` | 2.4 | SSH to NX, `spot_graspnet` up | on-device FP16 latency+memory A/B (stdout) |

Run a subset with `STAGES="ekf ablation" bash scripts/run_kpi_benchmark.sh`.
Point at a different edge host with `NX_HOST=user@ip`.

### On-device probes (run individually)

```bash
# Inside the running spot_graspnet container (repo bind-mounted at /workspace):
GRASPNET_FP16=0 python3 finaldocs/tools/nx_fp16_probe.py 25   # FP32 latency+RSS
GRASPNET_FP16=1 python3 finaldocs/tools/nx_fp16_probe.py 25   # FP16 latency+RSS
python3 finaldocs/tools/nx_tftrt_probe.py                     # TF-TRT feasibility/census
```

---

## 3. Regenerate the formal report (docx / pdf)

The `.docx` is a *generated export* of the Markdown — never hand-edit it; edit
`KPI_VALIDATION_REPORT.md` and re-run:

```bash
pandoc finaldocs/KPI_VALIDATION_REPORT.md -o finaldocs/KPI_REPORT.docx
# optional PDF (via LibreOffice headless):
libreoffice --headless --convert-to pdf --outdir finaldocs finaldocs/KPI_REPORT.docx
```

---

## 4. Bring up the edge pipeline (summary)

Full detail in [`jetson_setup.md`](jetson_setup.md); the short version:

```bash
# On the Jetson NX — start the two containers (idempotent):
ssh jetson@192.168.2.140 'bash ~/SPOT-ARM-REPOSITORY/scripts/nx_run_brain.sh'
ssh jetson@192.168.2.140 'bash ~/SPOT-ARM-REPOSITORY/scripts/nx_run_graspnet.sh'

# On the desktop — launch Isaac with the ROS bridge + perception over ROS:
GRASPNET_TRANSPORT=ros SPOT_BRAIN_TRANSPORT=ros SPOT_DEMO_WATCHDOG_S=25 \
  ./scripts/start_isaac_sim_with_mcp.sh
# then press B in the viewport to run the grasp demo.
```

Liveness of the NX is judged by **SSH**, not ping (the WiFi link drops ~87 % of
ICMP); retry SSH 2–3× on a cold link.

---

## 5. Honest status (see the report for the full scorecard)

| KPI | Status | One line |
|---|---|---|
| 2.1 Perception | ✅ | ranked 6-DoF candidates logged, local + NX-over-ROS |
| 2.2 Bayesian block | ✅ | 2-D EKF + 3-way gate, 26/27 tests, 2 % mass error |
| 2.3 Edge deploy | ✅ | both containers live on NX, cross-machine ROS |
| 2.4 HW optimisation | 🟢 | on-device FP16: −16 % latency, −32 % memory, 0 % accuracy loss |
| 2.5 Challenge KPIs | 🟡 | 2 of 3 met (accuracy ✅; energy ✅ −33.4 % task-energy/lift, parity-verified on NX; 2× latency ❌ structurally hard) |
| 2.6 Release | 🟢 | containerised + reproducible benchmark + this guide + tagged |
