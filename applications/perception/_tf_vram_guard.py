"""VRAM coexistence rules + optional FP16/XLA knobs for the CGN TF stack.

Import this module BEFORE any `tensorflow` or `jax` import so the env vars
take effect during the first CUDA initialisation. Vendored from
SPOT-LIFT3/src/config.py with mission constants stripped.

Optional optimisation knobs (off by default — set in the *parent* env
before spawning the CGN server subprocess):

  GRASPNET_FP16=1   enable TF auto mixed-precision graph rewrite
                    (fp16 compute on Tensor Cores; weights kept fp32).
                    Custom PointNet2 ops keep their original dtype —
                    TF inserts auto-cast boundaries around them.

  GRASPNET_XLA=1    enable XLA session-level JIT (global_jit_level=ON_1
                    via TF_XLA_FLAGS). First inference pays a compile
                    cost; subsequent inferences benefit from op fusion.

Both knobs are independent and can be combined. Active values are
logged once at module import so you can confirm from `cgn_server`
stderr what's actually on.
"""

import os
import sys


os.environ['TF_FORCE_GPU_ALLOW_GROWTH'] = 'true'
os.environ['XLA_PYTHON_CLIENT_PREALLOCATE'] = 'false'


def _flag(name: str) -> bool:
    return os.environ.get(name, '').strip().lower() in ('1', 'true', 'yes', 'on')


_fp16 = _flag('GRASPNET_FP16')
_xla = _flag('GRASPNET_XLA')

if _fp16:
    # Auto mixed-precision graph rewrite for TF1 compat graphs. Reads at
    # graph-build time; must be set before tf is imported.
    os.environ['TF_ENABLE_AUTO_MIXED_PRECISION'] = '1'

if _xla:
    # Session-level XLA JIT. ON_1 = cluster operators that benefit;
    # safer than ON_2 which is more aggressive but flakier on TF1 graphs.
    existing = os.environ.get('TF_XLA_FLAGS', '')
    flag = '--tf_xla_auto_jit=1'
    if flag not in existing:
        os.environ['TF_XLA_FLAGS'] = (existing + ' ' + flag).strip()

# Workaround for the jaxlib / jax_cuda12_plugin version-skew bug
# (jax #24901): TF 2.12's install downgrades jax + jaxlib to 0.4.30 but
# leaves `jax-cuda12-plugin` at 0.10.x. jaxlib 0.4.30's `gpu_sparse.py`
# then dereferences `jax_cuda12_plugin._sparse.sparse_supported`, which
# does not exist on the newer plugin → AttributeError during TF's
# internal `from jax import xla_computation` import chain. We patch the
# missing attribute defensively here (BEFORE TF triggers the JAX import)
# so the import chain completes. JAX itself is unused inside the
# perception module — only TF — and the EKF (which uses JAX directly
# elsewhere) is unaffected by this shim.
try:
    import jax_cuda12_plugin._sparse as _cgn_jax_sparse_shim  # type: ignore
    if not hasattr(_cgn_jax_sparse_shim, 'sparse_supported'):
        _cgn_jax_sparse_shim.sparse_supported = False
except Exception:
    pass  # plugin not installed → original import path works


sys.stderr.write(
    f"[tf_vram_guard] fp16={_fp16} xla={_xla} "
    f"(GRASPNET_FP16=set, GRASPNET_XLA=set to toggle)\n"
)
sys.stderr.flush()
