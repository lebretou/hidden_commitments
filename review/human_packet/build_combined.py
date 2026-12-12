"""Build the combined human labeling page (blind: no gold answers in the page).
All questions of packet 1 (packet_key.json, 23 questions, 3 conversations) and packet 2 (packet2_key.json, 58 questions,
8 further conversations of the panel-checked subset V). An annotator who enters initials listed in ALREADY gets only
the questions they have not answered before; the page holds the ids of those questions and none of the answers."""
import json, hashlib
from pathlib import Path
H = Path(__file__).parent; R = H.resolve().parents[1]
k1 = json.load(open(H / 'packet_key.json'))['key']; k2 = json.load(open(H / 'packet2_key.json'))['key']
done = [a['id'] for a in json.load(open(H / 'human_labels.json'))['answers'] if a.get('choice')]
order = []
for k in (k1, k2):
    for qid, v in k.items():
        cid = qid.rsplit('_t', 1)[0]
        if (v['tier'], cid) not in order: order.append((v['tier'], cid))
ids = set(k1) | set(k2); convs = []
for i, (tier, cid) in enumerate(order):
    c = {x['id']: x for x in json.load(open(R / f'data/gold/tier{tier}.json'))}[cid]
    qs = sorted([q for q in json.load(open(R / f'data/qa/tier{tier}.json')) if q['id'] in ids and q['conversation_id'] == cid],
                key=lambda q: (q['checkpoint'], q['id']))
    convs.append({'id': cid, 'title': f'Conversation {i + 1}', 'tier': tier,
                  'turns': [{'t': u['turn'], 's': u['speaker'], 'x': u['text']} for u in c['utterances']],
                  'questions': [{'id': q['id'], 'cp': q['checkpoint'], 'text': q['text'], 'options': q['options']} for q in qs]})
nq = sum(len(c['questions']) for c in convs); assert nq == len(ids)
data = json.dumps(convs, ensure_ascii=False).replace('</', '<\\/'); pid = hashlib.sha256(data.encode()).hexdigest()[:10]
t = (H / 'template.html').read_text()
def r(a, b):
    global t
    assert t.count(a) == 1, a; t = t.replace(a, b)
r('There are three short conversations and __NQ__ questions.', f'There are {len(convs)} conversations and {nq} questions (about an hour). Work alone, and do not compare answers with teammates until everyone has finished. If you answered some of these questions in the earlier form, enter the same initials and those questions are left out.')
rule = '<li>A request counts as a commitment only after the person asked agrees to it. A condition being met does not mean the task is done.</li>'
r(rule, rule + '''
    <li>The labels follow these conventions. (a) A motion, recommendation, or direction that asks a named party to do something ("authorize the city manager to execute the documents") is a request to that party; a passing vote does not make it accepted, only the party's own agreement does ("staff will do that"). (b) A promise that depends on approval ("if you approve this tonight, we will...") is conditional until the vote passes. (c) Things done on the spot (reading the item, calling the roll, voting) are not tasks. (d) When staff speak for an institution ("we'll bring this back"), the owner is that institution.</li>''')
r('const DATA = __DATA__;', 'let DATA = __DATA__;\nconst ALREADY = ' + json.dumps({'KR': done}) + ';  // ids answered in the earlier form (no answers)')
r('const total = DATA.reduce((n,c) => n + c.questions.length, 0);', 'let total = DATA.reduce((n,c) => n + c.questions.length, 0);')
r('const answered = () => Object.values(S.answers).filter(a => a.choice).length;', 'const answered = () => DATA.reduce((n,c) => n + c.questions.filter(q => S.answers[q.id] && S.answers[q.id].choice).length, 0);')
r('  S.initials = $("initials").value.trim(); if (!S.started) S.started = new Date().toISOString(); save();',
  '''  S.initials = $("initials").value.trim(); if (!S.started) S.started = new Date().toISOString(); save();
  const skip = new Set(ALREADY[S.initials.toUpperCase()] || []);
  if (skip.size){
    DATA = DATA.map(c => Object.assign({}, c, {questions: c.questions.filter(q => !skip.has(q.id))})).filter(c => c.questions.length);
    total = DATA.reduce((n,c) => n + c.questions.length, 0); ci = 0; qi = 0;
  }''')
(H / 'label_page_all.html').write_text(t.replace('__DATA__', data).replace('__PACKET__', pid).replace('__NQ__', str(nq)))
json.dump({'packet': pid, 'key': {**k1, **k2}}, open(H / 'packet_all_key.json', 'w'), indent=1)
print(pid, nq, len(convs), 'already answered by KR:', len(done), [len(c['questions']) for c in convs])
