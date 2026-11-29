#!/bin/bash
# Verify rendered synthetic conversations as they appear, until all 360 are verified.
cd "$(dirname "$0")/.."
while true; do
  python3 -m hc2.verify_synth --dir data_v2/synthetic --out data_v2/synthetic_verification.json --workers 8 --labeler claude | grep -v "^VERIFY"
  N=$(python3 -c "import json;print(len(json.load(open('data_v2/synthetic_verification.json'))))" 2>/dev/null || echo 0)
  R=$(ls data_v2/synthetic | wc -l)
  echo "=== verified $N rendered $R $(date +%H:%M)"
  [ "$N" -ge 360 ] && break
  [ "$N" -ge "$R" ] && sleep 120
done
