"""Second step after build_combined.py: questions that an annotator answered in the earlier form stay in the page,
can be opened for reference, and are locked (their earlier answers are not in the page and cannot be changed here)."""
from pathlib import Path
H = Path(__file__).parent
s = (H / 'label_page_all.html').read_text()


def r(a, b):
    global s
    assert s.count(a) == 1, a[:70]
    s = s.replace(a, b)


r('''  const skip = new Set(ALREADY[S.initials.toUpperCase()] || []);
  if (skip.size){
    DATA = DATA.map(c => Object.assign({}, c, {questions: c.questions.filter(q => !skip.has(q.id))})).filter(c => c.questions.length);
    total = DATA.reduce((n,c) => n + c.questions.length, 0); ci = 0; qi = 0;
  }''',
  '''  LOCK = new Set(ALREADY[S.initials.toUpperCase()] || []);
  if (LOCK.size){
    total = DATA.reduce((n,c) => n + c.questions.filter(q => !LOCK.has(q.id)).length, 0);
    outer: for (let i = 0; i < DATA.length; i++) for (let j = 0; j < DATA[i].questions.length; j++)
      if (!isDone(DATA[i].questions[j])) { ci = i; qi = j; break outer; }
  }''')
r('let ci = 0, qi = 0;',
  'let ci = 0, qi = 0, LOCK = new Set();\nconst isDone = q => LOCK.has(q.id) || !!(S.answers[q.id] && S.answers[q.id].choice);')
r('const answered = () => DATA.reduce((n,c) => n + c.questions.filter(q => S.answers[q.id] && S.answers[q.id].choice).length, 0);',
  'const answered = () => DATA.reduce((n,c) => n + c.questions.filter(q => !LOCK.has(q.id) && S.answers[q.id] && S.answers[q.id].choice).length, 0);')
r('const d = c.questions.filter(q => S.answers[q.id] && S.answers[q.id].choice).length;',
  'const d = c.questions.filter(isDone).length;')
r('class="dot ${S.answers[x.id]&&S.answers[x.id].choice?"done":""} ${i===qi?"cur":""}"',
  'class="dot ${isDone(x)?"done":""} ${i===qi?"cur":""}"')
r('<p class="qtext">${esc(q.text)}</p>',
  '${LOCK.has(q.id) ? "<p class=\\"meta\\"><b>You answered this question in the earlier form.</b> That answer is kept and cannot be changed here; the question is shown for reference.</p>" : ""}<p class="qtext">${esc(q.text)}</p>')
r('value="${k}" ${a.choice===k?"checked":""}>', 'value="${k}" ${a.choice===k?"checked":""} ${LOCK.has(q.id)?"disabled":""}>')
r('value="X" ${a.choice==="X"?"checked":""}>', 'value="X" ${a.choice==="X"?"checked":""} ${LOCK.has(q.id)?"disabled":""}>')
r('  const q = DATA[ci].questions[qi];\n  S.answers[q.id] = Object.assign',
  '  const q = DATA[ci].questions[qi]; if (LOCK.has(q.id)) return;\n  S.answers[q.id] = Object.assign')
r('answers: DATA.flatMap(c => c.questions.map(q =>', 'answers: DATA.flatMap(c => c.questions.filter(q => !LOCK.has(q.id)).map(q =>')
r('if (el){ el.checked = true;', 'if (el && !el.disabled){ el.checked = true;')
r('those questions are left out.', 'those questions are shown as done: you can open them for reference, and the form starts at your first open question.')
(H / 'label_page_all.html').write_text(s)
print('locked-question patch applied')
