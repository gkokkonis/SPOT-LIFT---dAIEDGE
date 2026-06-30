"""Client that runs `cgn_server.py` in the dedicated TF 2.12 venv.

Speaks line-delimited JSON over a long-lived subprocess.  Lazy-spawn on
first inference; reuse the same process for the rest of the session so
the TF model only loads once.

Usage from `applications/spot_setup.py`:

    from applications.perception.cgn_client import ContactGraspNetClient
    client = ContactGraspNetClient()                 # spawns subprocess on first call
    candidates = client.infer_topk(cloud_body, k=5)  # → List[(pose6, score)]

Returns an empty list on any error — the demo falls back to cube
ground-truth IK in that case.
"""

import json
import os
import subprocess
import sys
import threading
from pathlib import Path


# `.cgn_venv` is the dedicated Python 3.10 + TF 2.12 + numpy 1.x venv
# created next to this repo.  See `SETUP.md` for the install command.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_VENV_PY = _REPO_ROOT / ".cgn_venv" / "bin" / "python"
_SERVER_MODULE = "applications.perception.cgn_server"

# nvidia-* pip wheels ship their .so libs inside site-packages.  TF 2.12's
# native CUDA loader uses dlopen() with the standard search path, so we
# must prepend these wheel lib dirs to LD_LIBRARY_PATH before spawning
# the subprocess. Otherwise TF cannot find libcudart / libcudnn /
# libcublas / etc. and silently falls back to CPU — and Contact-GraspNet's
# PointNet2 ops are GPU-only, so it would then crash with
# "No OpKernel was registered to support Op 'FarthestPointSample'".
_NVIDIA_LIB_BASE = _REPO_ROOT / ".cgn_venv" / "lib" / "python3.10" / "site-packages" / "nvidia"
_NVIDIA_LIB_SUBDIRS = [
    "cuda_runtime/lib",
    "cudnn/lib",
    "cublas/lib",
    "cusparse/lib",
    "cusolver/lib",
    "cufft/lib",
    "curand/lib",
    "nccl/lib",
]


