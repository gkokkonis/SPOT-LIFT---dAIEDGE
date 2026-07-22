// SPDX-License-Identifier: MIT
// TensorRT 8.5 (JetPack 5.1, Xavier NX / sm_72) custom plugins wrapping the
// PointNet++ ops Contact-GraspNet needs — the 6 op types the TRT ONNX parser
// can't convert (KPI 2.4/2.5 TensorRT-custom-plugin path):
//
//   FarthestPointSample (b,n,3)f -> (b,npoint)i           [attr npoint]
//   GatherPoint         (b,n,3)f,(b,m)i -> (b,m,3)f
//   QueryBallPoint      (b,n,3)f,(b,m,3)f -> (b,m,nsample)i,(b,m)i
//                                                          [attrs radius,nsample]
//   GroupPoint          (b,n,c)f,(b,m,ns)i -> (b,m,ns,c)f
//   ThreeNN             (b,n,3)f,(b,m,3)f -> (b,n,3)f,(b,n,3)i   [squared L2]
//   ThreeInterpolate    (b,m,c)f,(b,n,3)i,(b,n,3)f -> (b,n,c)f
//
// The first four kernels are VERBATIM copies of the repo's TF-op CUDA sources
// (pointnet2/tf_ops/{sampling,grouping}) so plugin output == the TF .so
// output by construction. ThreeNN/ThreeInterpolate are CPU-only in the TF
// build (tf_interpolate.cpp) — ported here to CUDA with identical semantics
// (squared distances, strict < comparisons, double accumulators for ThreeNN).
//
// Registered via REGISTER_TENSORRT_PLUGIN under version "1", namespace "" —
// the names match the ONNX custom-node op types, which is what the TRT ONNX
// parser's plugin-fallback importer looks up.
//
// Build (on the NX host):  make   (see Makefile next to this file)

#include <NvInfer.h>
#include <cuda_runtime_api.h>

#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

using namespace nvinfer1;

// ---------------------------------------------------------------------------
// Kernels — verbatim from tf_ops/sampling/tf_sampling_g.cu
// ---------------------------------------------------------------------------

__global__ void farthestpointsamplingKernel(int b, int n, int m,
                                            const float* __restrict__ dataset,
                                            float* __restrict__ temp,
                                            int* __restrict__ idxs) {
  if (m <= 0) return;
  const int BlockSize = 512;
  __shared__ float dists[BlockSize];
  __shared__ int dists_i[BlockSize];
  const int BufferSize = 3072;
  __shared__ float buf[BufferSize * 3];
  for (int i = blockIdx.x; i < b; i += gridDim.x) {
    int old = 0;
    if (threadIdx.x == 0) idxs[i * m + 0] = old;
    for (int j = threadIdx.x; j < n; j += blockDim.x) {
      temp[blockIdx.x * n + j] = 1e38;
    }
    for (int j = threadIdx.x; j < min(BufferSize, n) * 3; j += blockDim.x) {
      buf[j] = dataset[i * n * 3 + j];
    }
    __syncthreads();
    for (int j = 1; j < m; j++) {
      int besti = 0;
      float best = -1;
      float x1 = dataset[i * n * 3 + old * 3 + 0];
      float y1 = dataset[i * n * 3 + old * 3 + 1];
      float z1 = dataset[i * n * 3 + old * 3 + 2];
      for (int k = threadIdx.x; k < n; k += blockDim.x) {
        float td = temp[blockIdx.x * n + k];
        float x2, y2, z2;
        if (k < BufferSize) {
          x2 = buf[k * 3 + 0];
          y2 = buf[k * 3 + 1];
          z2 = buf[k * 3 + 2];
        } else {
          x2 = dataset[i * n * 3 + k * 3 + 0];
          y2 = dataset[i * n * 3 + k * 3 + 1];
          z2 = dataset[i * n * 3 + k * 3 + 2];
        }
        float d = (x2 - x1) * (x2 - x1) + (y2 - y1) * (y2 - y1) +
                  (z2 - z1) * (z2 - z1);
        float d2 = min(d, td);
        if (d2 != td) temp[blockIdx.x * n + k] = d2;
        if (d2 > best) {
          best = d2;
          besti = k;
        }
      }
      dists[threadIdx.x] = best;
      dists_i[threadIdx.x] = besti;
      for (int u = 0; (1 << u) < blockDim.x; u++) {
        __syncthreads();
        if (threadIdx.x < (blockDim.x >> (u + 1))) {
          int i1 = (threadIdx.x * 2) << u;
          int i2 = (threadIdx.x * 2 + 1) << u;
          if (dists[i1] < dists[i2]) {
            dists[i1] = dists[i2];
            dists_i[i1] = dists_i[i2];
          }
        }
      }
      __syncthreads();
      old = dists_i[0];
      if (threadIdx.x == 0) idxs[i * m + j] = old;
    }
  }
}

