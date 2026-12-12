import json, glob, sys
from collections import Counter, defaultdict
sys.path.insert(0, '.')
from hc2.slices import changed
from hc2.commitments import replay, state_as_json
from hc2.metrics import align, jaccard
from hc2.qa import STATUS_TEXT, NOT_YET
INV = {v: k for k, v in STATUS_TEXT.items()}; INV[NOT_YET] = 'NOTHING_CAME_UP'
OPEN = {'requested', 'offered', 'conditional', 'active'}
tier = 'tierB'; VERBOSE = '-v' in sys.argv
B = {c['id']: c for c in json.load(open(f'data/gold/{tier}.json'))}
QA = [q for q in json.load(open(f'data/qa/{tier}.json')) if B[q['conversation_id']]['split'] == 'test']
CH = [q for q in QA if changed(q, B[q['conversation_id']])]
print('changed-plan test questions', len(CH), 'convs', len({q['conversation_id'] for q in CH}), 'types', dict(Counter(q['type'] for q in CH)))
print('gold status of status-type questions in slice:', dict(Counter(INV[q['options'][q['answer']]] for q in CH if q['type'] == 'status')))
for m in ('qwen38', 'muse30', 'gemma4moe'):
    runs = {}
    for f in glob.glob(f'results/runs/{m}/{tier}/*.json'):
        r = json.load(open(f)); runs[r['conversation_id']] = r
    T = lambda q: runs[q['conversation_id']]['answers']['transcript'].get(q['id'], 'MISSING')
    H = lambda q: runs[q['conversation_id']]['answers']['hybrid'].get(q['id'], 'MISSING')
    assert all(T(q) != 'MISSING' and H(q) != 'MISSING' for q in CH)
    lost = [q for q in CH if T(q) == q['answer'] and H(q) != q['answer']]
    gained = [q for q in CH if T(q) != q['answer'] and H(q) == q['answer']]
    tc = sum(T(q) == q['answer'] for q in CH)
    print(f'\n=== {m}: slice n={len(CH)} transcript acc={tc/len(CH):.3f} hybrid acc={sum(H(q)==q["answer"] for q in CH)/len(CH):.3f}; transcript-correct={tc}; LOST (T right, T+list wrong)={len(lost)}; gained={len(gained)}; null hybrid answers among lost={sum(H(q) is None for q in lost)}')
    print('  lost by type:', dict(Counter(q['type'] for q in lost).most_common()), '| slice by type:', dict(Counter(q['type'] for q in CH)))
    cat = Counter(); wrong = Counter(); pair = Counter(); cat_by_type = defaultdict(Counter); cross = Counter(); follow = Counter()
    for q in lost:
        cid, t = q['conversation_id'], q['checkpoint']; r = runs[cid]
        gold = state_as_json(replay(B[cid]['gold']['ops'], t)); pred = r['states']['tracker_formal'][str(t)]
        gi = next(i for i, g in enumerate(gold) if g['id'] == q['record_id']); g = gold[gi]
        al = align(gold, pred); mt = next((x for x in al if x[0] == gi), None)
        best = max([jaccard(g['consequent'], p['consequent']) for p in pred], default=0)
        if mt is None:
            k = 'a_no_record' if best < 0.3 else 'a2_no_1to1_match_but_similar_record_exists'
            p = None
        else:
            p = pred[mt[1]]; prior = [s for _, s in g['states'][:-1]]
            if p['state'] == g['state']: k = 'c_matched_same_status'
            elif p['state'] in prior: k = 'b_stale(tracker status = an earlier labeled status)'
            else: k = 'b2_matched_different_status_not_earlier'
        cat_by_type[q['type']][k] += 1
        if q['type'] != 'status': continue
        w = INV.get(q['options'].get(H(q)), 'NULL'); gs = INV[q['options'][q['answer']]]
        wrong[w] += 1; pair[(gs, w)] += 1; cat[k] += 1; cross[(k[:2], w)] += 1
        if p is not None: follow[(k[:2], 'chosen option = tracker status' if p['state'] == w else 'chosen != tracker status')] += 1
        if p is not None and k[0] == 'b': cross[('tracker_status->label_status', p['state'], g['state'])] += 1
        if VERBOSE: print('   ', q['id'], 'gold', gs, 'chose', w, k, 'trk', p and p['state'], round(best, 2), '|', g['consequent'][:60], '||', p and p['consequent'][:60])
    ns = sum(wrong.values())
    print(f'  STATUS questions among lost: {ns}')
    print('   wrong option chosen:', dict(wrong.most_common()))
    print('   (label status -> chosen):', {f'{a}->{b}': v for (a, b), v in pair.most_common()})
    still_open = sum(v for (a, b), v in pair.items() if b in OPEN and a not in OPEN)
    print(f'   chose an open status (requested/offered/conditional/active) while label is closed (cancelled/declined/released/expired/delegated/discharged/violated): {still_open}/{ns}')
    print('   tracker record class (status q):', dict(sorted(cat.items())))
    print('   class x chosen:', {f'{k[0]}|{k[1]}': v for k, v in sorted(cross.items(), key=str) if len(k) == 2})
    print('   stale detail tracker->label:', {f'{k[1]}->{k[2]}': v for k, v in cross.items() if k[0] == 'tracker_status->label_status'})
    print('   followed list?:', {f'{a}|{b}': v for (a, b), v in sorted(follow.items())})
    print('   tracker record class, non-status lost:', {t: dict(c) for t, c in cat_by_type.items() if t != 'status'})
