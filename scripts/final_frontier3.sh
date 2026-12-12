#!/bin/bash
# Questions-only control without the abstain instruction (D-065) for the frontier readers, on the validation subset.
cd "$(dirname "$0")/.."
S=$1; W=${2:-6}
while pgrep -f "final_frontier2?.sh $S" > /dev/null; do sleep 20; done
scripts/final_frontier.sh $S $W q_only_guess
