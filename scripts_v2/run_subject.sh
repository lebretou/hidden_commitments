#!/bin/bash
# Run all methods for one subject over every gold tier (test split), then score with the judge.
# Usage: scripts_v2/run_subject.sh <subject> [--thinking] [tiers...]
set -uo pipefail
cd "$(dirname "$0")/.."
SUBJ=$1; shift
THINK=""; [ "${1:-}" = "--thinking" ] && { THINK="--thinking"; shift; }
TIERS=${@:-tierA tierD tierC tierB}
SUF=$([ -n "$THINK" ] && echo _think || echo "")
for T in $TIERS; do
  echo "=== $SUBJ$SUF $T $(date -Is)"
  python3 -m hc2.run --subject $SUBJ $THINK --bundle data_v2/gold/$T.json --qa data_v2/qa/$T.json --split test --methods all --workers ${WORKERS:-24}
  python3 -m hc2.score --run results_v2/runs/$SUBJ$SUF/$T --qa data_v2/qa/$T.json --bundle data_v2/gold/$T.json --judge \
      --out results_v2/scores/${SUBJ}${SUF}_$T.json
done
echo "=== done $(date -Is)"
