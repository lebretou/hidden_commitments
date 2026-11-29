"""Score the hypothetical-premise slice (hc2/qa_hypo.py, hc2/run_hypo.py).

  python3 -m hc2.score_hypo --split test            # all models x tiers found under results_v2/runs_hypo/

Per (model, tier) the overall numbers come from hc2.score.score (cluster bootstrap over conversations, exact
McNemar on paired questions), unchanged. Added here: accuracy by premise kind (holds / fails / control) and by
gold option, a pooled row over tiers (bootstrap over conversations of all tiers), and the premise-wording
baseline: the best accuracy reachable from the premise polarity alone ("has happened" vs "will not happen"),
i.e. the majority gold option per polarity on the same items. q_only should not exceed it.
Writes results_v2/scores_hypo/<model>_<tier>_<split>.json and results_v2/scores_hypo/summary_<split>.json.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from .metrics import cluster_bootstrap, mcnemar_exact
from .score import score

REPO = Path(__file__).resolve().parents[1]
RUNS = REPO / 'results_v2' / 'runs_hypo'
OUT = REPO / 'results_v2' / 'scores_hypo'
PAIRS = [('transcript', 'hybrid'), ('transcript', 'tracker_formal'), ('transcript', 'q_only'), ('tracker_formal', 'hybrid')]


def rows_for(run_dir: Path, qa: list, bundle: dict, split: str) -> list:
    runs = {}
    for f in run_dir.glob('*.json'):
        r = json.loads(f.read_text())
        if split == 'all' or bundle[r['conversation_id']]['split'] == split:
            runs[r['conversation_id']] = r
    rows = []
    for q in qa:
        r = runs.get(q['conversation_id'])
        if not r:
            continue
        for m, ans in r['answers'].items():
            if q['id'] in ans:
                rows.append({'qid': q['id'], 'conv': q['conversation_id'], 'method': m, 'correct': ans[q['id']] == q['answer'],
                             'kind': q['premise_kind'], 'polarity': q['premise_polarity'],
                             'gold_text': q['options'][q['answer']], 'n_options': q['n_options']})
    return rows


def acc(items):
    return sum(x['correct'] for x in items) / len(items) if items else float('nan')


def summarize_rows(rows: list) -> dict:
    out = {'qa': {}, 'by_kind': {}, 'by_gold': {}, 'paired': {}}
    by_m = defaultdict(list)
    for x in rows:
        by_m[x['method']].append(x)
    for m, items in by_m.items():
        g = defaultdict(list)
        for x in items:
            g[x['conv']].append(x)
        p, lo, hi = cluster_bootstrap(g, acc)
        out['qa'][m] = {'acc': p, 'ci95': [lo, hi], 'n': len(items), 'n_conv': len(g)}
        for key, fld in (('by_kind', 'kind'), ('by_gold', 'gold_text')):
            gg = defaultdict(list)
            for x in items:
                gg[x[fld]].append(x)
            out[key][m] = {}
            for k, v in gg.items():
                cg = defaultdict(list)
                for x in v:
                    cg[x['conv']].append(x)
                pk, lk, hk = cluster_bootstrap(cg, acc)
                out[key][m][k] = {'acc': pk, 'ci95': [lk, hk], 'n': len(v)}
    idx = {(x['qid'], x['method']): x['correct'] for x in rows}
    for ref, m in PAIRS:
        if ref in by_m and m in by_m:
            common = [x['qid'] for x in by_m[ref] if (x['qid'], m) in idx]
            b = sum(idx[(q, ref)] and not idx[(q, m)] for q in common); c = sum(idx[(q, m)] and not idx[(q, ref)] for q in common)
            out['paired'][f'{ref}_vs_{m}'] = {'n': len(common), 'ref_only_correct': b, 'other_only_correct': c,
                                              'delta': (c - b) / len(common) if common else None, 'p_mcnemar': mcnemar_exact(b, c)}
    # premise-wording baseline on the items of any one method (all methods answer the same items)
    any_m = next(iter(by_m.values()), [])
    maj = {}
    for pol in ('holds', 'fails'):
        c = Counter(x['gold_text'] for x in any_m if x['polarity'] == pol)
        maj[pol] = c.most_common(1)[0] if c else (None, 0)
    out['wording_baseline'] = {'acc': sum(v[1] for v in maj.values()) / len(any_m) if any_m else None,
                               'majority_option': {k: v[0] for k, v in maj.items()}, 'chance_by_position': 0.25,
                               'gold_option_counts': dict(Counter(x['gold_text'] for x in any_m)),
                               'kind_counts': dict(Counter(x['kind'] for x in any_m))}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--split', default='test'); ap.add_argument('--models', default='gemma4moe,qwen38,muse30')
    ap.add_argument('--tiers', default='tierA,tierB,tierC,tierD')
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    summary = {}
    for model in a.models.split(','):
        pooled = []
        for tier in a.tiers.split(','):
            run_dir = RUNS / model / tier
            if not run_dir.exists() or not any(run_dir.glob('*.json')):
                continue
            qa_path = REPO / 'data_v2' / 'qa_hypo' / f'{tier}.json'; bundle_path = REPO / 'data_v2' / 'gold' / f'{tier}.json'
            qa = json.loads(qa_path.read_text()); bundle = {c['id']: c for c in json.loads(bundle_path.read_text())}
            base = score(run_dir, qa_path, bundle_path, use_judge=False, split=a.split)   # hc2/score.py, unchanged
            rows = rows_for(run_dir, qa, bundle, a.split); pooled += rows
            s = {'model': model, 'tier': tier, 'split': a.split, 'score_py': base, **summarize_rows(rows)}
            (OUT / f'{model}_{tier}_{a.split}.json').write_text(json.dumps(s, indent=1))
            summary[f'{model}/{tier}'] = {k: s[k] for k in ('qa', 'by_kind', 'paired', 'wording_baseline')}
        if pooled:
            s = summarize_rows(pooled)
            summary[f'{model}/pooled'] = {k: s[k] for k in ('qa', 'by_kind', 'paired', 'wording_baseline')}
    (OUT / f'summary_{a.split}.json').write_text(json.dumps(summary, indent=1))
    for k, v in summary.items():
        wb = v['wording_baseline']['acc']
        print(f"\n## {k}   (wording baseline {wb:.3f}, chance 0.25)")
        print('| method | acc | 95% CI | n | holds | fails | control |')
        print('|---|---|---|---|---|---|---|')
        for m in ('q_only', 'transcript', 'tracker_formal', 'hybrid'):
            if m in v['qa']:
                q = v['qa'][m]; bk = v['by_kind'][m]
                f = lambda kk: f"{bk[kk]['acc']:.3f} (n={bk[kk]['n']})" if kk in bk else '-'
                print(f"| {m} | {q['acc']:.3f} | [{q['ci95'][0]:.3f}, {q['ci95'][1]:.3f}] | {q['n']} | {f('holds')} | {f('fails')} | {f('control')} |")
        for name, p in v['paired'].items():
            print(f"  {name}: n={p['n']} ref_only={p['ref_only_correct']} other_only={p['other_only_correct']} "
                  f"delta={p['delta']:+.3f} p={p['p_mcnemar']:.3g}")


if __name__ == '__main__':
    main()