__global__ void gatherpointKernel(int b, int n, int m,
                                  const float* __restrict__ inp,
                                  const int* __restrict__ idx,
                                  float* __restrict__ out) {
  for (int i = blockIdx.x; i < b; i += gridDim.x) {
    for (int j = blockIdx.y * blockDim.x + threadIdx.x; j < m;
         j += blockDim.x * gridDim.y) {
      int a = idx[i * m + j];
      out[(i * m + j) * 3 + 0] = inp[(i * n + a) * 3 + 0];
      out[(i * m + j) * 3 + 1] = inp[(i * n + a) * 3 + 1];
      out[(i * m + j) * 3 + 2] = inp[(i * n + a) * 3 + 2];
    }
  }
}

// ---------------------------------------------------------------------------
// Kernels — verbatim from tf_ops/grouping/tf_grouping_g.cu
// ---------------------------------------------------------------------------

__global__ void query_ball_point_gpu(int b, int n, int m, float radius,
                                     int nsample, const float* xyz1,
                                     const float* xyz2, int* idx,
                                     int* pts_cnt) {
  int batch_index = blockIdx.x;
  xyz1 += n * 3 * batch_index;
  xyz2 += m * 3 * batch_index;
  idx += m * nsample * batch_index;
  pts_cnt += m * batch_index;

  int index = threadIdx.x;
  int stride = blockDim.x;

  for (int j = index; j < m; j += stride) {
    int cnt = 0;
    for (int k = 0; k < n; ++k) {
      if (cnt == nsample) break;  // only pick the FIRST nsample points in the ball
      float x2 = xyz2[j * 3 + 0];
      float y2 = xyz2[j * 3 + 1];
      float z2 = xyz2[j * 3 + 2];
      float x1 = xyz1[k * 3 + 0];
      float y1 = xyz1[k * 3 + 1];
      float z1 = xyz1[k * 3 + 2];
      float d = max(sqrtf((x2 - x1) * (x2 - x1) + (y2 - y1) * (y2 - y1) +
                          (z2 - z1) * (z2 - z1)),
                    1e-20f);
      if (d < radius) {
        if (cnt == 0) {  // pad with first hit so short balls have valid indices
          for (int l = 0; l < nsample; ++l) idx[j * nsample + l] = k;
        }
        idx[j * nsample + cnt] = k;
        cnt += 1;
      }
    }
    pts_cnt[j] = cnt;
  }
}

__global__ void group_point_gpu(int b, int n, int c, int m, int nsample,
                                const float* points, const int* idx,
                                float* out) {
  int batch_index = blockIdx.x;
  points += n * c * batch_index;
  idx += m * nsample * batch_index;
  out += m * nsample * c * batch_index;

  int index = threadIdx.x;
  int stride = blockDim.x;

  for (int j = index; j < m; j += stride) {
    for (int k = 0; k < nsample; ++k) {
      int ii = idx[j * nsample + k];
      for (int l = 0; l < c; ++l) {
        out[j * nsample * c + k * c + l] = points[ii * c + l];
      }
    }
  }
}

// ---------------------------------------------------------------------------
// CUDA ports of the CPU-only TF ops (tf_interpolate.cpp) — same semantics:
// squared L2 distances, strict '<' (first-lowest-index wins ties), double
// accumulators for the running best-3 exactly like threenn_cpu.
// ---------------------------------------------------------------------------

