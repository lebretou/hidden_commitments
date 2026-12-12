#!/bin/bash
# Follow-on frontier runs (D-063): base conditions on the whole reasoning subset SB, then the model's own tracker.
cd "$(dirname "$0")/.."
S=$1; W=${2:-6}
while pgrep -f "final_frontier.sh $S" > /dev/null; do sleep 20; done
SB=$(python3 -c "import json;print(','.join(json.load(open('data/final_subsets.json'))['SB']))")
VB=$(python3 -c "import json;print(','.join(json.load(open('data/final_subsets.json'))['V']['tierB']))")
R="python3 -m hc2.run --subject $S --thinking --bundle data/gold/tierB.json --qa data/qa/tierB.json --split test --workers $W"
$R --methods q_only,transcript,transcript_oracle_para --ids $SB
[ "${3:-}" = tracker ] && $R --methods q_only,transcript,transcript_oracle_para,tracker_formal,hybrid --ids $SB
echo "=== done $(date -Is)"
