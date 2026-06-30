# KPI 2.6 — Software release (containerised codebase + reproducible benchmark)

**Deliverable: versioned SDK package** — LTS-ready release including a containerised
codebase, a reproducible benchmark, configuration files, and documentation supporting
deployment and evaluation.

## What this milestone packaged

| Item | Artifact | Status |
|---|---|---|
| Containerised codebase | `docker/Dockerfile.nx_brain`, `docker/Dockerfile.nx_graspnet` (both **live on the NX**) | ✅ pre-existing, verified live |
| Reproducible benchmark (one command) | `scripts/run_kpi_benchmark.sh` — reruns 2.1/2.2/2.4/2.5 measurements, each stage skip-safe | ✅ added 2026-06-03 |
| On-device benchmark probes | `finaldocs/tools/nx_fp16_probe.py` (FP16 latency+memory), `nx_tftrt_probe.py` (TF-TRT census), `nx_downsample_probe.py` | ✅ added / present |
| Configuration files | `config/cyclonedds.xml` (cross-machine ROS unicast), checkpoint configs | ✅ |
| Deployment + evaluation README | `finaldocs/DEPLOYMENT_AND_EVAL.md` (+ `jetson_setup.md` operational doc) | ✅ added 2026-06-03 |
| Formal KPI report (generated) | `finaldocs/KPI_VALIDATION_REPORT.md` → `KPI_REPORT.docx` via pandoc | ✅ |
| Versioned release tag | `v0.2.1-m2.1` | ✅ tagged |

## Reproduce in one command

```bash
bash scripts/run_kpi_benchmark.sh        # desktop + (if NX reachable) on-device stages
```

## Honest status

**Substantially complete (≈70 %).** The pipeline is containerised and deployed, the
measurements are reproducible from a single script, the configuration and deployment
docs are in place, and a versioned tag is cut. What it is **not** yet: a polished LTS
SDK with a packaged installable (wheel / apt) and a CI release pipeline — those would
take it to 100 %. The container images are the distribution unit today.
