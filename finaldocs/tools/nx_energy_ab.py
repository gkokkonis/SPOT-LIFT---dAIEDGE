#!/usr/bin/env python3
"""KPI 2.5 compute-energy A/B on the Jetson NX HOST: TF FP32 baseline vs the
TRT FP16 engine, using the SAME methodology as the 2026-06-02 measurement
(energy = board-power plateau × median inference latency, jtop `tot` rail).

Run on the NX host (needs jtop + docker + trtexec):
    python3 nx_energy_ab.py

Phases: (1) idle window, (2) TF FP32 probe inside spot_graspnet
(nx_fp16_probe.py 40 — emits INFER_WINDOW_START/END epochs + RESULT median),
(3) TRT FP16 engine via trtexec --loadEngine (150 real-input iterations).

Emits parseable lines:
    P_IDLE w=..
    TF   p_w=.. median_ms=.. e_board_j=.. e_marginal_j=..
    TRT  p_w=.. median_ms=.. e_board_j=.. e_marginal_j=..
    ENERGY_AB board_delta_pct=.. marginal_delta_pct=..
"""
import re
import statistics as st
import subprocess
import threading
import time

TRT_DIR = "/home/jetson/SPOT-ARM-REPOSITORY/applications/perception/trt_plugins"
FEED = "/home/jetson/SPOT-ARM-REPOSITORY/logs/trt_spike/points_fed_2048.bin"

samples = []  # (epoch, total board mW)
stop = False


def sampler():
    from jtop import jtop
    with jtop() as j:
        while not stop and j.ok():
            try:
                p = j.power
                mw = p["tot"]["power"] if isinstance(p, dict) and "tot" in p else None
                if mw is None and hasattr(j, "stats"):
                    mw = j.stats.get("Power TOT")
                if mw is not None:
                    samples.append((time.time(), float(mw)))
            except Exception:
                pass


def window_watts(t0, t1):
    w = [mw / 1000.0 for (t, mw) in samples if t0 <= t <= t1]
    return (st.mean(w), len(w)) if w else (float("nan"), 0)


th = threading.Thread(target=sampler, daemon=True)
th.start()
time.sleep(3)  # sampler warmup

# --- phase 1: idle -----------------------------------------------------------
i0 = time.time()
time.sleep(15)
i1 = time.time()
p_idle, n_idle = window_watts(i0 + 2, i1)
print(f"P_IDLE w={p_idle:.2f} n={n_idle}", flush=True)

# --- phase 2: TF FP32 baseline (inside container) ----------------------------
tf = subprocess.run(
    ["docker", "exec", "-w", "/workspace", "-e", "PYTHONPATH=/workspace",
     "-e", "GRASPNET_FP16=0", "spot_graspnet",
     "python3", "/tmp/nx_fp16_probe.py", "40"],
    capture_output=True, text=True, timeout=600)
out = tf.stdout
ws = re.search(r"INFER_WINDOW_START ([0-9.]+)", out)
we = re.search(r"INFER_WINDOW_END ([0-9.]+)", out)
md = re.search(r"median_ms=([0-9.]+)", out)
if not (ws and we and md):
    print("TF_PROBE_FAILED", out[-500:], tf.stderr[-500:], flush=True)
    raise SystemExit(2)
t_tf = float(md.group(1)) / 1000.0
p_tf, n_tf = window_watts(float(ws.group(1)), float(we.group(1)))
e_tf = p_tf * t_tf
e_tf_m = (p_tf - p_idle) * t_tf
print(f"TF p_w={p_tf:.2f} n={n_tf} median_ms={t_tf*1000:.1f} "
      f"e_board_j={e_tf:.3f} e_marginal_j={e_tf_m:.3f}", flush=True)

# --- phase 3: TRT FP16 engine (host trtexec) ---------------------------------
t0 = time.time()
tr = subprocess.run(
    ["/usr/src/tensorrt/bin/trtexec",
     f"--loadEngine={TRT_DIR}/cgn_2048_fp16.engine",
     f"--plugins={TRT_DIR}/spot_pn2_plugins.so",
     f"--loadInputs=points:{FEED}",
     "--iterations=150", "--warmUp=2000"],
    capture_output=True, text=True, timeout=600)
t1 = time.time()
md2 = re.search(r"GPU Compute Time:.*median = ([0-9.]+) ms", tr.stdout)
if not md2:
    print("TRT_RUN_FAILED", tr.stdout[-500:], flush=True)
    raise SystemExit(2)
t_trt = float(md2.group(1)) / 1000.0
# plateau = samples clearly above idle within the trtexec bracket (skips the
# engine-deserialize lead-in automatically)
plate = [mw / 1000.0 for (t, mw) in samples
         if t0 <= t <= t1 and mw / 1000.0 > p_idle + 1.5]
p_trt = st.mean(plate) if plate else float("nan")
e_trt = p_trt * t_trt
e_trt_m = (p_trt - p_idle) * t_trt
print(f"TRT p_w={p_trt:.2f} n={len(plate)} median_ms={t_trt*1000:.1f} "
      f"e_board_j={e_trt:.3f} e_marginal_j={e_trt_m:.3f}", flush=True)

stop = True
print(f"ENERGY_AB board_delta_pct={100.0*(e_trt-e_tf)/e_tf:+.1f} "
      f"marginal_delta_pct={100.0*(e_trt_m-e_tf_m)/e_tf_m:+.1f}", flush=True)
