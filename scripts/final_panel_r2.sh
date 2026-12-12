#!/bin/bash
# Panel discussion round (D-064): runs after every round-1 process has ended.
cd "$(dirname "$0")/.."
T=${1:-tierB,tierA,tierD,tierE}
while pgrep -f "hc2.panel --round 1" > /dev/null; do sleep 15; done
for an in gpt6sol gpt6luna; do python3 -m hc2.panel --round 2 --tiers $T --annotators $an --workers 8 > logs/final/panel_r2_$an.log 2>&1 & done
for an in opus55 sonnet55; do python3 -m hc2.panel --round 2 --tiers $T --annotators $an --workers 4 > logs/final/panel_r2_$an.log 2>&1 & done
wait; echo "=== done $(date -Is)"
