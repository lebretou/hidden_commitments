"""Build the three-conversation human labeling page (blind: no gold answers in the page)."""
import json, random, collections, hashlib
from pathlib import Path
R = Path(__file__).resolve().parents[2]
# Shortest test conversations with enough questions (the user asked for minimal reading); one contains a changed plan.
PICK = [('A', 'mbA_2d07e313', 'Seattle council item'),
        ('B', 'mbB_0a5f3bc5', 'Council item, short'),
        ('B', 'mbB_f6a774ef', 'Council item with a change of plan')]
MUST = set()
N = 8
rng = random.Random(848)
convs, key = [], {}
for tier, cid, title in PICK:
    c = {x['id']: x for x in json.load(open(R / f'data/gold/tier{tier}.json'))}[cid]
    qs = [q for q in json.load(open(R / f'data/qa/tier{tier}.json')) if q['conversation_id'] == cid]
    chosen = [q for q in qs if q['id'] in MUST or q['type'] == 'revision']
    by = collections.defaultdict(list)
    for q in qs:
        if q not in chosen: by[q['type']].append(q)
    for v in by.values(): rng.shuffle(v)
    types = sorted(by, key=lambda t: len(by[t]))
    while len(chosen) < N and any(by.values()):
        for t in types:
            if by[t] and len(chosen) < N: chosen.append(by[t].pop())
    chosen.sort(key=lambda q: (q['checkpoint'], q['id']))
    for q in chosen: key[q['id']] = {'answer': q['answer'], 'type': q['type'], 'tier': tier}
    convs.append({'id': cid, 'title': title, 'tier': tier,
                  'turns': [{'t': u['turn'], 's': u['speaker'], 'x': u['text']} for u in c['utterances']],
                  'questions': [{'id': q['id'], 'cp': q['checkpoint'], 'text': q['text'], 'options': q['options']} for q in chosen]})
data = json.dumps(convs, ensure_ascii=False).replace('</', '<\\/')
pid = hashlib.sha256(data.encode()).hexdigest()[:10]
tpl = (Path(__file__).parent / 'template.html').read_text()
(Path(__file__).parent / 'label_page.html').write_text(tpl.replace('__DATA__', data).replace('__PACKET__', pid).replace('__NQ__', str(sum(len(c['questions']) for c in convs))))
(Path(__file__).parent / 'packet_key.json').write_text(json.dumps({'packet': pid, 'key': key}, indent=1))
print(pid, [(c['id'], len(c['questions']), len(c['turns'])) for c in convs])