__global__ void three_nn_gpu(int b, int n, int m,
                             const float* __restrict__ xyz1,
                             const float* __restrict__ xyz2,
                             float* __restrict__ dist,
                             int* __restrict__ idx) {
  int tid = blockIdx.x * blockDim.x + threadIdx.x;
  int total = b * n;
  for (int t = tid; t < total; t += gridDim.x * blockDim.x) {
    int i = t / n;
    int j = t % n;
    const float* p1 = xyz1 + (i * n + j) * 3;
    const float* base2 = xyz2 + i * m * 3;
    float x1 = p1[0], y1 = p1[1], z1 = p1[2];
    double best1 = 1e40, best2 = 1e40, best3 = 1e40;
    int besti1 = 0, besti2 = 0, besti3 = 0;
    for (int k = 0; k < m; ++k) {
      float x2 = base2[k * 3 + 0];
      float y2 = base2[k * 3 + 1];
      float z2 = base2[k * 3 + 2];
      double d = (double)(x2 - x1) * (x2 - x1) + (double)(y2 - y1) * (y2 - y1) +
                 (double)(z2 - z1) * (z2 - z1);
      if (d < best1) {
        best3 = best2; besti3 = besti2;
        best2 = best1; besti2 = besti1;
        best1 = d;     besti1 = k;
      } else if (d < best2) {
        best3 = best2; besti3 = besti2;
        best2 = d;     besti2 = k;
      } else if (d < best3) {
        best3 = d;     besti3 = k;
      }
    }
    float* dj = dist + (i * n + j) * 3;
    int* ij = idx + (i * n + j) * 3;
    dj[0] = (float)best1; ij[0] = besti1;
    dj[1] = (float)best2; ij[1] = besti2;
    dj[2] = (float)best3; ij[2] = besti3;
  }
}

__global__ void three_interpolate_gpu(int b, int m, int c, int n,
                                      const float* __restrict__ points,
                                      const int* __restrict__ idx,
                                      const float* __restrict__ weight,
                                      float* __restrict__ out) {
  int tid = blockIdx.x * blockDim.x + threadIdx.x;
  int total = b * n * c;
  for (int t = tid; t < total; t += gridDim.x * blockDim.x) {
    int l = t % c;
    int j = (t / c) % n;
    int i = t / (n * c);
    const int* ij = idx + (i * n + j) * 3;
    const float* wj = weight + (i * n + j) * 3;
    const float* pb = points + i * m * c;
    out[t] = pb[ij[0] * c + l] * wj[0] + pb[ij[1] * c + l] * wj[1] +
             pb[ij[2] * c + l] * wj[2];
  }
}

// ---------------------------------------------------------------------------
// Plugin scaffolding
// ---------------------------------------------------------------------------

namespace {

constexpr const char* kVersion = "1";

void writeAll(char*& p, const void* src, size_t len) {
  std::memcpy(p, src, len);
  p += len;
}
void readAll(const char*& p, void* dst, size_t len) {
  std::memcpy(dst, p, len);
  p += len;
}

// Small helper: parse an int/float plugin field regardless of exact width the
// ONNX parser chose (INT32/INT64 for ints).
int64_t fieldAsInt(const PluginField& f) {
  // TRT 8.5 has no kINT64 field type — the ONNX parser hands ints over as
  // kINT32 (int attrs) — but accept the narrower widths defensively too.
  if (f.type == PluginFieldType::kINT32) return *static_cast<const int32_t*>(f.data);
  if (f.type == PluginFieldType::kINT16) return *static_cast<const int16_t*>(f.data);
  if (f.type == PluginFieldType::kINT8) return *static_cast<const int8_t*>(f.data);
  return 0;
}
float fieldAsFloat(const PluginField& f) {
  if (f.type == PluginFieldType::kFLOAT32) return *static_cast<const float*>(f.data);
  if (f.type == PluginFieldType::kFLOAT64) return (float)*static_cast<const double*>(f.data);
  return 0.f;
}

// Common base: everything except the per-op bits.
class Pn2PluginBase : public IPluginV2DynamicExt {
 public:
  int initialize() noexcept override { return 0; }
  void terminate() noexcept override {}
  void destroy() noexcept override { delete this; }
  void setPluginNamespace(const char* ns) noexcept override { mNamespace = ns ? ns : ""; }
  const char* getPluginNamespace() const noexcept override { return mNamespace.c_str(); }
  const char* getPluginVersion() const noexcept override { return kVersion; }
  void configurePlugin(const DynamicPluginTensorDesc*, int,
                       const DynamicPluginTensorDesc*, int) noexcept override {}
  size_t getWorkspaceSize(const PluginTensorDesc*, int, const PluginTensorDesc*,
                          int) const noexcept override { return 0; }

