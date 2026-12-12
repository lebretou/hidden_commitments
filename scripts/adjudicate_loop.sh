#!/bin/bash
# Repeatedly adjudicate conversations whose two labels are both present, until all are done.
cd "$(dirname "$0")/.."
DATA="data/meetingbank_tierA.json data/ami_tierD.json data/meetingbank_tierB.json"
TOTAL=$(python3 -c "import json;print(sum(len(json.load(open(f))) for f in '$DATA'.split()))")
while true; do
  python3 -m hc2.adjudicate --data $DATA --tag final --workers 6 | grep -v SKIP
  N=$(ls annotations/adjudicated/final 2>/dev/null | wc -l)
  echo "=== adjudicated $N / $TOTAL $(date +%H:%M)"
  [ "$N" -ge "$TOTAL" ] && break
  sleep 300
done
