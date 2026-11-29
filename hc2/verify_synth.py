"""Round-trip verification of Tier C: an independent labeler (Codex) annotates each rendered synthetic
conversation blind, and its replayed states are compared with the script gold.

Acceptance (fixed before looking at results): at the final turn and at every gold checkpoint,
gold-record recall >= 0.9, lifecycle-state accuracy on matched records >= 0.9, and precision >= 0.75.
Precision is looser because lure turns may legitimately read as weak offers. Matching uses the open-model
judge (hc2.judge), with lexical matching as fallback.

Usage: python -m hc2.verify_synth --dir data_v2/synthetic --out data_v2/synthetic_verification.json --workers 4
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
from pathlib import Path

from .annotate import annotate_one, GUIDE
from .commitments import replay, state_as_json
from .metrics import compare_states, summarize
from .judge import compare_with_judge
from .qa import choose_checkpoints, chunk_ends

TH = {'recall': 0.9, 'state_acc': 0.9, 'precision': 0.75}


def verify(conv, guide, labeler='codex'):
    tag = 'synthverify' if labeler == 'codex' else f'synthverify_{labeler}'
    ann = annotate_one({'id': conv['id'], 'utterances': conv['utterances']}, labeler, tag, guide)
    gold = conv['gold']['ops']; pred = ann['ops']
    cps = choose_checkpoints(gold, len(conv['utterances']), allowed=chunk_ends(conv['utterances']))
    rows = []
    for t in cps:
        G, Pr = state_as_json(replay(gold, t)), state_as_json(replay(pred, t))
        c = compare_with_judge(G, Pr, conv['gold']['participants'], ann['participants'], tag=f"verify:{conv['id']}:{t}")
        s = summarize([c if c is not None else compare_states(G, Pr)])
        rows.append({'t': t, **{k: s[k] for k in ('gold', 'pred', 'matched', 'precision', 'recall', 'state_acc')}})
    ok = all((r['gold'] == 0 or (r['recall'] >= TH['recall'] and (r['state_acc'] or 0) >= TH['state_acc']))
             and (r['pred'] == 0 or r['precision'] >= TH['precision']) for r in rows)
    return {'accept': ok, 'level': conv['level'], 'checkpoints': rows, 'verifier': labeler}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--labeler', default='codex', choices=['codex', 'claude'])
    a = ap.parse_args()
    guide = Path(GUIDE).read_text()
    convs = [json.loads(f.read_text()) for f in sorted(Path(a.dir).glob('*.json'))]
    convs = [c for c in convs if 'error' not in c and not c['gold']['validator_errors']]
    out = json.loads(Path(a.out).read_text()) if Path(a.out).exists() else {}
    todo = [c for c in convs if c['id'] not in out]
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for c, r in zip(todo, ex.map(lambda c: verify(c, guide, a.labeler), todo)):
            out[c['id']] = r
            Path(a.out).write_text(json.dumps(out, indent=1))
            print('VERIFY', c['id'], c['level'], r['accept'], flush=True)
    by = {}
    for v in out.values():
        by.setdefault(v['level'], []).append(v['accept'])
    print({k: f'{sum(v)}/{len(v)}' for k, v in by.items()})


if __name__ == '__main__':
    main()