 protected:
  std::string mNamespace;
};

// Shared creator plumbing.
template <typename PluginT>
class Pn2CreatorBase : public IPluginCreator {
 public:
  Pn2CreatorBase() {
    mFC.nbFields = 0;
    mFC.fields = nullptr;
  }
  const char* getPluginVersion() const noexcept override { return kVersion; }
  const PluginFieldCollection* getFieldNames() noexcept override { return &mFC; }
  void setPluginNamespace(const char* ns) noexcept override { mNamespace = ns ? ns : ""; }
  const char* getPluginNamespace() const noexcept override { return mNamespace.c_str(); }
  IPluginV2* deserializePlugin(const char* /*name*/, const void* data,
                               size_t len) noexcept override {
    return new PluginT(data, len);
  }

 protected:
  PluginFieldCollection mFC;
  std::string mNamespace;
};

// ---------------------------------------------------------------------------
// FarthestPointSample
// ---------------------------------------------------------------------------

class FarthestPointSamplePlugin : public Pn2PluginBase {
 public:
  explicit FarthestPointSamplePlugin(int npoint) : mNpoint(npoint) {}
  FarthestPointSamplePlugin(const void* data, size_t) {
    const char* p = static_cast<const char*>(data);
    readAll(p, &mNpoint, sizeof(mNpoint));
  }
  const char* getPluginType() const noexcept override { return "FarthestPointSample"; }
  int getNbOutputs() const noexcept override { return 1; }
  IPluginV2DynamicExt* clone() const noexcept override {
    auto* p = new FarthestPointSamplePlugin(mNpoint);
    p->setPluginNamespace(mNamespace.c_str());
    return p;
  }
  DimsExprs getOutputDimensions(int, const DimsExprs* inputs, int,
                                IExprBuilder& eb) noexcept override {
    DimsExprs out;
    out.nbDims = 2;
    out.d[0] = inputs[0].d[0];
    out.d[1] = eb.constant(mNpoint);
    return out;
  }
  bool supportsFormatCombination(int pos, const PluginTensorDesc* io, int,
                                 int) noexcept override {
    if (io[pos].format != TensorFormat::kLINEAR) return false;
    return pos == 0 ? io[0].type == DataType::kFLOAT
                    : io[1].type == DataType::kINT32;
  }
  DataType getOutputDataType(int, const DataType*, int) const noexcept override {
    return DataType::kINT32;
  }
  size_t getWorkspaceSize(const PluginTensorDesc* in, int,
                          const PluginTensorDesc*, int) const noexcept override {
    // farthestpointsamplingKernel runs 32 blocks, each with an n-float temp.
    return sizeof(float) * 32 * in[0].dims.d[1];
  }
  int enqueue(const PluginTensorDesc* inDesc, const PluginTensorDesc*,
              const void* const* inputs, void* const* outputs, void* ws,
              cudaStream_t stream) noexcept override {
    int b = inDesc[0].dims.d[0];
    int n = inDesc[0].dims.d[1];
    farthestpointsamplingKernel<<<32, 512, 0, stream>>>(
        b, n, mNpoint, static_cast<const float*>(inputs[0]),
        static_cast<float*>(ws), static_cast<int*>(outputs[0]));
    return cudaPeekAtLastError() == cudaSuccess ? 0 : 1;
  }
  size_t getSerializationSize() const noexcept override { return sizeof(mNpoint); }
  void serialize(void* buffer) const noexcept override {
    char* p = static_cast<char*>(buffer);
    writeAll(p, &mNpoint, sizeof(mNpoint));
  }

