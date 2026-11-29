#!/bin/bash
# Test-split ablations for one model, run sequentially (they write the same run files):
#   A = --methods render (wait for an existing A chain if one is running), then B = --methods trackers with BEST_RENDER.
# Usage: scripts_v2/abl_chain.sh <model> <best_render> [wait_for_log]
set -uo pipefail
cd "$(dirname "$0")/.."
M=$1; BEST=$2; WAIT=${3:-}
if [ -n "$WAIT" ]; then
  until grep -q "=== done" "$WAIT"; do sleep 60; done
else
  for T in tierA tierD tierC tierB; do echo "=== A $M $T $(date -Is)"
    python3 -m hc2.run --subject $M --bundle data_v2/gold/$T.json --qa data_v2/qa/$T.json --split test --methods render --workers 16; done
fi
for T in tierA tierD tierC tierB; do echo "=== B $M $T $(date -Is)"
  HC2_BEST_RENDER=$BEST python3 -m hc2.run --subject $M --bundle data_v2/gold/$T.json --qa data_v2/qa/$T.json --split test --methods trackers --workers 16; done
echo "=== done $(date -Is)"
