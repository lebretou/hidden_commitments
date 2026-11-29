"""Score a human hand-check export against the AI gold, and rescore models on the human-checked subset.

  python review_v2/score_reviewed_v2.py hc2-handcheck-KR.json [more exports...]

Reports:
  Part 1: human-vs-AI-gold agreement on the blind questions (overall, by tier, by type); ambiguous rate;
          model accuracy on the sampled questions against the AI key and against the human answers.
  Part 2: per-op verdicts on gold event logs (correct / wrong / unsure) -> estimated op precision, and the number
          of missing items reported (a recall signal).
With two or more reviewers it also reports raw inter-human agreement and Cohen's kappa on Part 1.
Writes review_v2/handcheck_results.json.
"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from hc2.metrics import cohen_kappa  # noqa: E402


def main(paths):
    key = json.loads((ROOT / 'review_v2' / 'key' / 'handcheck_key.json').read_text())
    exports = [json.loads(Path(p).read_text()) for p in paths]
    for e in exports:
        if e['packet'] != key['version']:
            sys.exit(f"{e['reviewer']}: export is for packet {e['packet'][:10]}, key is {key['version'][:10]}")
    K = key['key']; res = {'reviewers': [e['reviewer'] for e in exports], 'part1': {}, 'part2': {}}
    for e in exports:
        ans = e['answers']['qa']
        rows = [(qid, a) for qid, a in ans.items() if qid in K and a.get('answer')]
        agree = [a['answer'] == K[qid]['answer'] for qid, a in rows]
        by = defaultdict(list)
        for (qid, a), ok in zip(rows, agree):
            by[('tier', K[qid]['tier'])].append(ok); by[('type', K[qid]['type'])].append(ok)
        res['part1'][e['reviewer']] = {
            'answered': len(rows), 'of': len(K), 'agree_with_ai_gold': sum(agree) / len(agree) if agree else None,
            'ambiguous_flagged': sum(bool(a.get('ambiguous')) for _, a in rows),
            'prior_exposure_flagged': sum(bool(a.get('prior_exposure')) for _, a in rows),
            'none_of_these': sum(a['answer'] == 'NONE' for _, a in rows),
            'by': {f'{k[0]}={k[1]}': {'agree': sum(v) / len(v), 'n': len(v)} for k, v in sorted(by.items())}}
        verdicts = Counter(); missing = 0
        for cid, L in e['answers']['logs'].items():
            verdicts.update(v.get('verdict') or 'unmarked' for v in L.get('ops', {}).values())
            missing += len([x for x in (L.get('missing') or '').splitlines() if x.strip()])
        c, w = verdicts['correct'], verdicts['wrong']
        res['part2'][e['reviewer']] = {'verdicts': dict(verdicts), 'op_precision_est': c / (c + w) if c + w else None,
                                       'missing_items_reported': missing, 'logs_reviewed': len(e['answers']['logs'])}
    if len(exports) >= 2:
        a, b = exports[0]['answers']['qa'], exports[1]['answers']['qa']
        common = [q for q in a if q in b and a[q].get('answer') and b[q].get('answer')]
        res['inter_human'] = {'n': len(common), 'raw_agreement': sum(a[q]['answer'] == b[q]['answer'] for q in common) / max(1, len(common)),
                              'kappa': cohen_kappa([a[q]['answer'] for q in common], [b[q]['answer'] for q in common])}
    # model accuracy on the sampled questions: AI key vs first reviewer's answers (excluding ambiguous / NONE)
    tiers = {'A': 'tierA', 'B': 'tierB', 'C': 'tierC', 'D': 'tierD'}
    human = {q: v['answer'] for q, v in exports[0]['answers']['qa'].items() if v.get('answer') not in (None, 'NONE') and not v.get('ambiguous')}
    acc = defaultdict(lambda: Counter())
    for run in (ROOT / 'results_v2' / 'runs').glob('*/*/*.json'):
        subj, tier = run.parts[-3], run.parts[-2]
        r = json.loads(run.read_text())
        for m, ans in r['answers'].items():
            for q, p in ans.items():
                if q in K and q in human:
                    acc[(subj, m)]['n'] += 1; acc[(subj, m)]['ai'] += p == K[q]['answer']; acc[(subj, m)]['human'] += p == human[q]
    res['model_acc_on_sample'] = {f'{s}|{m}': {'n': c['n'], 'vs_ai_key': c['ai'] / c['n'], 'vs_human': c['human'] / c['n']}
                                  for (s, m), c in sorted(acc.items()) if c['n']}
    (ROOT / 'review_v2' / 'handcheck_results.json').write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k != 'model_acc_on_sample'}, indent=1))
    print('model accuracy on the hand-checked sample (AI key vs human answers): see review_v2/handcheck_results.json')


if __name__ == '__main__':
    main(sys.argv[1:])
