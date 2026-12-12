#!/bin/bash
# TUO: one of the paper's main models, converted to GGUF (bf16), reasoning off vs on on the MeetingBank-large part
# of the validated subset (31 conversations; D-069). Transcript and transcript + reworded labelers' list only.
# flux batch -N1 -q pdebug -t 1h --exclusive scripts/tuo_main_model.sh <name> <gguf> <parallel>
set -uo pipefail
NAME=$1; GGUF=$2; PAR=$3
REPO=${HC2_REPO:-$(cd "$(dirname "$0")/.." && pwd)}; cd $REPO
BIN=${LLAMA_SERVER:?set LLAMA_SERVER to the llama-server binary}
export LD_LIBRARY_PATH=/opt/rocm-6.4.0/lib:/opt/rocm-6.4.0/lib/llvm/lib:$(ls -d /opt/cray/pe/mpich/*/gtl/lib | tail -1):${LD_LIBRARY_PATH:-}
PIDS=(); URLS=()
for g in 0 1 2 3; do
  ROCR_VISIBLE_DEVICES=$g $BIN -m "$GGUF" --host 0.0.0.0 --port $((8400 + g)) -ngl 999 --jinja --parallel $PAR --ctx-size $((PAR * 56000)) --no-webui > logs/final/tuo-$NAME-server$g.log 2>&1 &
  PIDS+=($!); URLS+=("\"http://$(hostname):$((8400 + g))/v1\"")
done
trap 'kill ${PIDS[@]} 2>/dev/null' EXIT
for i in $(seq 1 300); do ok=0; for g in 0 1 2 3; do curl -sf -o /dev/null http://localhost:$((8400 + g))/health && ok=$((ok + 1)); done; [ $ok -eq 4 ] && break; sleep 5; done
echo "=== healthy $ok $(date -Is)"; [ $ok -ge 1 ] || { tail -n 20 logs/final/tuo-$NAME-server0.log; exit 42; }
export HC2_ENDPOINTS=$REPO/results/endpoints_tuo_$NAME; mkdir -p $HC2_ENDPOINTS
echo "{\"name\":\"$NAME\",\"model\":\"$GGUF\",\"url\":${URLS[0]},\"urls\":[$(IFS=,; echo "${URLS[*]}")],\"job\":\"${FLUX_JOB_ID:-}\"}" > $HC2_ENDPOINTS/$NAME.json
PY=/usr/tce/packages/python/python-3.12.2/bin/python3
VB=$($PY -c "import json;print(','.join(json.load(open('data/final_subsets.json'))['V']['tierB']))")
R="$PY -m hc2.run --subject $NAME --bundle data/gold/tierB.json --qa data/qa/tierB.json --split test --ids $VB --workers $((PAR * 4))"
echo "=== off $(date -Is)"; $R --methods q_only,transcript,transcript_oracle_para
echo "=== on $(date -Is)";  $R --methods transcript,transcript_oracle_para --thinking
echo "=== done $(date -Is)"
