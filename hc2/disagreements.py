"""Mine Claude-vs-Codex label disagreements across all real conversations and classify a stratified sample
against the current guide (label-improvement round, guide v2.4 -> v2.5).

Disagreement items: records only one labeler created (judge-aligned at the final turn), and matched records whose
lifecycle state differs. A classifier (Claude Opus, headless) sees the guide, the item, and the cited utterances with
2 turns of context. It does not know which labeler produced which record (shown as "Annotator 1/2" in random order).
For each item it returns: whether the record is in scope under the guide, the error type, the guide rule involved
(or NOT_COVERED), and a proposed rule text when NOT_COVERED or AMBIGUOUS.

Usage: python -m hc2.disagreements --n 240 --out results_v2/disagreements_v24.json
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import hashlib
import json
import random
from collections import Counter
from pathlib import Path

from .annotate import GUIDE, call
from .judge import judge_match

REPO = Path(__file__).resolve().parents[1]
ANN = REPO / 'annotations_v2'
DATA = ['data_v2/meetingbank_tierA.json', 'data_v2/ami_tierD.json', 'data_v2/meetingbank_tierB.json']

SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['items'], 'properties': {'items': {
    'type': 'array', 'items': {'type': 'object', 'additionalProperties': False,
                               'required': ['item', 'in_scope', 'error_type', 'rule', 'explanation', 'proposed_rule'],
                               'properties': {
        'item': {'type': 'integer'},
        'in_scope': {'type': 'string', 'enum': ['yes', 'no', 'ambiguous']},
        'error_type': {'type': 'string', 'enum': ['missed_in_scope', 'included_out_of_scope', 'granularity_split_merge',
                                                   'wrong_op_or_state', 'attribution', 'duplicate', 'genuinely_ambiguous']},
        'rule': {'type': 'string'}, 'explanation': {'type': 'string'}, 'proposed_rule': {'type': ['string', 'null']}}}}}}

PROMPT = """You audit commitment annotations against the guide above. Each ITEM below is a disagreement between two
independent annotators on one conversation: either one annotator created a record the other did not, or both have
the record with different lifecycle states. For each item decide:
- in_scope: under the CURRENT guide, should this record exist (yes / no / ambiguous)? For state disagreements, answer
  for the record and explain which state is right.
- error_type: missed_in_scope (the annotator without it missed it), included_out_of_scope (the annotator with it
  should not have created it), granularity_split_merge (one annotator split or merged what the other did not),
  wrong_op_or_state, attribution (debtor/creditor), duplicate, genuinely_ambiguous.
- rule: the guide rule number that decides it (e.g. "rule 12"), or NOT_COVERED if the guide does not decide it.
- proposed_rule: when NOT_COVERED or genuinely ambiguous, one short rule that would make annotators agree; else null.
Return JSON {"items":[...]} with one entry per item, in order.

