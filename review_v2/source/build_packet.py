"""Build the offline hand-check packet (review_v2/handcheck.html) from the final gold bundles.

Stratified sample (seed 848, fixed before any human looks at it):
  Part 1 (blind QA): N_QA questions drawn round-robin over tier x question type, at most 3 per conversation,
           with the gold answer kept OUT of the HTML (stored in review_v2/key/ for scoring).
  Part 2 (event logs): N_LOGS full gold logs: Tier A test (8), Tier B (3), Tier D (2), Tier C (2).
Usage: python review_v2/source/build_packet.py [--n-qa 80]
"""
import argparse
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TIERS = {'tierA': 'A', 'tierB': 'B', 'tierC': 'C', 'tierD': 'D'}
QA_SHARE = {'A': 0.4, 'B': 0.25, 'C': 0.2, 'D': 0.15}
LOGS = {'A': 8, 'B': 3, 'C': 2, 'D': 2}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--n-qa', type=int, default=80); a = ap.parse_args()
    rng = random.Random(848)
    convs, questions, logs, key = {}, [], [], {}
    for name, tier in TIERS.items():
        bf = ROOT / 'data_v2' / 'gold' / f'{name}.json'; qf = ROOT / 'data_v2' / 'qa' / f'{name}.json'
        if not bf.exists():
            continue
        bundle = {c['id']: c for c in json.loads(bf.read_text())}
        qa = [q for q in json.loads(qf.read_text()) if bundle[q['conversation_id']]['split'] == 'test']
        by = defaultdict(list)
        for q in qa:
            by[q['type']].append(q)
        for v in by.values():
            rng.shuffle(v)
        want = round(a.n_qa * QA_SHARE[tier]); per_conv = defaultdict(int); picked = []
        types = sorted(by)
        while len(picked) < want and any(by.values()):
            for t in types:
                while by[t]:
                    q = by[t].pop()
                    if per_conv[q['conversation_id']] < 3:
                        per_conv[q['conversation_id']] += 1; picked.append(q); break
                if len(picked) >= want:
                    break
        for q in picked:
            questions.append({k: q[k] for k in ('id', 'conversation_id', 'checkpoint', 'type', 'text', 'options')} | {'tier': tier})
            key[q['id']] = {'answer': q['answer'], 'type': q['type'], 'tier': tier, 'record_id': q.get('record_id')}
            c = bundle[q['conversation_id']]; convs[c['id']] = {'id': c['id'], 'domain': c['domain'], 'utterances': c['utterances']}
        test_ids = sorted(cid for cid, c in bundle.items() if c['split'] == 'test' and c['gold']['ops'])
        for cid in rng.sample(test_ids, min(LOGS[tier], len(test_ids))):
            c = bundle[cid]
            logs.append({'conversation_id': cid, 'tier': tier, 'participants': c['gold']['participants'], 'ops': c['gold']['ops']})
            convs[cid] = {'id': cid, 'domain': c['domain'], 'utterances': c['utterances']}
    rng.shuffle(questions)
    payload = {'questions': questions, 'logs': logs, 'convs': convs}
    version = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    payload['version'] = version
    html = (ROOT / 'review_v2' / 'source' / 'template.html').read_text().replace(
        '__PAYLOAD__', json.dumps(payload, ensure_ascii=False).replace('<', '\\u003c'))
    (ROOT / 'review_v2' / 'handcheck.html').write_text(html)
    (ROOT / 'review_v2' / 'key').mkdir(parents=True, exist_ok=True)
    (ROOT / 'review_v2' / 'key' / 'handcheck_key.json').write_text(json.dumps({'version': version, 'key': key}, indent=1))
    print(f'packet {version[:10]}: {len(questions)} questions, {len(logs)} logs, {len(convs)} conversations')


if __name__ == '__main__':
    main()
