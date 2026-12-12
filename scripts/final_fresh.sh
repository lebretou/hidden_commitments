#!/bin/bash
# Frontier readers on a fresh tier (E or F): all conversations. Verbatim gold list (no judge server to reword it).
# Usage: scripts/final_fresh.sh <subject> <workers> <tier> [methods]
cd "$(dirname "$0")/.."
S=$1; W=${2:-6}; T=${3:-tierE}; M=${4:-q_only,q_only_guess,transcript,transcript_oracle}
python3 -m hc2.run --subject $S --thinking --bundle data/gold/$T.json --qa data/qa/$T.json --split test --methods $M --workers $W
echo "=== done $(date -Is)"
