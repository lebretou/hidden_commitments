"""Inter-labeler agreement on commitment event logs (calibration and final reporting).

Compares two labelers' replayed states at the final turn and at shared checkpoints, using lexical
alignment (and judge alignment when available). Prints a summary plus per-conversation unmatched records
for qualitative calibration.

Usage: python -m hc2.agreement --a annotations_v2/claude/r1 --b annotations_v2/codex/r1 [--show]
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from .commitments import replay, state_as_json
from .metrics import align, cohen_kappa, compare_states, lexical_sim, summarize
from .qa import choose_checkpoints


def load(d):
    return {json.loads(p.read_text())['conversation_id']: json.loads(p.read_text()) for p in Path(d).glob('*.json')}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--a', required=True); ap.add_argument('--b', required=True)
    ap.add_argument('--show', action='store_true'); ap.add_argument('--out')
    a = ap.parse_args()
    A, B = load(a.a), load(a.b)
    ids = sorted(set(A) & set(B))
    finals, cps, st_a, st_b, op_a, op_b = [], [], [], [], Counter(), Counter()
    per = {}
    for cid in ids:
        sa, sb = A[cid]['final_state'], B[cid]['final_state']
        c = compare_states(sa, sb); finals.append(c)
        for i, j, _ in align(sa, sb):
            st_a.append(sa[i]['state']); st_b.append(sb[j]['state'])
        op_a.update(o['op'] for o in A[cid]['ops']); op_b.update(o['op'] for o in B[cid]['ops'])
        n = 1 + max([o['turn'] for o in A[cid]['ops'] + B[cid]['ops']] or [0])
        for t in sorted(set(choose_checkpoints(A[cid]['ops'], n)) | set(choose_checkpoints(B[cid]['ops'], n))):
            cps.append(compare_states(state_as_json(replay(A[cid]['ops'], t)), state_as_json(replay(B[cid]['ops'], t))))
        matched = align(sa, sb)
        per[cid] = {'a_only': [r for k, r in enumerate(sa) if k not in {i for i, _, _ in matched}],
                    'b_only': [r for k, r in enumerate(sb) if k not in {j for _, j, _ in matched}],
                    'pairs': [(sa[i], sb[j], s) for i, j, s in matched]}
    res = {'n_conversations': len(ids), 'final': summarize(finals), 'checkpoints': summarize(cps),
           'state_kappa_matched_final': cohen_kappa(st_a, st_b), 'ops_a': dict(op_a), 'ops_b': dict(op_b)}
    print(json.dumps(res, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=1))
    if a.show:
        for cid in ids:
            p = per[cid]
            print(f'\n=== {cid}: matched {len(p["pairs"])}, A-only {len(p["a_only"])}, B-only {len(p["b_only"])}')
            for g, h, s in p['pairs']:
                flag = '' if g['state'] == h['state'] else f'  STATE {g["state"]}≠{h["state"]}'
                print(f'  = [{s:.2f}] A:{g["debtor"]}: {g["consequent"]} | B:{h["debtor"]}: {h["consequent"]}{flag}')
            for r in p['a_only']:
                print(f'  A only: {r["state"]:11s} {r["debtor"]}: {r["consequent"]} (p={r["antecedent"]}, τ={r["deadline"]})')
            for r in p['b_only']:
                print(f'  B only: {r["state"]:11s} {r["debtor"]}: {r["consequent"]} (p={r["antecedent"]}, τ={r["deadline"]})')


if __name__ == '__main__':
    main()
