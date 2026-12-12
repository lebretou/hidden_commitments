"""Build the second human labeling page (blind: no gold answers in the page).
Seven further short conversations of the panel-checked subset V, 58 questions; with the first packet this gives 82
questions in 11 conversations. The first packet's three conversations and the Figure 1 conversation are excluded."""
import json, random, collections, hashlib, sys
from pathlib import Path
R = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(R))
PICK = [('A', 'mbA_693be76c', 3), ('A', 'mbA_1e952edc', 7), ('A', 'mbA_a89962e4', 8), ('A', 'mbA_5e3052ea', 7),
        ('B', 'mbB_9c7b444d', 8), ('B', 'mbB_e7a2b645', 8), ('B', 'mbB_a0381441', 9), ('D', 'amiD_ES2014a', 8)]
rng = random.Random(849)
convs, key = [], {}
for i, (tier, cid, n) in enumerate(PICK):
    c = {x['id']: x for x in json.load(open(R / f'data/gold/tier{tier}.json'))}[cid]
    qs = [q for q in json.load(open(R / f'data/qa/tier{tier}.json')) if q['conversation_id'] == cid]
    chosen = [q for q in qs if q['type'] == 'revision']          # every question on an earlier value of a changed field
    by = collections.defaultdict(list)
    for q in qs:
        if q not in chosen: by[q['type']].append(q)
    for v in by.values(): rng.shuffle(v)
    types = sorted(by, key=lambda t: len(by[t]))                  # rarer question types first
    while len(chosen) < n and any(by.values()):
        for t in types:
            if by[t] and len(chosen) < n: chosen.append(by[t].pop())
    chosen.sort(key=lambda q: (q['checkpoint'], q['id']))
    for q in chosen: key[q['id']] = {'answer': q['answer'], 'type': q['type'], 'tier': tier}
    convs.append({'id': cid, 'title': f'Conversation {i + 1} of {len(PICK)}', 'tier': tier,
                  'turns': [{'t': u['turn'], 's': u['speaker'], 'x': u['text']} for u in c['utterances']],
                  'questions': [{'id': q['id'], 'cp': q['checkpoint'], 'text': q['text'], 'options': q['options']} for q in chosen]})
data = json.dumps(convs, ensure_ascii=False).replace('</', '<\\/')
pid = hashlib.sha256(data.encode()).hexdigest()[:10]
tpl = (Path(__file__).parent / 'template.html').read_text()
old_intro = 'There are three short conversations and __NQ__ questions.'
old_rule = '<li>A request counts as a commitment only after the person asked agrees to it. A condition being met does not mean the task is done.</li>'
assert old_intro in tpl and old_rule in tpl
tpl = tpl.replace(old_intro, f'There are {len(PICK)} conversations and __NQ__ questions (about 50 minutes). Work alone, and do not compare answers with teammates until everyone has finished.')
tpl = tpl.replace(old_rule, old_rule + '''
    <li>The labels follow these conventions. (a) A motion, recommendation, or direction that asks a named party to do something ("authorize the city manager to execute the documents") is a request to that party; a passing vote does not make it accepted, only the party's own agreement does ("staff will do that"). (b) A promise that depends on approval ("if you approve this tonight, we will...") is conditional until the vote passes. (c) Things done on the spot (reading the item, calling the roll, voting) are not tasks. (d) When staff speak for an institution ("we'll bring this back"), the owner is that institution.</li>''')
(Path(__file__).parent / 'label_page2.html').write_text(tpl.replace('__DATA__', data).replace('__PACKET__', pid).replace('__NQ__', str(sum(len(c['questions']) for c in convs))))
(Path(__file__).parent / 'packet2_key.json').write_text(json.dumps({'packet': pid, 'key': key}, indent=1))
print(pid, [(c['id'], len(c['questions']), len(c['turns'])) for c in convs], sum(len(c['questions']) for c in convs))
print(collections.Counter(v['type'] for v in key.values()), collections.Counter(v['tier'] for v in key.values()))
