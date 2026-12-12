#!/bin/bash
# Keep one TUO debug-queue job per model going until its log prints "=== done" (jobs are capped at 1 h; all calls are cached).
# Usage: scripts/tuo_resubmit.sh <name> <gguf> <parallel> <max_resubmits>
N=$1; G=$2; P=$3; MAX=${4:-3}; CTX=${5:-56000}
R=${HC2_REPO:-$(cd "$(dirname "$0")/.." && pwd)}
for i in $(seq 1 $MAX); do
  while timeout 60 ssh -o BatchMode=yes tuolumne "flux jobs -no '{name} {queue}' | grep -q 'hc2-$N.* pdebug\|hc2-${N:0:6}.*dbg pdebug'" 2>/dev/null; do sleep 45; done
  grep -q "=== done" $R/logs/final/tuo-${N}dbg-*.out 2>/dev/null && break
  timeout 60 ssh -o BatchMode=yes tuolumne "cd $R && flux batch -N1 -q pdebug -t 1h --exclusive --job-name hc2-$N-dbg --output 'logs/final/tuo-${N}dbg-{{id}}.out' scripts/tuo_reasoning.sh $N $G $P $CTX"
  sleep 60
done
