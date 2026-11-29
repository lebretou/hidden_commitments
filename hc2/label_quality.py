"""Label-quality report: Claude vs Codex, and each labeler vs the adjudicated gold (judge-aligned + lexical),
at the final turn, for the conversations of the given data files. For Tier D it also reports how many of AMI's
human-written <actions> sentences are covered by the gold records (judge decides coverage).

Usage: python -m hc2.label_quality --data data_v2/meetingbank_tierA.json data_v2/ami_tierD.json --out results_v2/label_quality_AD.json
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
from pathlib import Path

from . import llm
from .judge import compare_with_judge
from .metrics import cohen_kappa, compare_states, summarize, align

ANN = Path(__file__).resolve().parents[1] / 'annotations_v2'

COVER_SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['covered'],
                'properties': {'covered': {'type': 'array', 'items': {'type': 'boolean'}}}}


def load(lab, cid):
    f = ANN / lab / 'final' / f'{cid}.json'
    return json.loads(f.read_text()) if f.exists() else None


def pair(a, b, cid, tag):
    j = compare_with_judge(a['final_state'], b['final_state'], a['participants'], b['participants'], tag=f'lq:{tag}:{cid}')
    return j if j is not None else compare_states(a['final_state'], b['final_state'])


def coverage(conv, gold):
    acts = conv.get('human_actions') or []
    if not acts:
        return None
    recs = [f"{r['debtor']}: {r['consequent']} [{r['state']}]" for r in gold['final_state']]
    prompt = ('Human meeting notes list ACTION ITEMS. For each action item, say whether at least one of the RECORDS '
              'describes the same action by the same role (wording may differ). Return {"covered":[true/false,...]} '
              'with one boolean per action item, in order.\nACTION ITEMS:\n' + '\n'.join(f'{i + 1}. {a}' for i, a in enumerate(acts)) +
              '\nRECORDS:\n' + ('\n'.join(recs) or '(none)') + '\nRole names: PM=Project Manager, ID=Industrial Designer, '
              'UI=User Interface Designer, ME=Marketing Expert.')
    r = llm.chat('judge', [{'role': 'user', 'content': prompt}], max_tokens=200, json_schema=COVER_SCHEMA, tag=f'cover:{conv["id"]}')
    try:
        cov = llm.parse_json(r['text'])['covered'][:len(acts)]
    except Exception:
        return None
    return {'n': len(acts), 'covered': sum(bool(x) for x in cov)}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--data', nargs='+', required=True); ap.add_argument('--out')
    a = ap.parse_args()
    convs = [c for f in a.data for c in json.loads(Path(f).read_text())]
    rows = []
    def work(c):
        cl, cx, ad = load('claude', c['id']), load('codex', c['id']), load('adjudicated', c['id'])
        if not (cl and cx and ad):
            return None
        out = {'id': c['id'], 'claude_codex': pair(cl, cx, c['id'], 'cc'), 'claude_adj': pair(ad, cl, c['id'], 'ca'),
               'codex_adj': pair(ad, cx, c['id'], 'xa'), 'cover': coverage(c, ad) if c.get('human_actions') else None,
               'n_ops': {'claude': len(cl['ops']), 'codex': len(cx['ops']), 'adj': len(ad['ops'])}}
        sa, sb = cl['final_state'], cx['final_state']
        out['state_pairs'] = [(sa[i]['state'], sb[j]['state']) for i, j, _ in align(sa, sb)]
        return out
    with cf.ThreadPoolExecutor(12) as ex:
        rows = [r for r in ex.map(work, convs) if r]
    res = {'n_conversations': len(rows)}
    for k in ('claude_codex', 'claude_adj', 'codex_adj'):
        res[k] = summarize([r[k] for r in rows])
    sp = [p for r in rows for p in r['state_pairs']]
    res['state_kappa_claude_codex_lexmatched'] = cohen_kappa([x for x, _ in sp], [y for _, y in sp])
    cov = [r['cover'] for r in rows if r['cover']]
    if cov:
        res['ami_human_action_coverage'] = {'items': sum(c['n'] for c in cov), 'covered': sum(c['covered'] for c in cov),
                                            'rate': sum(c['covered'] for c in cov) / sum(c['n'] for c in cov)}
    res['ops_total'] = {k: sum(r['n_ops'][k] for r in rows) for k in ('claude', 'codex', 'adj')}
    print(json.dumps(res, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps({'summary': res, 'rows': rows}, indent=1))


if __name__ == '__main__':
    main()
