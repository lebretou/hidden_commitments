#!/bin/bash
#SBATCH -N 1
#SBATCH --exclusive
#SBATCH -o /p/lustre1/rydzy1/hc2/logs/serve-%x-%j.out
# Serve one model with vLLM (OpenAI-compatible) on a matrix node and publish its endpoint.
# Usage: sbatch -J <name> -p <partition> -t <time> serve.sbatch <name> <hf_id> <tp> <dp> <max_model_len> [extra vllm args...]
# Endpoint file: /p/lustre1/rydzy1/hc2/endpoints/<name>.json  (removed on exit)
set -uo pipefail
NAME=$1; MODEL=$2; TP=$3; DP=$4; MML=$5; shift 5
ROOT=/p/lustre1/rydzy1/hc2
export HF_HOME=/p/lustre1/rydzy1/h100-clientbench/hf HF_HUB_OFFLINE=1
export CUDA_HOME=/usr/tce/packages/cuda/cuda-13.1.1
export VLLM_CACHE_ROOT=$ROOT/vllm-cache VLLM_ENGINE_READY_TIMEOUT_S=2400
PORT=$((8100 + RANDOM % 800))
mkdir -p $ROOT/endpoints
echo "=== $(date -Is) host=$(hostname) job=$SLURM_JOB_ID model=$MODEL tp=$TP dp=$DP mml=$MML port=$PORT extra=$*"
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
PATH=$ROOT/venvs/vllm32/bin:$PATH $ROOT/venvs/vllm32/bin/vllm serve "$MODEL" --served-model-name "$NAME" \
  --tensor-parallel-size "$TP" --data-parallel-size "$DP" --max-model-len "$MML" \
  --host 0.0.0.0 --port "$PORT" --gpu-memory-utilization 0.90 --enable-prefix-caching "$@" &
PID=$!
trap 'grep -q "\"job\":\"$SLURM_JOB_ID\"" $ROOT/endpoints/$NAME.json 2>/dev/null && rm -f $ROOT/endpoints/$NAME.json; kill $PID 2>/dev/null; sleep 5; kill -9 $PID 2>/dev/null' EXIT
for i in $(seq 1 360); do
  curl -sf -o /dev/null http://localhost:$PORT/health && break
  kill -0 $PID 2>/dev/null || { echo "FATAL serve died"; exit 41; }
  sleep 5
done
curl -sf -o /dev/null http://localhost:$PORT/health || { echo "FATAL no health"; exit 42; }
echo "{\"name\":\"$NAME\",\"model\":\"$MODEL\",\"url\":\"http://$(hostname):$PORT/v1\",\"job\":\"$SLURM_JOB_ID\",\"tp\":$TP,\"dp\":$DP,\"mml\":$MML,\"started\":\"$(date -Is)\"}" > $ROOT/endpoints/$NAME.json
echo "=== healthy $(date -Is)"; cat $ROOT/endpoints/$NAME.json
wait $PID