 private:
  int mNpoint{0};
};

class FarthestPointSampleCreator
    : public Pn2CreatorBase<FarthestPointSamplePlugin> {
 public:
  FarthestPointSampleCreator() {
    // The ONNX parser only forwards node attributes that the creator
    // DECLARES here — an empty list means createPlugin() gets no fields.
    static std::vector<PluginField> f = {
        PluginField("npoint", nullptr, PluginFieldType::kINT32, 1)};
    mFC.nbFields = (int)f.size();
    mFC.fields = f.data();
  }
  const char* getPluginName() const noexcept override { return "FarthestPointSample"; }
  IPluginV2* createPlugin(const char*, const PluginFieldCollection* fc) noexcept override {
    int npoint = 0;
    for (int i = 0; i < fc->nbFields; ++i) {
      if (!strcmp(fc->fields[i].name, "npoint")) npoint = (int)fieldAsInt(fc->fields[i]);
    }
    return new FarthestPointSamplePlugin(npoint);
  }
};

// ---------------------------------------------------------------------------
// GatherPoint
// ---------------------------------------------------------------------------

class GatherPointPlugin : public Pn2PluginBase {
 public:
  GatherPointPlugin() = default;
  GatherPointPlugin(const void*, size_t) {}
  const char* getPluginType() const noexcept override { return "GatherPoint"; }
  int getNbOutputs() const noexcept override { return 1; }
  IPluginV2DynamicExt* clone() const noexcept override {
    auto* p = new GatherPointPlugin();
    p->setPluginNamespace(mNamespace.c_str());
    return p;
  }
  DimsExprs getOutputDimensions(int, const DimsExprs* inputs, int,
                                IExprBuilder& eb) noexcept override {
    DimsExprs out;
    out.nbDims = 3;
    out.d[0] = inputs[0].d[0];
    out.d[1] = inputs[1].d[1];
    out.d[2] = eb.constant(3);
    return out;
  }
  bool supportsFormatCombination(int pos, const PluginTensorDesc* io, int,
                                 int) noexcept override {
    if (io[pos].format != TensorFormat::kLINEAR) return false;
    switch (pos) {
      case 0: return io[0].type == DataType::kFLOAT;
      case 1: return io[1].type == DataType::kINT32;
      default: return io[pos].type == DataType::kFLOAT;
    }
  }
  DataType getOutputDataType(int, const DataType*, int) const noexcept override {
    return DataType::kFLOAT;
  }
  int enqueue(const PluginTensorDesc* inDesc, const PluginTensorDesc*,
              const void* const* inputs, void* const* outputs, void*,
              cudaStream_t stream) noexcept override {
    int b = inDesc[0].dims.d[0];
    int n = inDesc[0].dims.d[1];
    int m = inDesc[1].dims.d[1];
    gatherpointKernel<<<dim3(2, 8, 1), 512, 0, stream>>>(
        b, n, m, static_cast<const float*>(inputs[0]),
        static_cast<const int*>(inputs[1]), static_cast<float*>(outputs[0]));
    return cudaPeekAtLastError() == cudaSuccess ? 0 : 1;
  }
  size_t getSerializationSize() const noexcept override { return 0; }
  void serialize(void*) const noexcept override {}
};

class GatherPointCreator : public Pn2CreatorBase<GatherPointPlugin> {
 public:
  const char* getPluginName() const noexcept override { return "GatherPoint"; }
  IPluginV2* createPlugin(const char*, const PluginFieldCollection*) noexcept override {
    return new GatherPointPlugin();
  }
};

// ---------------------------------------------------------------------------
// QueryBallPoint
// ---------------------------------------------------------------------------

class QueryBallPointPlugin : public Pn2PluginBase {
 public:
  QueryBallPointPlugin(float radius, int nsample)
      : mRadius(radius), mNsample(nsample) {}
  QueryBallPointPlugin(const void* data, size_t) {
    const char* p = static_cast<const char*>(data);
    readAll(p, &mRadius, sizeof(mRadius));
    readAll(p, &mNsample, sizeof(mNsample));
  }
  const char* getPluginType() const noexcept override { return "QueryBallPoint"; }
  int getNbOutputs() const noexcept override { return 2; }
  IPluginV2DynamicExt* clone() const noexcept override {
    auto* p = new QueryBallPointPlugin(mRadius, mNsample);
    p->setPluginNamespace(mNamespace.c_str());
    return p;
  }
  DimsExprs getOutputDimensions(int outputIndex, const DimsExprs* inputs, int,
                                IExprBuilder& eb) noexcept override {
    DimsExprs out;
    if (outputIndex == 0) {  // idx (b, m, nsample)
      out.nbDims = 3;
      out.d[0] = inputs[1].d[0];
      out.d[1] = inputs[1].d[1];
      out.d[2] = eb.constant(mNsample);
    } else {  // pts_cnt (b, m)
      out.nbDims = 2;
      out.d[0] = inputs[1].d[0];
      out.d[1] = inputs[1].d[1];
    }
    return out;
  }
  bool supportsFormatCombination(int pos, const PluginTensorDesc* io, int,
                                 int) noexcept override {
    if (io[pos].format != TensorFormat::kLINEAR) return false;
    return pos < 2 ? io[pos].type == DataType::kFLOAT
                   : io[pos].type == DataType::kINT32;
  }
  DataType getOutputDataType(int, const DataType*, int) const noexcept override {
    return DataType::kINT32;
  }
  int enqueue(const PluginTensorDesc* inDesc, const PluginTensorDesc*,
              const void* const* inputs, void* const* outputs, void*,
              cudaStream_t stream) noexcept override {
    int b = inDesc[0].dims.d[0];
    int n = inDesc[0].dims.d[1];
    int m = inDesc[1].dims.d[1];
    query_ball_point_gpu<<<b, 256, 0, stream>>>(
        b, n, m, mRadius, mNsample, static_cast<const float*>(inputs[0]),
        static_cast<const float*>(inputs[1]), static_cast<int*>(outputs[0]),
        static_cast<int*>(outputs[1]));
    return cudaPeekAtLastError() == cudaSuccess ? 0 : 1;
  }
  size_t getSerializationSize() const noexcept override {
    return sizeof(mRadius) + sizeof(mNsample);
  }
  void serialize(void* buffer) const noexcept override {
    char* p = static_cast<char*>(buffer);
    writeAll(p, &mRadius, sizeof(mRadius));
    writeAll(p, &mNsample, sizeof(mNsample));
  }

