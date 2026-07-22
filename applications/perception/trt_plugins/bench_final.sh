#!/bin/bash
# Final honest A/B timing: real cloud input, idle GPU, 50 warm iterations.
# Also exports output JSONs for the 20000 (Route A) parity checks.
cd /home/jetson/SPOT-ARM-REPOSITORY/applications/perception/trt_plugins
L=/home/jetson/SPOT-ARM-REPOSITORY/logs/trt_spike
rm -f bench_final.status
for cfg in "2048 fp32 $L/points_fed_2048.bin" "2048 fp16 $L/points_fed_2048.bin" \
           "20000 fp32 $L/points_fed.bin" "20000 fp16 $L/points_fed.bin"; do
  set -- $cfg
  /usr/src/tensorrt/bin/trtexec --loadEngine=cgn_$1_$2.engine --plugins=./spot_pn2_plugins.so \
    --loadInputs=points:$3 --exportOutput=trt_out_$1_$2.json \
    --iterations=50 --warmUp=2000 > bench_$1_$2.log 2>&1
  echo "BENCH $1 $2 exit=$? $(grep -oE "median = [0-9.]+ ms" bench_$1_$2.log | head -1)" >> bench_final.status
done
echo ALLDONE >> bench_final.status
