"""Human check, both rounds: agreement of each team member with the AI labels and the panel key, and between team members.
Run from the repository root: python3 scripts/analysis/human_agreement.py"""
import json, sys, itertools
from pathlib import Path
R = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(R))
from hc2.final_analysis import cohen_kappa, fleiss, panel_answers, consensus
H = R / 'review' / 'human_packet'
key = json.load(open(H / 'packet_all_key.json'))['key']
r2 = json.load(open(H / 'human_labels_round2.json'))['answers']
kr1 = {a['id']: a['choice'] for a in json.load(open(H / 'human_labels.json'))['answers'] if a.get('choice')}
qs = [q for t in 'ABD' for q in json.load(open(R / f'data/qa/tier{t}.json')) if q['id'] in key]
_, fin, _ = panel_answers(qs)
panel = {q['id']: consensus(fin, q['id'])[0] for q in qs}
gold = {i: v['answer'] for i, v in key.items()}
first = [i for i in key if i in kr1]; new = [i for i in r2['AD'] if i not in kr1]
def ag(x, y, ids):
    ids = [i for i in ids if i in x and i in y]
    return f"{sum(x[i] == y[i] for i in ids)}/{len(ids)} kappa={cohen_kappa([x[i] for i in ids], [y[i] for i in ids]):.2f}"
for name, ids, ann in (('first 23 (packet 1)', first, {'KR(round 1, earlier form)': kr1, 'ZX': r2['ZX'], 'AD': r2['AD']}),
                       ('new 18', new, {'KR': r2['KR'], 'ZX': r2['ZX'], 'AD': r2['AD']})):
    print('==', name)
    for a, x in ann.items(): print(f'  {a}: vs AI label {ag(x, gold, ids)}; vs panel key {ag(x, panel, ids)}')
    for (a, x), (b, y) in itertools.combinations(ann.items(), 2): print(f'  {a} | {b}: {ag(x, y, ids)}')
    rows = [[x[i] for x in ann.values()] for i in ids]
    print(f'  Fleiss kappa (three annotators): {fleiss(rows):.2f}; all three agree on {sum(len(set(r)) == 1 for r in rows)}/{len(ids)}')
    maj = {i: max(set(r), key=r.count) for i, r in zip(ids, rows) if max(r.count(v) for v in r) >= 2}
    print(f'  majority of three exists on {len(maj)}/{len(ids)}; majority vs AI label {ag(maj, gold, ids)}; vs panel key {ag(maj, panel, ids)}')
    print('  panel key:', ' '.join(str(panel[i]) for i in ids))
allr = [(x[i], gold[i], panel[i]) for x in (r2['KR'], r2['ZX'], r2['AD']) for i in new] + [(x[i], gold[i], panel[i]) for x in (r2['ZX'], r2['AD']) for i in first]
print(f'== round 2 pooled (100 answers): vs AI label {sum(a == g for a, g, p in allr)}/{len(allr)}; vs panel key {sum(a == p for a, g, p in allr)}/{len(allr)}')
