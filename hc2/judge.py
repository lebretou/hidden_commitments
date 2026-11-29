"""Open-model semantic judge (Qwen3.5-122B-A10B via vLLM, served as `judge`) for record alignment.

Given gold and predicted commitment records at one checkpoint, the judge proposes a one-to-one matching
(same underlying undertaking) and per-pair field equivalence. Output is validated: unknown ids and
duplicate assignments are dropped. `compare_with_judge` converts the result into the same counters as
metrics.compare_states, so judge-based and lexical metrics are directly comparable.
"""
from __future__ import annotations

import json
from collections import Counter

from . import llm

SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['matches'],
          'properties': {'matches': {'type': 'array', 'items': {
              'type': 'object', 'additionalProperties': False,
              'required': ['gold', 'pred', 'debtor_same', 'creditor_same', 'antecedent_same', 'deadline_same'],
              'properties': {'gold': {'type': 'string'}, 'pred': {'type': 'string'},
                             'debtor_same': {'type': 'boolean'}, 'creditor_same': {'type': 'boolean'},
                             'antecedent_same': {'type': 'boolean'}, 'deadline_same': {'type': 'boolean'}}}}}}

PROMPT = """You compare two lists of commitment records extracted from the same conversation.
Match a GOLD record to a PREDICTED record only if both describe the same underlying undertaking or request
(the same action by the same party, possibly worded differently or at a different level of detail).
Each record can be matched at most once. Leave records unmatched if there is no counterpart.
For each match, judge whether these fields mean the same thing:
- debtor (who is bound) and creditor: the same party. Use PARTICIPANTS to resolve speaker IDs to names or roles. A
  speaker ID and the institution that speaker represents count as the same only if the record makes clear the speaker acts for it.
- antecedent (condition): the same condition, or both absent.
- deadline: the same time, or both absent.
Do not judge the status field. Return JSON {"matches":[{"gold":"g1","pred":"p2","debtor_same":true,...}]}.

PARTICIPANTS (gold): %s
PARTICIPANTS (predicted): %s

GOLD RECORDS:
%s

PREDICTED RECORDS:
%s
"""


def _fmt(recs, prefix):
    return '\n'.join(json.dumps({'id': f'{prefix}{k + 1}', 'debtor': r.get('debtor'), 'creditor': r.get('creditor'),
                                 'consequent': r.get('consequent'), 'antecedent': r.get('antecedent'),
                                 'deadline': r.get('deadline')}, ensure_ascii=False) for k, r in enumerate(recs))


def judge_match(gold, pred, gold_parts=None, pred_parts=None, tag='', model='judge'):
    if not gold or not pred:
        return []
    prompt = PROMPT % (json.dumps(gold_parts or [], ensure_ascii=False), json.dumps(pred_parts or [], ensure_ascii=False),
                       _fmt(gold, 'g'), _fmt(pred, 'p'))
    r = llm.chat(model, [{'role': 'user', 'content': prompt}], max_tokens=200 + 90 * min(len(gold), len(pred)),
                 json_schema=SCHEMA, tag=tag)
    try:
        ms = llm.parse_json(r['text'])['matches']
    except Exception:
        return None
    out, ug, up = [], set(), set()
    for m in ms:
        try:
            i = int(m['gold'][1:]) - 1; j = int(m['pred'][1:]) - 1
        except (ValueError, KeyError, TypeError):
            continue
        if 0 <= i < len(gold) and 0 <= j < len(pred) and i not in ug and j not in up:
            ug.add(i); up.add(j); out.append((i, j, m))
    return out


def compare_with_judge(gold, pred, gold_parts=None, pred_parts=None, tag=''):
    ms = judge_match(gold, pred, gold_parts, pred_parts, tag)
    if ms is None:
        return None
    c = Counter(gold=len(gold), pred=len(pred), matched=len(ms))
    for i, j, m in ms:
        g, p = gold[i], pred[j]
        c['state_eq'] += g['state'] == p['state']
        c['debtor_eq'] += bool(m['debtor_same']); c['creditor_eq'] += bool(m['creditor_same'])
        c['antecedent_presence_eq'] += bool(g.get('antecedent')) == bool(p.get('antecedent'))
        c['antecedent_eq'] += bool(m['antecedent_same']); c['deadline_eq'] += bool(m['deadline_same'])
        if g.get('history'):
            c['revised_gold'] += 1
            c['revised_eq'] += bool(p.get('history')) and bool(m['deadline_same'])
    return dict(c)
