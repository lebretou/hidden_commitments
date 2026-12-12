#!/bin/bash
# TUO (tuolumne, 4x MI300A per node): serve one GGUF model with llama.cpp (one server per GPU) and run the
# reasoning-off vs reasoning-on comparison (D-063). Submit with:
#   flux batch -N1 -q pbatch -t 4h --exclusive --job-name hc2-<name> --output logs/final/tuo-<name>-{{id}}.out \
#       scripts/tuo_reasoning.sh <name> <gguf> <parallel> <ctx_per_slot> [extra llama-server args]
set -uo pipefail
NAME=$1; GGUF=$2; PAR=$3; CTX=$4; shift 4
REPO=${HC2_REPO:-$(cd "$(dirname "$0")/.." && pwd)}
cd $REPO
BIN=${LLAMA_SERVER:?set LLAMA_SERVER to the llama-server binary}
OMP=/opt/rocm-6.4.0/lib/llvm/lib
GTL=$(ls -d /opt/cray/pe/mpich/*/gtl/lib 2>/dev/null | tail -1)
export LD_LIBRARY_PATH=/opt/rocm-6.4.0/lib:$OMP:$GTL:${LD_LIBRARY_PATH:-}
echo "=== $(date -Is) host=$(hostname) model=$GGUF omp=$OMP gtl=$GTL"
ldd $BIN | grep "not found"
PIDS=(); URLS=()
for g in 0 1 2 3; do
  PORT=$((8200 + g))
  ROCR_VISIBLE_DEVICES=$g $BIN -m "$GGUF" --host 0.0.0.0 --port $PORT -ngl 999 --jinja \
     --parallel $PAR --ctx-size $((PAR * CTX)) --no-webui "$@" > logs/final/tuo-$NAME-server$g.log 2>&1 &
  PIDS+=($!); URLS+=("\"http://$(hostname):$PORT/v1\"")
done
trap 'kill ${PIDS[@]} 2>/dev/null' EXIT
for i in $(seq 1 240); do
  ok=0; for g in 0 1 2 3; do curl -sf -o /dev/null http://localhost:$((8200 + g))/health && ok=$((ok + 1)); done
  [ $ok -eq 4 ] && break; sleep 5
done
echo "=== healthy servers: $ok $(date -Is)"; [ $ok -ge 1 ] || { tail -n 30 logs/final/tuo-$NAME-server0.log; exit 42; }
export HC2_ENDPOINTS=$REPO/results/endpoints_tuo
echo "{\"name\":\"$NAME\",\"model\":\"$GGUF\",\"url\":${URLS[0]},\"urls\":[$(IFS=,; echo "${URLS[*]}")],\"job\":\"${FLUX_JOB_ID:-}\"}" > $HC2_ENDPOINTS/$NAME.json
PY=/usr/tce/packages/python/python-3.12.2/bin/python3
W=$((PAR * 4))
ids() { $PY -c "import json;d=json.load(open('data/final_subsets.json'));print(','.join($1))"; }
run() {  # tier ids methods thinkflag
  $PY -m hc2.run --subject $NAME $4 --bundle data/gold/$1.json --qa data/qa/$1.json --split test --methods $3 --ids "$2" --workers $W
}
SB=$(ids "d['SB']")
VB=$(ids "d['V']['tierB']")
fresh() {  # methods thinkflag
  for FT in tierE tierF; do [ -f data/gold/$FT.json ] && $PY -m hc2.run --subject $NAME $2 --bundle data/gold/$FT.json --qa data/qa/$FT.json --split test --methods $1 --workers $W; done
}
# Phase 1a, reasoning off (or lowest): controls, transcript, transcript + labelers' list.
echo "=== phase1a off $(date -Is)"
run tierB "$SB" q_only,q_only_guess,transcript,transcript_oracle_para ""
fresh q_only,transcript,transcript_oracle ""
# Phase 1b, reasoning on, reasoning subset: transcript and transcript + labelers' list only (the controls spend
# thousands of reasoning tokens on an empty source and are not needed for feedback item 2).
echo "=== phase1b on $(date -Is)"
run tierB "$SB" transcript,transcript_oracle_para "--thinking"
# Phase 2, reasoning off: the model's own tracker and transcript + tracker list.
echo "=== phase2 off $(date -Is)"
run tierB "$SB" tracker_formal,hybrid ""
fresh tracker_formal,hybrid ""
# Phase 1c, reasoning on, fresh sets.
echo "=== phase1c on fresh $(date -Is)"
fresh transcript,transcript_oracle "--thinking"
# Phase 3, reasoning on, validation subset of MeetingBank large only (tracker calls with reasoning are slow).
echo "=== phase3 on $(date -Is)"
run tierB "$VB" tracker_formal,hybrid "--thinking"
echo "=== done $(date -Is)"
