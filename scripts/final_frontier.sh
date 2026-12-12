#!/bin/bash
# Frontier readers with full reasoning on the validation subset V (data/final_subsets.json; D-063).
# Usage: scripts/final_frontier.sh <subject> <workers> [methods]
cd "$(dirname "$0")/.."
S=$1; W=${2:-6}; M=${3:-q_only,transcript,transcript_oracle_para}
for T in tierB tierA tierD; do
  IDS=$(python3 -c "import json;print(','.join(json.load(open('data/final_subsets.json'))['V']['$T']))")
  python3 -m hc2.run --subject $S --thinking --bundle data/gold/$T.json --qa data/qa/$T.json --split test --methods $M --ids $IDS --workers $W
done
echo "=== done $(date -Is)"
