# Build the PointNet++ TensorRT plugin pack on the Jetson NX host
# (JetPack 5.1: CUDA 11.4, TensorRT 8.5, gcc 9).  Usage:  make
NVCC ?= /usr/local/cuda/bin/nvcc
ARCH ?= -gencode arch=compute_72,code=sm_72

spot_pn2_plugins.so: spot_pn2_plugins.cu
	$(NVCC) $(ARCH) -O3 -std=c++14 -Xcompiler -fPIC -shared $< -o $@ -lnvinfer

clean:
	rm -f spot_pn2_plugins.so
