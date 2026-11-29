"""Score runs: QA accuracy (with cluster-bootstrap CIs and paired McNemar tests), extraction metrics against
gold state at each checkpoint (lexical and judge alignment), and token cost per method.

  python -m hc2.score --run results_v2/runs/qwen38/tierA --qa data_v2/qa/tierA.json --bundle data_v2/gold/tierA.json \
      [--judge] --out results_v2/scores/qwen38_tierA.json
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
from collections import defaultdict
from pathlib import Path

from .commitments import replay, state_as_json
from .metrics import cluster_bootstrap, compare_states, mcnemar_exact, summarize

REPO = Path(__file__).resolve().parents[1]
CALLS = REPO / 'results_v2' / 'calls'
STRUCTURED = ['legacy_ledger', 'oneshot_formal', 'tracker_formal', 'tracker_novalid', 'tracker_drop', 'tracker_dropS', 'tracker_recall']


def call_usage(subject, keys):
    tot = {'prompt': 0, 'completion': 0, 'seconds': 0.0, 'calls': 0}
    for k in keys:
        f = CALLS / subject / f'{k}.json'
        if f.exists():
            r = json.loads(f.read_text()); u = r.get('usage') or {}
            tot['prompt'] += u.get('prompt_tokens') or 0; tot['completion'] += u.get('completion_tokens') or 0
            tot['seconds'] += r.get('seconds') or 0; tot['calls'] += 1
    return tot


def score(run_dir, qa_path, bundle_path, use_judge=False, extra_group=None, split='test'):
    qa = json.loads(Path(qa_path).read_text()); bundle = {c['id']: c for c in json.loads(Path(bundle_path).read_text())}
    runs = {json.loads(f.read_text())['conversation_id']: json.loads(f.read_text()) for f in Path(run_dir).glob('*.json')}
    runs = {k: v for k, v in runs.items() if split == 'all' or bundle[k]['split'] == split}  # dev and test share a directory
    subject = next(iter(runs.values()))['subject'] if runs else None
    qs = [q for q in qa if q['conversation_id'] in runs]
    methods = sorted({m for r in runs.values() for m in r['answers']})
    rows = []
    for q in qs:
        r = runs[q['conversation_id']]; conv = bundle[q['conversation_id']]
        for m in methods:
            if q['id'] not in r['answers'].get(m, {}):
                continue  # e.g., reference_summary only at final checkpoint
            pred = r['answers'][m][q['id']]
            rows.append({'qid': q['id'], 'conv': q['conversation_id'], 'method': m, 'type': q['type'],
                         'correct': pred == q['answer'], 'chance': 1 / q['n_options'],
                         'level': conv.get('level'), 'tier': conv.get('tier'), 'selection': conv.get('selection'),
                         'final': q['checkpoint'] == len(conv['utterances']) - 1})
    def acc(items):
        return sum(x['correct'] for x in items) / len(items) if items else float('nan')
    out = {'subject': subject, 'n_conversations': len(runs), 'n_questions': len(qs), 'qa': {}, 'qa_by_type': {},
           'qa_by_level': {}, 'qa_by_selection': {}, 'qa_final_only': {}, 'paired': {}, 'extraction': {}, 'cost': {}}
    by_m = defaultdict(list)
    for x in rows:
        by_m[x['method']].append(x)
    for m, items in by_m.items():
        groups = defaultdict(list)
        for x in items:
            groups[x['conv']].append(x)
        p, lo, hi = cluster_bootstrap(groups, acc)
        out['qa'][m] = {'acc': p, 'ci95': [lo, hi], 'n': len(items), 'chance': sum(x['chance'] for x in items) / len(items)}
        for key, field in (('qa_by_type', 'type'), ('qa_by_level', 'level'), ('qa_by_selection', 'selection')):
            g = defaultdict(list)
            for x in items:
                g[x[field]].append(x)
            out[key][m] = {k: {'acc': acc(v), 'n': len(v)} for k, v in g.items() if k is not None}
        fin = [x for x in items if x['final']]
        out['qa_final_only'][m] = {'acc': acc(fin), 'n': len(fin)}
    # paired comparisons on questions answered by both
    ref_methods = [m for m in ('tracker_formal', 'transcript') if m in by_m]
    idx = {(x['qid'], x['method']): x['correct'] for x in rows}
    for ref in ref_methods:
        for m in methods:
            if m == ref:
                continue
            common = [x['qid'] for x in by_m[ref] if (x['qid'], m) in idx]
            b = sum(idx[(q, ref)] and not idx[(q, m)] for q in common); c = sum(idx[(q, m)] and not idx[(q, ref)] for q in common)
            out['paired'][f'{ref}_vs_{m}'] = {'n': len(common), 'ref_only_correct': b, 'other_only_correct': c,
                                              'p_mcnemar': mcnemar_exact(b, c)}
    # extraction
    def extraction_for(m, judge):
        counts = []
        jobs = []
        for cid, r in runs.items():
            st = r['states'].get(m)
            if not st:
                continue
            g_ops = bundle[cid]['gold']['ops']
            for t in r['checkpoints']:
                gold = state_as_json(replay(g_ops, t)); pred = st.get(str(t), [])
                jobs.append((cid, t, gold, pred, bundle[cid]['gold']['participants'], r.get('tracker_participants', [])))
        if judge:
            from .judge import compare_with_judge
            with cf.ThreadPoolExecutor(16) as ex:
                res = list(ex.map(lambda j: compare_with_judge(j[2], j[3], j[4], j[5], tag=f'{j[0]}:{m}:{j[1]}'), jobs))
            counts = [c if c is not None else compare_states(j[2], j[3]) for c, j in zip(res, jobs)]
        else:
            counts = [compare_states(j[2], j[3]) for j in jobs]
        return summarize(counts) if counts else None
    for m in STRUCTURED:
        if any(m in r['states'] for r in runs.values()):
            out['extraction'][m] = {'lexical': extraction_for(m, False)}
            if use_judge:
                out['extraction'][m]['judge'] = extraction_for(m, True)
    # cost
    for m in methods:
        tot = {'prompt': 0, 'completion': 0, 'seconds': 0.0, 'calls': 0}
        for r in runs.values():
            u = call_usage(subject, r['source_calls'].get(m, []))
            for k in tot:
                tot[k] += u[k]
        n = max(1, len(runs))
        out['cost'][m] = {k: v / n for k, v in tot.items()} | {'per': 'conversation'}
    return out


def table(s):
    lines = ['| method | QA acc | 95% CI | n | chance | F1 (lex) | state acc | tokens/conv |', '|---|---|---|---|---|---|---|---|']
    for m, v in sorted(s['qa'].items(), key=lambda kv: -kv[1]['acc']):
        ex = (s['extraction'].get(m) or {}).get('judge') or (s['extraction'].get(m) or {}).get('lexical') or {}
        c = s['cost'].get(m, {})
        lines.append(f"| {m} | {v['acc']:.3f} | [{v['ci95'][0]:.3f}, {v['ci95'][1]:.3f}] | {v['n']} | {v['chance']:.2f} | "
                     f"{ex.get('f1', float('nan')):.3f} | {ex.get('state_acc') or float('nan'):.3f} | {c.get('prompt', 0) + c.get('completion', 0):,.0f} |")
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', required=True); ap.add_argument('--qa', required=True); ap.add_argument('--bundle', required=True)
    ap.add_argument('--judge', action='store_true'); ap.add_argument('--out'); ap.add_argument('--split', default='test')
    a = ap.parse_args()
    s = score(a.run, a.qa, a.bundle, a.judge, split=a.split)
    print(table(s))
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(s, indent=1))


if __name__ == '__main__':
    main()