 private:
  float mRadius{0.f};
  int mNsample{0};
};

class QueryBallPointCreator : public Pn2CreatorBase<QueryBallPointPlugin> {
 public:
  QueryBallPointCreator() {
    static std::vector<PluginField> f = {
        PluginField("radius", nullptr, PluginFieldType::kFLOAT32, 1),
        PluginField("nsample", nullptr, PluginFieldType::kINT32, 1)};
    mFC.nbFields = (int)f.size();
    mFC.fields = f.data();
  }
  const char* getPluginName() const noexcept override { return "QueryBallPoint"; }
  IPluginV2* createPlugin(const char*, const PluginFieldCollection* fc) noexcept override {
    float radius = 0.f;
    int nsample = 0;
    for (int i = 0; i < fc->nbFields; ++i) {
      if (!strcmp(fc->fields[i].name, "radius")) radius = fieldAsFloat(fc->fields[i]);
      if (!strcmp(fc->fields[i].name, "nsample")) nsample = (int)fieldAsInt(fc->fields[i]);
    }
    return new QueryBallPointPlugin(radius, nsample);
  }
};

// ---------------------------------------------------------------------------
// GroupPoint
// ---------------------------------------------------------------------------

class GroupPointPlugin : public Pn2PluginBase {
 public:
  GroupPointPlugin() = default;
  GroupPointPlugin(const void*, size_t) {}
  const char* getPluginType() const noexcept override { return "GroupPoint"; }
  int getNbOutputs() const noexcept override { return 1; }
  IPluginV2DynamicExt* clone() const noexcept override {
    auto* p = new GroupPointPlugin();
    p->setPluginNamespace(mNamespace.c_str());
    return p;
  }
  DimsExprs getOutputDimensions(int, const DimsExprs* inputs, int,
                                IExprBuilder&) noexcept override {
    DimsExprs out;
    out.nbDims = 4;  // (b, m, nsample, c)
    out.d[0] = inputs[0].d[0];
    out.d[1] = inputs[1].d[1];
    out.d[2] = inputs[1].d[2];
    out.d[3] = inputs[0].d[2];
    return out;
  }
  bool supportsFormatCombination(int pos, const PluginTensorDesc* io, int,
                                 int) noexcept override {
    if (io[pos].format != TensorFormat::kLINEAR) return false;
    switch (pos) {
      case 0: return io[0].type == DataType::kFLOAT;
      case 1: return io[1].type == DataType::kINT32;
      default: return io[pos].type == DataType::kFLOAT;
    }
  }
  DataType getOutputDataType(int, const DataType*, int) const noexcept override {
    return DataType::kFLOAT;
  }
  int enqueue(const PluginTensorDesc* inDesc, const PluginTensorDesc*,
              const void* const* inputs, void* const* outputs, void*,
              cudaStream_t stream) noexcept override {
    int b = inDesc[0].dims.d[0];
    int n = inDesc[0].dims.d[1];
    int c = inDesc[0].dims.d[2];
    int m = inDesc[1].dims.d[1];
    int nsample = inDesc[1].dims.d[2];
    group_point_gpu<<<b, 256, 0, stream>>>(
        b, n, c, m, nsample, static_cast<const float*>(inputs[0]),
        static_cast<const int*>(inputs[1]), static_cast<float*>(outputs[0]));
    return cudaPeekAtLastError() == cudaSuccess ? 0 : 1;
  }
  size_t getSerializationSize() const noexcept override { return 0; }
  void serialize(void*) const noexcept override {}
};

class GroupPointCreator : public Pn2CreatorBase<GroupPointPlugin> {
 public:
  const char* getPluginName() const noexcept override { return "GroupPoint"; }
  IPluginV2* createPlugin(const char*, const PluginFieldCollection*) noexcept override {
    return new GroupPointPlugin();
  }
};

// ---------------------------------------------------------------------------
// ThreeNN
// ---------------------------------------------------------------------------

class ThreeNNPlugin : public Pn2PluginBase {
 public:
  ThreeNNPlugin() = default;
  ThreeNNPlugin(const void*, size_t) {}
  const char* getPluginType() const noexcept override { return "ThreeNN"; }
  int getNbOutputs() const noexcept override { return 2; }
  IPluginV2DynamicExt* clone() const noexcept override {
    auto* p = new ThreeNNPlugin();
    p->setPluginNamespace(mNamespace.c_str());
    return p;
  }
  DimsExprs getOutputDimensions(int, const DimsExprs* inputs, int,
                                IExprBuilder& eb) noexcept override {
    DimsExprs out;  // both outputs: (b, n, 3)
    out.nbDims = 3;
    out.d[0] = inputs[0].d[0];
    out.d[1] = inputs[0].d[1];
    out.d[2] = eb.constant(3);
    return out;
  }
  bool supportsFormatCombination(int pos, const PluginTensorDesc* io, int,
                                 int) noexcept override {
    if (io[pos].format != TensorFormat::kLINEAR) return false;
    // in0, in1, out0 float; out1 int32
    return pos == 3 ? io[3].type == DataType::kINT32
                    : io[pos].type == DataType::kFLOAT;
  }
  DataType getOutputDataType(int index, const DataType*, int) const noexcept override {
    return index == 0 ? DataType::kFLOAT : DataType::kINT32;
  }
  int enqueue(const PluginTensorDesc* inDesc, const PluginTensorDesc*,
              const void* const* inputs, void* const* outputs, void*,
              cudaStream_t stream) noexcept override {
    int b = inDesc[0].dims.d[0];
    int n = inDesc[0].dims.d[1];
    int m = inDesc[1].dims.d[1];
    int total = b * n;
    int block = 256;
    int grid = (total + block - 1) / block;
    if (grid > 4096) grid = 4096;
    three_nn_gpu<<<grid, block, 0, stream>>>(
        b, n, m, static_cast<const float*>(inputs[0]),
        static_cast<const float*>(inputs[1]), static_cast<float*>(outputs[0]),
        static_cast<int*>(outputs[1]));
    return cudaPeekAtLastError() == cudaSuccess ? 0 : 1;
  }
  size_t getSerializationSize() const noexcept override { return 0; }
  void serialize(void*) const noexcept override {}
};

class ThreeNNCreator : public Pn2CreatorBase<ThreeNNPlugin> {
 public:
  const char* getPluginName() const noexcept override { return "ThreeNN"; }
  IPluginV2* createPlugin(const char*, const PluginFieldCollection*) noexcept override {
    return new ThreeNNPlugin();
  }
};

// ---------------------------------------------------------------------------
// ThreeInterpolate
// ---------------------------------------------------------------------------

class ThreeInterpolatePlugin : public Pn2PluginBase {
 public:
  ThreeInterpolatePlugin() = default;
  ThreeInterpolatePlugin(const void*, size_t) {}
  const char* getPluginType() const noexcept override { return "ThreeInterpolate"; }
  int getNbOutputs() const noexcept override { return 1; }
  IPluginV2DynamicExt* clone() const noexcept override {
    auto* p = new ThreeInterpolatePlugin();
    p->setPluginNamespace(mNamespace.c_str());
    return p;
  }
  DimsExprs getOutputDimensions(int, const DimsExprs* inputs, int,
                                IExprBuilder&) noexcept override {
    DimsExprs out;  // (b, n, c)
    out.nbDims = 3;
    out.d[0] = inputs[0].d[0];
    out.d[1] = inputs[1].d[1];
    out.d[2] = inputs[0].d[2];
    return out;
  }
  bool supportsFormatCombination(int pos, const PluginTensorDesc* io, int,
                                 int) noexcept override {
    if (io[pos].format != TensorFormat::kLINEAR) return false;
    // points f, idx i, weight f, out f
    return pos == 1 ? io[1].type == DataType::kINT32
                    : io[pos].type == DataType::kFLOAT;
  }
  DataType getOutputDataType(int, const DataType*, int) const noexcept override {
    return DataType::kFLOAT;
  }
  int enqueue(const PluginTensorDesc* inDesc, const PluginTensorDesc*,
              const void* const* inputs, void* const* outputs, void*,
              cudaStream_t stream) noexcept override {
    int b = inDesc[0].dims.d[0];
    int m = inDesc[0].dims.d[1];
    int c = inDesc[0].dims.d[2];
    int n = inDesc[1].dims.d[1];
    int total = b * n * c;
    int block = 256;
    int grid = (total + block - 1) / block;
    if (grid > 8192) grid = 8192;
    three_interpolate_gpu<<<grid, block, 0, stream>>>(
        b, m, c, n, static_cast<const float*>(inputs[0]),
        static_cast<const int*>(inputs[1]),
        static_cast<const float*>(inputs[2]), static_cast<float*>(outputs[0]));
    return cudaPeekAtLastError() == cudaSuccess ? 0 : 1;
  }
  size_t getSerializationSize() const noexcept override { return 0; }
  void serialize(void*) const noexcept override {}
};

class ThreeInterpolateCreator : public Pn2CreatorBase<ThreeInterpolatePlugin> {
 public:
  const char* getPluginName() const noexcept override { return "ThreeInterpolate"; }
  IPluginV2* createPlugin(const char*, const PluginFieldCollection*) noexcept override {
    return new ThreeInterpolatePlugin();
  }
};

// ---------------------------------------------------------------------------

REGISTER_TENSORRT_PLUGIN(FarthestPointSampleCreator);
REGISTER_TENSORRT_PLUGIN(GatherPointCreator);
REGISTER_TENSORRT_PLUGIN(QueryBallPointCreator);
REGISTER_TENSORRT_PLUGIN(GroupPointCreator);
REGISTER_TENSORRT_PLUGIN(ThreeNNCreator);
REGISTER_TENSORRT_PLUGIN(ThreeInterpolateCreator);

}  // namespace
