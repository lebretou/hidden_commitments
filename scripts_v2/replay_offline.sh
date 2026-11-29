#!/bin/bash
# Reproduce every run and score from the call cache without any GPU/endpoint (fails on any cache miss).
# Usage: scripts_v2/replay_offline.sh <subject> <tier>
set -euo pipefail
cd "$(dirname "$0")/.."
TMP=$(mktemp -d); export HC2_OFFLINE=1
cp -r results_v2/runs/$1/$2 $TMP/orig
rm -rf results_v2/runs/$1/$2
python3 -m hc2.run --subject $1 --bundle data_v2/gold/$2.json --qa data_v2/qa/$2.json --split test --methods all --workers 8
python3 - "$TMP/orig" "results_v2/runs/$1/$2" <<'PY'
import json, sys, pathlib
a, b = map(pathlib.Path, sys.argv[1:3]); bad = 0
for f in a.glob('*.json'):
    x, y = json.loads(f.read_text()), json.loads((b / f.name).read_text())
    if x['answers'] != y['answers'] or x['states'] != y['states']:
        bad += 1; print('MISMATCH', f.name)
print('replay identical' if not bad else f'{bad} mismatches')
PY
