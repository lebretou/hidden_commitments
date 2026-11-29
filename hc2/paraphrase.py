"""Paraphrase gold record fields (consequent, antecedent, deadline) for the fair oracle control (D-037).

One judge-model call per conversation rewrites every distinct field string with the same meaning and as few shared
content words as possible. The map is stored per tier in data_v2/gold_paraphrase/<tier>.json. `paraphrased_ops`
applies it to a gold op log. The lexical overlap (Jaccard of content words) between original and paraphrase is
recorded so the report can show the rewording took.

Usage: python -m hc2.paraphrase --tier tierA [--workers 16]
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
from pathlib import Path

from . import llm
from .metrics import jaccard

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / 'data_v2' / 'gold_paraphrase'
FIELDS = ('consequent', 'antecedent', 'deadline', 'value')
SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['paraphrases'],
          'properties': {'paraphrases': {'type': 'array', 'items': {'type': 'string', 'maxLength': 240}}}}
PROMPT = ('Rewrite each phrase so it means exactly the same thing but uses different wording: avoid repeating its '
          'content words where a natural synonym or restructuring exists, keep names, numbers, dates and legal terms '
          'that have no synonym, and do not add or drop information. Return {"paraphrases": [...]} with one rewrite per '
          'phrase, in order.\nPHRASES:\n')


def phrases(conv):
    out = []
    for op in conv['gold']['ops']:
        for f in FIELDS:
            v = op.get(f)
            if isinstance(v, str) and v.strip() and not (f == 'value' and op.get('field') in ('debtor', 'creditor', 'strength')):
                out.append(v)
    return sorted(set(out))


def paraphrase_conv(conv):
    ph = phrases(conv)
    if not ph:
        return {}
    r = llm.chat('judge', [{'role': 'user', 'content': PROMPT + '\n'.join(f'{i + 1}. {p}' for i, p in enumerate(ph))}],
                 max_tokens=80 + 60 * len(ph), json_schema=SCHEMA, tag=f'para:{conv["id"]}')
    try:
        out = llm.parse_json(r['text'])['paraphrases']
    except Exception:
        return {}
    return {p: q for p, q in zip(ph, out) if isinstance(q, str) and q.strip()} if len(out) == len(ph) else {}


def paraphrased_ops(ops, mapping):
    new = []
    for op in ops:
        o = dict(op)
        for f in FIELDS:
            if isinstance(o.get(f), str) and o[f] in mapping and not (f == 'value' and o.get('field') in ('debtor', 'creditor', 'strength')):
                o[f] = mapping[o[f]]
        new.append(o)
    return new


def load(tier):
    f = OUT / f'{tier}.json'
    return json.loads(f.read_text()) if f.exists() else {}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--tier', required=True); ap.add_argument('--workers', type=int, default=16)
    a = ap.parse_args()
    bundle = json.loads((REPO / 'data_v2' / 'gold' / f'{a.tier}.json').read_text())
    with cf.ThreadPoolExecutor(a.workers) as ex:
        maps = dict(zip([c['id'] for c in bundle], ex.map(paraphrase_conv, bundle)))
    pairs = [(p, q) for m in maps.values() for p, q in m.items()]
    cov = sum(len(m) for m in maps.values()) / max(1, sum(len(phrases(c)) for c in bundle))
    ov = sum(jaccard(p, q) for p, q in pairs) / max(1, len(pairs))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f'{a.tier}.json').write_text(json.dumps({'maps': maps, 'coverage': cov, 'mean_jaccard': ov}, ensure_ascii=False, indent=1))
    print(a.tier, 'phrases', len(pairs), 'coverage', round(cov, 3), 'mean content-word Jaccard', round(ov, 3))


if __name__ == '__main__':
    main()