class ContactGraspNetClient:
    """Subprocess client.  One instance per sim — keeps the model loaded
    in the venv process between calls so successive B-presses don't
    re-pay the ~10s TF startup cost."""

    def __init__(self, timeout_sec: float = 30.0):
        self._proc = None
        self._timeout = timeout_sec
        self._stderr_thread = None
        self._last_error = None

    # ------------------------------------------------------------------
    def _spawn(self) -> bool:
        if self._proc is not None and self._proc.poll() is None:
            return True  # already alive

        if not _VENV_PY.exists():
            self._last_error = (
                f".cgn_venv not found at {_VENV_PY!s} — run the venv "
                f"install command from SETUP.md"
            )
            return False

        # Build a CLEAN env — do NOT inherit Isaac Sim's PYTHONHOME /
        # PYTHONPATH / sys.path leakage, otherwise the venv's Python 3.10
        # picks up Isaac Sim's Python 3.11 stdlib and crashes immediately
        # with `cannot import name 'NamespaceLoader' from importlib`.
        # Only the variables our subprocess actually needs are forwarded.
        env = {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "HOME": os.environ.get("HOME", "/tmp"),
            "LANG": os.environ.get("LANG", "C.UTF-8"),
            "LC_ALL": os.environ.get("LC_ALL", "C.UTF-8"),
            # Repo root for `applications.perception.*` imports inside the venv.
            "PYTHONPATH": str(_REPO_ROOT),
            "TF_FORCE_GPU_ALLOW_GROWTH": "true",
            "XLA_PYTHON_CLIENT_PREALLOCATE": "false",
            "TF_CPP_MIN_LOG_LEVEL": "2",  # suppress info logs on stderr
        }
        # Inject the nvidia-*-cu11 pip wheel lib dirs so TF finds CUDA at runtime.
        nvidia_paths = [
            str(_NVIDIA_LIB_BASE / sub)
            for sub in _NVIDIA_LIB_SUBDIRS
            if (_NVIDIA_LIB_BASE / sub).is_dir()
        ]
        if nvidia_paths:
            env["LD_LIBRARY_PATH"] = os.pathsep.join(nvidia_paths)
        # Forward CUDA visibility if the parent set it explicitly.
        for k in ("CUDA_VISIBLE_DEVICES", "NVIDIA_VISIBLE_DEVICES"):
            if k in os.environ:
                env[k] = os.environ[k]
        # Forward CGN optimisation knobs (see applications/perception/_tf_vram_guard.py).
        for k in ("GRASPNET_FP16", "GRASPNET_XLA"):
            if k in os.environ:
                env[k] = os.environ[k]

        try:
            self._proc = subprocess.Popen(
                [str(_VENV_PY), "-m", _SERVER_MODULE],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
                cwd=str(_REPO_ROOT),
                text=True,
                bufsize=1,  # line-buffered
            )
        except Exception as exc:
            self._last_error = f"spawn failed: {exc!r}"
            self._proc = None
            return False

        # Forward subprocess stderr to our stderr so server logs are visible.
        self._stderr_thread = threading.Thread(
            target=self._pump_stderr, daemon=True
        )
        self._stderr_thread.start()
        return True

    def _pump_stderr(self) -> None:
        try:
            if self._proc is None or self._proc.stderr is None:
                return
            for line in self._proc.stderr:
                sys.stderr.write(line)
                sys.stderr.flush()
        except Exception:
            pass

    # ------------------------------------------------------------------
    def _request(self, payload: dict):
        if not self._spawn():
            return None
        try:
            self._proc.stdin.write(json.dumps(payload) + "\n")
            self._proc.stdin.flush()
        except Exception as exc:
            self._last_error = f"write failed: {exc!r}"
            return None
        try:
            line = self._proc.stdout.readline()
        except Exception as exc:
            self._last_error = f"read failed: {exc!r}"
            return None
        if not line:
            self._last_error = "subprocess closed stdout"
            return None
        try:
            return json.loads(line.strip())
        except Exception as exc:
            self._last_error = f"json parse failed: {exc!r} line={line!r}"
            return None

    # ------------------------------------------------------------------
    def ping(self) -> bool:
        resp = self._request({"cmd": "ping"})
        return bool(resp and resp.get("ok") and resp.get("pong"))

    def init(self) -> bool:
        """Pre-warm the model.  Optional — first infer_topk does this too."""
        resp = self._request({"cmd": "init"})
        return bool(resp and resp.get("ok"))

    def infer_topk(
        self,
        cloud,
        k: int = 5,
        min_score: float = 0.1,
        nms_radius: float = 0.02,
    ):
        """Run Contact-GraspNet top-k in the subprocess.  Returns
        List[(pose_numpy_6, score_float)]; empty list on any failure."""
        import numpy as np

        cloud_list = np.asarray(cloud, dtype=np.float32).tolist()
        resp = self._request({
            "cmd": "infer_topk",
            "cloud": cloud_list,
            "k": int(k),
            "min_score": float(min_score),
            "nms_radius": float(nms_radius),
        })
        if not resp or not resp.get("ok"):
            err = (resp or {}).get("error", self._last_error)
            sys.stderr.write(f"[cgn_client] infer_topk error: {err}\n")
            return []
        out = []
        for cand in resp.get("candidates", []):
            pose = np.asarray(cand["pose"], dtype=np.float32)
            score = float(cand["score"])
            out.append((pose, score))
        return out

    # ------------------------------------------------------------------
    def close(self) -> None:
        if self._proc is not None:
            try:
                if self._proc.stdin and not self._proc.stdin.closed:
                    self._proc.stdin.close()
            except Exception:
                pass
            try:
                self._proc.wait(timeout=5.0)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            self._proc = None

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass
