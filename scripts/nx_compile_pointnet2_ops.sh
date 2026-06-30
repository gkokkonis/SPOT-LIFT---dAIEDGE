#!/usr/bin/env bash
# Compile Contact-GraspNet's PointNet++ custom TF ops for the Jetson NX
# (aarch64 sm_72) INSIDE the spot_graspnet container.
#
# The container ships TF 2.12 (NVIDIA aarch64 wheel) but not the .so files
# themselves — the upstream NVlabs scripts hardcode x86_64 paths + old
# GLIBCXX ABI flags that break against TF 2.12+nv23.06. We use the
# H-HChen/contact_graspnet_ros pattern (pull flags from tf.sysconfig)
# which emits the correct ABI for whatever TF wheel is installed.
#
# Background: the .so files are loaded by tf.load_op_library() inside
# Contact-GraspNet's PointNet2 SA/FP modules. Without them, the model
# build raises "Op type not registered 'FarthestPointSample'".
#
# Run on the Jetson AFTER the container image is built:
#   ssh jetson@192.168.2.140 'cd ~/SPOT-ARM-REPOSITORY && bash scripts/nx_compile_pointnet2_ops.sh'
#
# Idempotent — checks that each .so is loadable and skips the rebuild
# if it already works. Force rebuild with FORCE=1.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${IMAGE:-spot_graspnet:latest}"

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "[nx_compile_pointnet2_ops] image $IMAGE not found — build it first:" >&2
  echo "  bash scripts/nx_build_graspnet.sh" >&2
  exit 1
fi

FORCE="${FORCE:-0}"

# The actual compile + verify script that runs INSIDE the container.
# Kept as a heredoc so the per-op flags are visible without a second file.
INNER_SCRIPT=$(cat <<'INNER'
set -e
cd /workspace/applications/perception/contact_graspnet/pointnet2/tf_ops

# Pull the flags from the installed TF wheel — ABI flag, include path,
# library path, all matched to whatever tensorflow.compat.v1 resolves to.
TF_CFLAGS=$(python3 -c 'import tensorflow as tf; print(" ".join(tf.sysconfig.get_compile_flags()))')
TF_LFLAGS=$(python3 -c 'import tensorflow as tf; print(" ".join(tf.sysconfig.get_link_flags()))')
CUDA_DIR=${CUDA_DIR:-/usr/local/cuda}

echo "[compile] TF_CFLAGS = $TF_CFLAGS"
echo "[compile] TF_LFLAGS = $TF_LFLAGS"
echo "[compile] CUDA_DIR  = $CUDA_DIR"
echo

# Verify .so is loadable. We can't just check the file exists — an
# x86_64 .so left over from dev_sync will exist but fail to load.
verify_so() {
  local op_path="$1" so_name="$2"
  python3 - "$op_path/$so_name" <<'PY' 2>/dev/null
import sys, os
import tensorflow.compat.v1 as tf
try:
    tf.load_op_library(sys.argv[1])
except Exception as e:
    print(f"  load failed: {e}")
    sys.exit(1)
PY
}

compile_sampling() {
  echo "── compiling tf_ops/sampling/tf_sampling_so.so ──"
  cd /workspace/applications/perception/contact_graspnet/pointnet2/tf_ops/sampling
  rm -f tf_sampling_g.cu.o tf_sampling_so.so
  nvcc -std=c++14 -c -o tf_sampling_g.cu.o tf_sampling_g.cu \
       -I"$CUDA_DIR/include/" $TF_CFLAGS \
       -D GOOGLE_CUDA=1 -x cu -Xcompiler -fPIC \
       --expt-relaxed-constexpr
  g++ -std=c++14 -shared -o tf_sampling_so.so tf_sampling.cpp tf_sampling_g.cu.o \
      -I"$CUDA_DIR/include/" $TF_CFLAGS -fPIC \
      -lcudart $TF_LFLAGS -L"$CUDA_DIR/lib64/"
}

compile_grouping() {
  echo "── compiling tf_ops/grouping/tf_grouping_so.so ──"
  cd /workspace/applications/perception/contact_graspnet/pointnet2/tf_ops/grouping
  rm -f tf_grouping_g.cu.o tf_grouping_so.so
  nvcc -std=c++14 -c -o tf_grouping_g.cu.o tf_grouping_g.cu \
       -I"$CUDA_DIR/include/" $TF_CFLAGS \
       -D GOOGLE_CUDA=1 -x cu -Xcompiler -fPIC \
       --expt-relaxed-constexpr
  g++ -std=c++14 -shared -o tf_grouping_so.so tf_grouping.cpp tf_grouping_g.cu.o \
      -I"$CUDA_DIR/include/" $TF_CFLAGS -fPIC \
      -lcudart $TF_LFLAGS -L"$CUDA_DIR/lib64/"
}

compile_interpolate() {
  echo "── compiling tf_ops/3d_interpolation/tf_interpolate_so.so ──"
  cd /workspace/applications/perception/contact_graspnet/pointnet2/tf_ops/3d_interpolation
  rm -f tf_interpolate_so.so
  # 3d_interpolation is CPU-only (no .cu file in upstream) — just g++.
  g++ -std=c++14 -shared -o tf_interpolate_so.so tf_interpolate.cpp \
      -I"$CUDA_DIR/include/" $TF_CFLAGS -fPIC \
      -lcudart $TF_LFLAGS -L"$CUDA_DIR/lib64/"
}

# Build each op unless FORCE=0 and it already loads cleanly.
FORCE_BUILD="${FORCE:-0}"

for op_pair in "sampling:tf_sampling_so.so" "grouping:tf_grouping_so.so" "3d_interpolation:tf_interpolate_so.so"; do
  op="${op_pair%%:*}"
  so="${op_pair##*:}"
  full_path="/workspace/applications/perception/contact_graspnet/pointnet2/tf_ops/$op/$so"
  if [[ "$FORCE_BUILD" = "1" ]] || ! [[ -f "$full_path" ]] || ! verify_so "$op" "$so" >/dev/null 2>&1; then
    case "$op" in
      sampling)         compile_sampling ;;
      grouping)         compile_grouping ;;
      3d_interpolation) compile_interpolate ;;
    esac
  else
    echo "── tf_ops/$op/$so already loads — skipping"
  fi
done

echo
echo "── final verification ──"
python3 - <<'PY'
import tensorflow.compat.v1 as tf
ROOT = "/workspace/applications/perception/contact_graspnet/pointnet2/tf_ops"
all_ok = True
for op, so in [
    ("sampling",         "tf_sampling_so.so"),
    ("grouping",         "tf_grouping_so.so"),
    ("3d_interpolation", "tf_interpolate_so.so"),
]:
    path = f"{ROOT}/{op}/{so}"
    try:
        lib = tf.load_op_library(path)
        names = [op.name for op in lib.OP_LIST.op] if hasattr(lib, "OP_LIST") else "?"
        print(f"  ✓ {path}  → {names}")
    except Exception as e:
        print(f"  ✗ {path}  → {type(e).__name__}: {e}")
        all_ok = False
if not all_ok:
    raise SystemExit(2)
PY
echo
echo "all 3 .so files load cleanly on aarch64 sm_72."
INNER
)

echo "[nx_compile_pointnet2_ops] starting compile inside $IMAGE container"
echo "[nx_compile_pointnet2_ops] (set FORCE=1 to rebuild everything)"
echo

docker run --rm \
  -v "$REPO_ROOT:/workspace:rw" \
  -e FORCE="$FORCE" \
  --runtime nvidia \
  --entrypoint /bin/bash \
  "$IMAGE" \
  -c "$INNER_SCRIPT"

echo
echo "[nx_compile_pointnet2_ops] done. New .so files live in:"
ls -la "$REPO_ROOT/applications/perception/contact_graspnet/pointnet2/tf_ops"/{sampling,grouping,3d_interpolation}/*.so 2>&1 || true
