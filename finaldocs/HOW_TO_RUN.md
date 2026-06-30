# SPOT-LIFT — Quickstart (offline)

> Cheatsheet για να τρέξεις/παρουσιάσεις το demo χωρίς εξωτερική βοήθεια.
> Όλα είναι τοπικά — μηδέν internet απαιτείται.

---

## 1. Run the demo

```bash
cd /home/spot/Desktop/SPOT-ARM-REPOSITORY
./scripts/start_isaac_sim_with_mcp.sh
```

Περίμενε για **δύο** signal lines στο stdout (≈ 30-60 s):

```
[DASHBOARD] live at http://localhost:8801/
Isaac Sim MCP server started on localhost:8766
```

## 2. Trigger — three options

### A. Browser dashboard *(βολικό για παρουσίαση)*

```bash
xdg-open http://localhost:8801/   # ή άνοιξε χειροκίνητα στο browser
```

3 buttons:
- **▶ Launch Demo** — clean grasp cycle
- **⚡ Inject Slip @ LIFT 100** — forced-slip + αυτόματο re-grasp loop
- **⏹ Emergency Abort** — abort current cycle

### B. Pure `curl` *(αν δεν έχεις GUI / via SSH)*

```bash
# Clean grasp
curl -X POST http://localhost:8801/start

# Forced slip @ LIFT step 100, then auto-launch
curl -X POST 'http://localhost:8801/slip?step=100'
curl -X POST http://localhost:8801/start

# Emergency abort
curl -X POST http://localhost:8801/reset

# Live state snapshot
curl -s http://localhost:8801/state | python3 -m json.tool
```

### C. Keyboard στο Isaac viewport

Click στο 3D viewport να πιάσει focus, μετά:

| Key | Action |
|---|---|
| `B` | Spawn cube + run grasp routine |
| `.` | Exit no-physics mode mid-demo |
| `W A S D Q E` | Body locomotion (x, y, z) |
| `R F T G Z X U J I K O L P ;` | Arm joints (sh0, sh1, el0, el1, wr0, wr1, f1x) |

## 3. Verify the math (πριν την παρουσίαση)

```bash
# 13 unit tests, no Isaac Sim required, ~60s on CPU
/home/spot/Desktop/isaac-sim-standalone-5.1.0-linux-x86_64/kit/python/bin/python3 \
    -m pytest tests/ -v
```

Όλα PASSED → KPI 2.2 (Bayesian decision block) μαθηματικά αποδεδειγμένο.

## 4. Read logs live

```bash
# Tail full log
tail -f logs/demo_session.log

# Highlights only (Contact-GraspNet, EKF2D, re-grasp, slip, phase transitions)
tail -f logs/demo_session.log | grep --color=auto -E '\[(CGN|EKF2D|REGRASP|FORCED_SLIP|DEMO)\]'

# Πρόσφατο abort / error
tail -30 logs/python_errors.log
```

## 5. Benchmarks (KPI 2.4 baseline numbers)

```bash
# Contact-GraspNet inference + GPU power
VENV=$PWD/.cgn_venv/lib/python3.10/site-packages/nvidia
LD_LIBRARY_PATH="$VENV/cuda_runtime/lib:$VENV/cudnn/lib:$VENV/cublas/lib:$VENV/cusparse/lib:$VENV/cusolver/lib:$VENV/cufft/lib:$VENV/curand/lib:$VENV/nccl/lib" \
TF_CPP_MIN_LOG_LEVEL=2 PYTHONPATH=. \
.cgn_venv/bin/python benchmarks/graspnet_latency.py --warmup 5 --runs 30 \
    | tee logs/graspnet_bench_fp32.txt

# 2-D EKF latency — GPU
/home/spot/Desktop/isaac-sim-standalone-5.1.0-linux-x86_64/kit/python/bin/python3 \
    benchmarks/ekf_2d_latency.py --warmup 5 --runs 200 \
    | tee logs/ekf2d_bench_gpu.txt

# 2-D EKF latency — CPU (counterintuitively faster)
JAX_PLATFORMS=cpu \
/home/spot/Desktop/isaac-sim-standalone-5.1.0-linux-x86_64/kit/python/bin/python3 \
    benchmarks/ekf_2d_latency.py --warmup 5 --runs 200 \
    | tee logs/ekf2d_bench_cpu.txt
```

