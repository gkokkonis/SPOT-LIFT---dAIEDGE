"""Contact-GraspNet inference server (subprocess entry point).

Lives in `.cgn_venv` (Python 3.10 + TF 2.12 + numpy 1.x) — the stack that
the pre-built PointNet2 `.so` files were compiled against, and that is
incompatible with Isaac Sim's bundled Python (numpy 2.x for the depth
annotator).  Communicates with the sim process via line-delimited JSON
on stdin/stdout.

Protocol
--------
Request (one JSON object per line on stdin):
    {"cmd": "init"}                        — pre-warm model
    {"cmd": "ping"}                        — health check
    {"cmd": "infer_topk", "cloud": [[x,y,z],...],
     "k": 5, "min_score": 0.1, "nms_radius": 0.02}

Response (one JSON object per line on stdout):
    {"ok": true, "msg": "loaded"}
    {"ok": true, "pong": true}
    {"ok": true, "candidates": [{"pose": [x,y,z,r,p,y], "score": 0.5}, ...]}
    {"ok": false, "error": "<message>"}

Log lines (anything non-JSON) go to stderr so they don't corrupt the
response channel.
"""

import json
import sys
import traceback

# Save the REAL stdout BEFORE anyone (including TF or Contact-GraspNet
# internals) gets a chance to print to it. Then redirect sys.stdout to
# stderr so all incidental prints (TF banner, GraspInfer log lines, etc.)
# leave the response channel clean for our JSON. `_send` writes to the
# saved real-stdout, not the redirected one.
_REAL_STDOUT = sys.stdout
sys.stdout = sys.stderr

# Defer heavy imports until first use so {"cmd":"ping"} responds fast.
_INFER = None


def _log(msg: str) -> None:
    sys.stderr.write(f"[cgn_server] {msg}\n")
    sys.stderr.flush()


def _send(obj) -> None:
    _REAL_STDOUT.write(json.dumps(obj) + "\n")
    _REAL_STDOUT.flush()


def _get_infer():
    global _INFER
    if _INFER is None:
        _log("loading GraspInfer (first inference) ...")
        from applications.perception.grasp_infer import GraspInfer
        _INFER = GraspInfer()
        _log("GraspInfer loaded.")
    return _INFER


def _handle(req: dict) -> dict:
    cmd = req.get("cmd")
    if cmd == "ping":
        return {"ok": True, "pong": True}
    if cmd == "init":
        _get_infer()
        return {"ok": True, "msg": "loaded"}
    if cmd == "infer_topk":
        import numpy as np
        cloud = req.get("cloud")
        if cloud is None:
            return {"ok": False, "error": "missing 'cloud'"}
        pc = np.asarray(cloud, dtype=np.float32)
        if pc.ndim != 2 or pc.shape[1] != 3:
            return {"ok": False, "error": f"cloud shape {pc.shape}, expected (N,3)"}
        k = int(req.get("k", 5))
        min_score = float(req.get("min_score", 0.1))
        nms_radius = float(req.get("nms_radius", 0.02))
        out = _get_infer().infer_topk(
            pc, k=k, min_score=min_score, nms_radius=nms_radius
        )
        candidates = [
            {"pose": [float(x) for x in pose], "score": float(score)}
            for pose, score in out
        ]
        return {"ok": True, "candidates": candidates}
    return {"ok": False, "error": f"unknown cmd: {cmd!r}"}


def main() -> int:
    _log("server ready, waiting on stdin")
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except Exception as exc:
            _send({"ok": False, "error": f"json parse: {exc!r}"})
            continue
        try:
            resp = _handle(req)
        except Exception as exc:
            tb = traceback.format_exc()
            _log(f"handler crashed:\n{tb}")
            resp = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        _send(resp)
    _log("stdin closed, exiting")
    return 0


if __name__ == "__main__":
    sys.exit(main())
