#!/bin/bash
cd /home/jetson/SPOT-ARM-REPOSITORY/applications/perception/trt_plugins
T=/usr/src/tensorrt/bin/trtexec
rm -f build_all.status
for cfg in "2048 fp32" "2048 fp16" "20000 fp32" "20000 fp16"; do
  set -- $cfg
  N=$1; P=$2
  FLAG=""; [ "$P" = "fp16" ] && FLAG="--fp16"
  $T --onnx=cgn_$N.onnx --plugins=./spot_pn2_plugins.so $FLAG \
     --saveEngine=cgn_${N}_${P}.engine --memPoolSize=workspace:2048 \
     --iterations=50 --warmUp=2000 > build_${N}_${P}.log 2>&1
  echo "DONE $N $P exit=$?" >> build_all.status
done
echo ALLDONE >> build_all.status
