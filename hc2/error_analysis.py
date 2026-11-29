"""Why does the tracker lose to the transcript? For each question the transcript answers correctly and the tracker
does not, classify the cause using judge alignment of gold vs tracker state at that checkpoint:
  missing      - the probed gold record has no match in the tracker state (recall)
  wrong_state  - matched, lifecycle state differs
  wrong_field  - matched, the probed field (debtor/deadline/antecedent) differs
  matched_ok   - matched and fields agree, but the QA answer is still wrong (reading error)
  probe        - negative probe (record absent from gold at t), and the tracker answered as if it existed
Usage: python -m hc2.error_analysis --subject qwen38 --tier tierA
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from .commitments import replay, state_as_json
from .judge import judge_match

REPO = Path(__file__).resolve().parents[1]
FIELD = {'owner': 'debtor', 'deadline': 'deadline', 'condition': 'antecedent', 'revision': 'deadline'}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--subject', required=True); ap.add_argument('--tier', required=True)
    ap.add_argument('--method', default='tracker_formal'); ap.add_argument('--ref', default='transcript')
    a = ap.parse_args()
    qa = {q['id']: q for q in json.loads((REPO / 'data_v2' / 'qa' / f'{a.tier}.json').read_text())}
    B = {c['id']: c for c in json.loads((REPO / 'data_v2' / 'gold' / f'{a.tier}.json').read_text())}
    runs = [json.loads(f.read_text()) for f in (REPO / 'results_v2' / 'runs' / a.subject / a.tier).glob('*.json')]
    cnt = Counter(); examples = []
    cache = {}
    for r in runs:
        cid = r['conversation_id']
        for qid, ans in r['answers'].get(a.method, {}).items():
            q = qa[qid]
            if r['answers'].get(a.ref, {}).get(qid) != q['answer'] or ans == q['answer']:
                continue
            t = q['checkpoint']
            gold = state_as_json(replay(B[cid]['gold']['ops'], t)); pred = r['states'][a.method][str(t)]
            if q.get('probe') == 'not_yet' or not q.get('record_id'):
                kind = 'probe'
            else:
                key = (cid, t)
                if key not in cache:
                    cache[key] = judge_match(gold, pred, B[cid]['gold']['participants'], r.get('tracker_participants', []),
                                             tag=f'ea:{a.subject}:{a.method}:{cid}:{t}') or []
                gi = next((i for i, g in enumerate(gold) if g['id'] == q['record_id']), None)
                m = next((x for x in cache[key] if x[0] == gi), None)
                if m is None:
                    kind = 'missing'
                elif gold[gi]['state'] != pred[m[1]]['state'] and q['type'] in ('status', 'condition_resolution'):
                    kind = 'wrong_state'
                elif q['type'] in FIELD and not m[2].get(FIELD[q['type']] + '_same', True):
                    kind = 'wrong_field'
                else:
                    kind = 'matched_ok'
            cnt[(q['type'], kind)] += 1; cnt[('ALL', kind)] += 1
            if len(examples) < 12 and kind in ('wrong_state', 'matched_ok', 'probe'):
                examples.append({'qid': qid, 'kind': kind, 'q': q['text'], 'gold': q['options'][q['answer']],
                                 'tracker': q['options'].get(ans) if ans else None})
    out = {'subject': a.subject, 'tier': a.tier, 'counts': {f'{k[0]}|{k[1]}': v for k, v in sorted(cnt.items())}, 'examples': examples}
    print(json.dumps(out, indent=1))
    (REPO / 'results_v2' / 'error_analysis').mkdir(parents=True, exist_ok=True)
    (REPO / 'results_v2' / 'error_analysis' / f'{a.subject}_{a.tier}_{a.method}.json').write_text(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
