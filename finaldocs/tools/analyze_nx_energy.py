#!/usr/bin/env python3
"""Analyze NX jtop power timeseries vs GraspNet inference markers.
Inputs: pw2.csv (ts,watts,rail_cpu_gpu_cv_W,rail_soc_W) + load2.log (markers).
Computes P_idle (pre-EXEC window), P_load (INFER_WINDOW_START..END), and
energy per inference = P_load * mean_infer_s ; marginal = (P_load-P_idle)*t.
"""
import sys, csv, re, statistics as st

pw_path = sys.argv[1]
log_path = sys.argv[2]

# parse power csv
ts=[]; w=[]; cg=[]; so=[]
with open(pw_path) as f:
    r=csv.DictReader(f)
    for row in r:
        ts.append(float(row["ts"])); w.append(float(row["watts"]))
        cg.append(float(row.get("rail_cpu_gpu_cv_W",0) or 0))
        so.append(float(row.get("rail_soc_W",0) or 0))

# parse markers from load log
marks={}
infer_ms=[]
for line in open(log_path):
    m=re.match(r"(LOAD_BEGIN|LOAD_READY|INFER_WINDOW_START|INFER_WINDOW_END|LOAD_DONE)\s+([\d.]+)", line)
    if not m:
        m2=re.search(r"(LOAD_READY|INFER_WINDOW_START|INFER_WINDOW_END)\s+([\d.]+)", line)
        m=m2
    if m:
        marks[m.group(1)]=float(m.group(2))
    mi=re.search(r"^INFER\s+\d+\s+[\d.]+\s+ms=([\d.]+)", line)
    if mi: infer_ms.append(float(mi.group(1)))
    ms=re.search(r"INFER_STATS.*mean_ms=([\d.]+).*median_ms=([\d.]+)", line)

def mean_in(a,b,arr):
    sel=[x for t,x in zip(ts,arr) if a<=t<=b]
    return sel

print("== markers ==", {k:f"{v:.3f}" for k,v in marks.items()})
print(f"power samples={len(ts)} span={ts[-1]-ts[0]:.1f}s rate~={len(ts)/(ts[-1]-ts[0]):.2f}/s") if ts else print("NO SAMPLES")

# IDLE window = first sample .. EXEC/LOAD_BEGIN (use LOAD_BEGIN if present, else min marker)
load_begin = marks.get("LOAD_BEGIN")
infer_s = marks.get("INFER_WINDOW_START"); infer_e = marks.get("INFER_WINDOW_END")

if load_begin:
    idle_sel=[x for t,x in zip(ts,w) if t < load_begin]
else:
    idle_sel=[x for t,x in zip(ts,w) if (infer_s and t < marks.get("LOAD_READY", infer_s))]

print("\n-- IDLE (pre-load) total board W --")
if idle_sel:
    print(f"  n={len(idle_sel)} mean={st.mean(idle_sel):.3f} median={st.median(idle_sel):.3f} min={min(idle_sel):.3f} max={max(idle_sel):.3f}")
P_idle = st.mean(idle_sel) if idle_sel else float('nan')

print("\n-- INFER WINDOW total board W --")
if infer_s and infer_e:
    sel=mean_in(infer_s,infer_e,w); selcg=mean_in(infer_s,infer_e,cg); selso=mean_in(infer_s,infer_e,so)
    print(f"  window={infer_e-infer_s:.1f}s n={len(sel)} mean={st.mean(sel):.3f} median={st.median(sel):.3f} min={min(sel):.3f} max={max(sel):.3f}")
    if selcg: print(f"  rail VDD_CPU_GPU_CV mean={st.mean(selcg):.3f} W ; VDD_SOC mean={st.mean(selso):.3f} W ; rails sum={st.mean(selcg)+st.mean(selso):.3f} W")
    P_load=st.mean(sel)
    if infer_ms:
        mean_inf_s=st.mean(infer_ms)/1000.0
        med_inf_s=st.median(infer_ms)/1000.0
        print(f"\n-- inference latency (in-container, warm) --")
        print(f"  n={len(infer_ms)} mean_ms={st.mean(infer_ms):.1f} median_ms={st.median(infer_ms):.1f} min={min(infer_ms):.1f} max={max(infer_ms):.1f}")
        print(f"\n-- ENERGY per inference --")
        print(f"  using journal 476ms : E_total = P_load*0.476 = {P_load*0.476:.3f} J ; marginal=(P_load-P_idle)*0.476 = {(P_load-P_idle)*0.476:.3f} J")
        print(f"  using measured mean {st.mean(infer_ms):.0f}ms : E_total = {P_load*mean_inf_s:.3f} J ; marginal = {(P_load-P_idle)*mean_inf_s:.3f} J")
        print(f"  using measured median {st.median(infer_ms):.0f}ms: E_total = {P_load*med_inf_s:.3f} J ; marginal = {(P_load-P_idle)*med_inf_s:.3f} J")
else:
    print("  NO infer window markers found")

# Also full-load span (LOAD_BEGIN..LOAD_DONE) incl 32s graph build, for context
lb=marks.get("LOAD_BEGIN"); ld=marks.get("LOAD_DONE")
if lb and ld:
    sel2=mean_in(lb,ld,w)
    if sel2:
        print(f"\n-- full process span (incl ~32s TF graph build), context only --")
        print(f"  span={ld-lb:.1f}s n={len(sel2)} mean={st.mean(sel2):.3f} W peak={max(sel2):.3f} W energy~={st.mean(sel2)*(ld-lb):.1f} J")
