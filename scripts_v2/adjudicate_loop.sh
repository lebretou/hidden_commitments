#!/bin/bash
# Repeatedly adjudicate conversations whose two labels are both present, until all are done.
cd "$(dirname "$0")/.."
DATA="data_v2/meetingbank_tierA.json data_v2/ami_tierD.json data_v2/meetingbank_tierB.json"
TOTAL=$(python3 -c "import json;print(sum(len(json.load(open(f))) for f in '$DATA'.split()))")
while true; do
  python3 -m hc2.adjudicate --data $DATA --tag final --workers 6 | grep -v SKIP
  N=$(ls annotations_v2/adjudicated/final 2>/dev/null | wc -l)
  echo "=== adjudicated $N / $TOTAL $(date +%H:%M)"
  [ "$N" -ge "$TOTAL" ] && break
  sleep 300
done
