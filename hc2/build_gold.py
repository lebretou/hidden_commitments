"""Assemble a gold bundle (conversations + gold ops) and its frozen question file.

  python -m hc2.build_gold --name tierA --data data_v2/meetingbank_tierA.json --ann annotations_v2/adjudicated/final
  python -m hc2.build_gold --name tierC --synthetic data_v2/synthetic --verified data_v2/synthetic_verification.json

Writes data_v2/gold/<name>.json and data_v2/qa/<name>.json (with answers) plus data_v2/qa/<name>.blind.json
(answers removed). The question file is what every subject model is evaluated on.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
from pathlib import Path

from .commitments import replay, state_as_json, validate_log
from .qa import generate, strip_answers

REPO = Path(__file__).resolve().parents[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--name', required=True)
    ap.add_argument('--data'); ap.add_argument('--ann')
    ap.add_argument('--synthetic'); ap.add_argument('--verified')
    a = ap.parse_args()
    bundle = []
    if a.synthetic:
        ok = None
        if a.verified:
            ok = {k for k, v in json.loads(Path(a.verified).read_text()).items() if v.get('accept')}
        for f in sorted(Path(a.synthetic).glob('*.json')):
            c = json.loads(f.read_text())
            if 'error' in c or (ok is not None and c['id'] not in ok) or c['gold']['validator_errors']:
                continue
            c = {k: v for k, v in c.items() if k not in ('script', 'render')}
            bundle.append(c)
    else:
        convs = json.loads(Path(a.data).read_text())
        for c in convs:
            f = Path(a.ann) / f"{c['id']}.json"
            if not f.exists():
                continue
            ann = json.loads(f.read_text())
            store, errs = validate_log(ann['ops'], c['utterances'])
            assert not errs, (c['id'], errs[:2])
            bundle.append({**c, 'gold': {'participants': ann['participants'], 'ops': ann['ops'],
                                         'final_state': state_as_json(store), 'source': str(f.parent)}})
    qs = []
    cons = [(c['id'], r['consequent']) for c in bundle for r in c['gold']['final_state']]
    for c in bundle:
        foreign = [q for cid, q in cons if cid != c['id']]
        qs += generate(c, c['gold']['ops'], c['gold']['participants'], foreign)
    for d in ('gold', 'qa'):
        (REPO / 'data_v2' / d).mkdir(parents=True, exist_ok=True)
    (REPO / 'data_v2' / 'gold' / f'{a.name}.json').write_text(json.dumps(bundle, ensure_ascii=False, indent=1))
    (REPO / 'data_v2' / 'qa' / f'{a.name}.json').write_text(json.dumps(qs, ensure_ascii=False, indent=1))
    (REPO / 'data_v2' / 'qa' / f'{a.name}.blind.json').write_text(json.dumps(strip_answers(qs), ensure_ascii=False, indent=1))
    by_split = collections.Counter(c['split'] for c in bundle)
    print(json.dumps({'name': a.name, 'conversations': len(bundle), 'splits': by_split, 'questions': len(qs),
                      'by_type': collections.Counter(q['type'] for q in qs),
                      'answer_positions': collections.Counter(q['answer'] for q in qs),
                      'qa_sha256': hashlib.sha256(json.dumps(qs, sort_keys=True).encode()).hexdigest()}, indent=1))


if __name__ == '__main__':
    main()