Όλα reproducible. Numbers φεύγουν για paper / KPI 2.4.

## 6. Stop everything

```bash
pkill -9 -f spot_setup.py
pkill -9 -f isaac-sim-standalone-5

# Verify
ss -tlnp | grep -E "8766|8801"   # both should be empty
ps aux | grep -iE "spot_setup|isaac-sim-standalone" | grep -v grep
```

## 7. Cold-start checklist (αν τρέχει σε νέο μηχάνημα)

1. Repo cloned σε `/home/spot/Desktop/SPOT-ARM-REPOSITORY` (path hard-coded σε scripts)
2. Isaac Sim 5.1 standalone σε `/home/spot/Desktop/isaac-sim-standalone-5.1.0-linux-x86_64`
3. `.cgn_venv/` υπάρχει (≈ 1 GB) — αν όχι:
   ```bash
   /usr/bin/python3.10 -m venv .cgn_venv
   .cgn_venv/bin/pip install --upgrade pip
   .cgn_venv/bin/pip install 'numpy<2.0' tensorflow==2.12.0 \
       'nvidia-cudnn-cu11==8.6.0.163' nvidia-cublas-cu11 \
       nvidia-cuda-runtime-cu11 nvidia-cuda-nvrtc-cu11 \
       nvidia-cusparse-cu11 nvidia-curand-cu11 nvidia-cusolver-cu11 \
       nvidia-cufft-cu11 nvidia-nccl-cu11 \
       pillow pyyaml opencv-python scipy scikit-learn trimesh pyrender \
       tqdm matplotlib tensorboard
   ```
4. Contact-GraspNet checkpoints σε
   `applications/perception/contact_graspnet/checkpoints/scene_test_2048_bs3_hor_sigma_001/`
   (≈ 109 MB, included στο repo)
5. JAX 0.10 + jaxlib 0.10 + numpy 2.x στο Isaac Sim Python:
   ```bash
   $ISAAC_PY -m pip install jax==0.10.0 jaxlib==0.10.0
   ```

## 8. Troubleshooting

| Symptom | Διαγνωστικό | Fix |
|---|---|---|
| Dashboard δεν φορτώνει | `curl http://localhost:8801/state` | Δεν τρέχει Isaac — βλ. βήμα 1 |
| `Connection refused` σε port 8766 | `ss -tlnp \| grep 8766` | MCP extension δεν φορτώθηκε — restart sim |
| Demo κολλάει στο REACH step 0 | `tail logs/demo_session.log` | Timeline paused — πάτα Play στο Isaac UI ή ξανατριγκάρισε B |
| `[CGN] subprocess ping failed` | Έλεγξε `.cgn_venv/bin/python -c "import tensorflow"` | Reinstall venv (βλ. cold-start §7.3) |
| Sim crashes silently | `tail logs/python_errors.log` | Restart, αν επαναλαμβάνεται → check NVIDIA driver |

## 9. Key docs in this repo

| Doc | Σκοπός |
|---|---|
| `docs/presentation_2026-05-11.md` | Self-contained handout για παρουσίαση |
| `docs/kpi_math_summary.md` | Review-defensible KPI math breakdown |
| `docs/benchmarks_baseline_2026-05-11.md` | KPI 2.4 numbers (latency + energy) |
| `docs/handoffs/2026-05-11_handoff.md` | Technical state snapshot |
| `docs/progress_2026-05-11.html` | Visual progress page (open in browser) |
| `docs/dashboard.html` | Live control UI (served by Isaac process) |
| `SESSION_CONTEXT.md` | Active development log (live state) |
| `ROADMAP.md` | Review-facing scope + remaining work |
| `README.md` (project root) | Original setup notes |

---

**Repo:** `JohnDaPro/SPOT-ARM-REPOSITORY` (`demo` branch)
**Latest commit:** `git log -1 --oneline`