ITEMS:
"""


def ctx(conv, turns, k=2):
    lo = max(0, min(turns) - k); hi = min(len(conv['utterances']) - 1, max(turns) + k)
    return '\n'.join(f"[{u['turn']}] {u['speaker']}: {u['text'][:700]}" for u in conv['utterances'][lo:hi + 1])


def rec_turns(ann, rid):
    return sorted({o['turn'] for o in ann['ops'] if o['id'] == rid or o.get('replaces') == rid}) or [0]


def collect():
    convs = {c['id']: c for f in DATA for c in json.loads((REPO / f).read_text())}
    items = []
    for cid, conv in convs.items():
        A = json.loads((ANN / 'claude' / 'final' / f'{cid}.json').read_text())
        B = json.loads((ANN / 'codex' / 'final' / f'{cid}.json').read_text())
        sa, sb = A['final_state'], B['final_state']
        ms = judge_match(sa, sb, A['participants'], B['participants'], tag=f'lq:cc:{cid}') if sa and sb else []
        ms = ms or []
        ma = {i for i, _, _ in ms}; mb = {j for _, j, _ in ms}
        for i, r in enumerate(sa):
            if i not in ma:
                items.append({'kind': 'only_claude', 'conv': cid, 'rec': r, 'turns': rec_turns(A, r['id'])})
        for j, r in enumerate(sb):
            if j not in mb:
                items.append({'kind': 'only_codex', 'conv': cid, 'rec': r, 'turns': rec_turns(B, r['id'])})
        for i, j, _ in ms:
            if sa[i]['state'] != sb[j]['state']:
                items.append({'kind': 'state', 'conv': cid, 'rec': sa[i], 'rec2': sb[j],
                              'turns': sorted(set(rec_turns(A, sa[i]['id']) + rec_turns(B, sb[j]['id'])))})
    return convs, items


def fmt_rec(r):
    return json.dumps({k: r.get(k) for k in ('debtor', 'creditor', 'antecedent', 'consequent', 'deadline', 'state')}, ensure_ascii=False)


def describe(n, it, conv, rng):
    if it['kind'] == 'state':
        a, b = (it['rec'], it['rec2']) if rng.random() < 0.5 else (it['rec2'], it['rec'])
        head = f"ITEM {n} (state disagreement): Annotator 1 record {fmt_rec(a)}; Annotator 2 record {fmt_rec(b)}"
    else:
        who = rng.choice(['Annotator 1', 'Annotator 2'])
        head = f"ITEM {n} ({who} created this record, the other did not): {fmt_rec(it['rec'])}"
    return head + '\nCONTEXT:\n' + ctx(conv, it['turns'][:3] + it['turns'][-1:]) + '\n'


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--n', type=int, default=240); ap.add_argument('--out', required=True)
    ap.add_argument('--batch', type=int, default=12); ap.add_argument('--workers', type=int, default=6)
    a = ap.parse_args()
    convs, items = collect()
    cnt = Counter(i['kind'] for i in items)
    print('disagreements', len(items), dict(cnt), flush=True)
    rng = random.Random(848)
    per = a.n // 3
    sample = []
    for k in ('only_claude', 'only_codex', 'state'):
        pool = [i for i in items if i['kind'] == k]; rng.shuffle(pool); sample += pool[:per]
    guide = Path(GUIDE).read_text()
    batches = [sample[i:i + a.batch] for i in range(0, len(sample), a.batch)]

    def run(batch):
        rr = random.Random(int(hashlib.sha256(json.dumps([b['conv'] for b in batch]).encode()).hexdigest(), 16))
        text = guide + '\n\n---\n\n' + PROMPT + '\n'.join(describe(n, it, convs[it['conv']], rr) for n, it in enumerate(batch))
        from .annotate import call_claude
        import subprocess, tempfile
        cmd = ['claude', '-p', '--model', 'claude-opus-5-5', '--tools', '', '--output-format', 'json', '--json-schema',
               json.dumps(SCHEMA), '--no-session-persistence', '--strict-mcp-config', '--setting-sources', '']
        for _ in range(3):
            with tempfile.TemporaryDirectory() as d:
                p = subprocess.run(cmd, input=text, capture_output=True, text=True, timeout=1800, cwd=d)
            try:
                meta = json.loads(p.stdout); out = meta.get('structured_output') or json.loads(meta['result'])
                if len(out['items']) == len(batch):
                    return out['items']
            except Exception:
                pass
        return [None] * len(batch)

    with cf.ThreadPoolExecutor(a.workers) as ex:
        results = list(ex.map(run, batches))
    rows = []
    for batch, res in zip(batches, results):
        for it, r in zip(batch, res):
            rows.append({'kind': it['kind'], 'conv': it['conv'], 'record': it['rec'], 'record2': it.get('rec2'), 'verdict': r})
    ok = [r for r in rows if r['verdict']]
    summary = {'n_disagreements': len(items), 'by_kind': dict(cnt), 'sampled': len(rows), 'classified': len(ok)}
    for k in ('only_claude', 'only_codex', 'state'):
        sub = [r for r in ok if r['kind'] == k]
        summary[k] = {'in_scope': dict(Counter(r['verdict']['in_scope'] for r in sub)),
                      'error_type': dict(Counter(r['verdict']['error_type'] for r in sub)),
                      'rule': dict(Counter(r['verdict']['rule'] for r in sub).most_common(10))}
    summary['not_covered_or_ambiguous'] = sum(r['verdict']['rule'].upper().startswith('NOT_COVERED') or r['verdict']['in_scope'] == 'ambiguous' for r in ok)
    Path(a.out).write_text(json.dumps({'summary': summary, 'rows': rows}, ensure_ascii=False, indent=1))
    print(json.dumps(summary, indent=1))


if __name__ == '__main__':
    main()
