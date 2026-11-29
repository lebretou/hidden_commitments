"""Read-only slice analysis over existing run files (D-050).

1. Question-type mix per tier (test split).
2. "Changed-plan" slice: questions about a record that was revised, cancelled, released, declined, delegated or
   expired at or before the checkpoint. Accuracy per method with cluster-bootstrap CIs, plus paired McNemar tests
   of each method against the transcript on that slice.

  python3 -m hc2.slices --out results_v2/slices_test.json
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from .metrics import cluster_bootstrap, mcnemar_exact

REPO = Path(__file__).resolve().parents[1]
CHANGE_OPS = {'REVISE', 'CANCEL', 'RELEASE', 'DECLINE', 'DELEGATE', 'EXPIRE', 'VIOLATE'}
MODELS = ['qwen38', 'muse30', 'gemma4moe']
TIERS = ['tierA', 'tierB', 'tierC', 'tierD']


def changed(q, conv):
    rid = q.get('record_id')
    return any(o['op'] in CHANGE_OPS and o['turn'] <= q['checkpoint'] and (o['id'] == rid or o.get('replaces') == rid)
               for o in conv['gold']['ops'])


def acc(items):
    return sum(items) / len(items) if items else float('nan')


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--out', default='results_v2/slices_test.json')
    a = ap.parse_args()
    out = {'mix': {}, 'changed': {}}
    for t in TIERS:
        bundle = {c['id']: c for c in json.loads((REPO / 'data_v2' / 'gold' / f'{t}.json').read_text())}
        qa = [q for q in json.loads((REPO / 'data_v2' / 'qa' / f'{t}.json').read_text()) if bundle[q['conversation_id']]['split'] == 'test']
        flag = {q['id']: changed(q, bundle[q['conversation_id']]) for q in qa}
        mix = Counter(q['type'] for q in qa)
        out['mix'][t] = {'n': len(qa), 'types': dict(mix), 'n_changed': sum(flag.values())}
        for m in MODELS:
            runs = [json.loads(f.read_text()) for f in (REPO / 'results_v2' / 'runs' / m / t).glob('*.json')]
            runs = {r['conversation_id']: r for r in runs if r['conversation_id'] in bundle and bundle[r['conversation_id']]['split'] == 'test'}
            res = {}
            sub = [q for q in qa if flag[q['id']] and q['conversation_id'] in runs]
            methods = sorted({k for r in runs.values() for k in r['answers']}, key=lambda k: (k != 'transcript', k))  # transcript first: paired tests need it
            corr = {}
            for meth in methods:
                g = defaultdict(list)
                for q in sub:
                    ans = runs[q['conversation_id']]['answers'].get(meth, {})
                    if q['id'] in ans:
                        ok = ans[q['id']] == q['answer']; g[q['conversation_id']].append(ok); corr[(meth, q['id'])] = ok
                if not g:
                    continue
                p, lo, hi = cluster_bootstrap(g, acc)
                res[meth] = {'acc': p, 'ci95': [lo, hi], 'n': sum(len(v) for v in g.values())}
                if meth != 'transcript':
                    common = [q['id'] for q in sub if (meth, q['id']) in corr and ('transcript', q['id']) in corr]
                    b = sum(corr[(meth, i)] and not corr[('transcript', i)] for i in common)
                    c = sum(corr[('transcript', i)] and not corr[(meth, i)] for i in common)
                    res[meth]['vs_transcript'] = {'n': len(common), 'method_only': b, 'transcript_only': c,
                                                  'p_mcnemar': mcnemar_exact(b, c) if common else None}
            out['changed'][f'{m}_{t}'] = res
    Path(a.out).write_text(json.dumps(out, indent=1))
    for t, v in out['mix'].items():
        print(t, v)
    for k, res in out['changed'].items():
        keep = [m for m in ('transcript', 'hybrid', 'hyb_framed_tracker', 'tracker_formal', 'transcript_oracle_para') if m in res]
        print(k, ' | '.join(f"{m} {res[m]['acc']:.3f} (n={res[m]['n']})" for m in keep))


if __name__ == '__main__':
    main()
