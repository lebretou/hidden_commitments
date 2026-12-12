#!/bin/bash
# Reproduce every run and score from the call cache without any GPU/endpoint (fails on any cache miss).
# Usage: scripts/replay_offline.sh <subject> <tier>
set -euo pipefail
cd "$(dirname "$0")/.."
TMP=$(mktemp -d); export HC2_OFFLINE=1
cp -r results/runs/$1/$2 $TMP/orig
rm -rf results/runs/$1/$2
python3 -m hc2.run --subject $1 --bundle data/gold/$2.json --qa data/qa/$2.json --split test --methods all --workers 8
python3 - "$TMP/orig" "results/runs/$1/$2" <<'PY'
import json, sys, pathlib
a, b = map(pathlib.Path, sys.argv[1:3]); bad = 0
for f in a.glob('*.json'):
    x, y = json.loads(f.read_text()), json.loads((b / f.name).read_text())
    if x['answers'] != y['answers'] or x['states'] != y['states']:
        bad += 1; print('MISMATCH', f.name)
print('replay identical' if not bad else f'{bad} mismatches')
PY
