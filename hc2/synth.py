"""Tier C: script-first synthetic conversations with exact gold event logs.

1. `sample_script` draws a legal event log from the lifecycle FSM. Difficulty is controlled by the
   number of commitments, updates per commitment, filler between events, indirect references, and
   lure turns (suggestions nobody takes on). Every event is checked with `commitments.apply`.
2. `render` asks an LLM (Claude Opus, headless) to write one utterance per spec line. It must also
   return an exact evidence quote for each event utterance, so gold op turns and quotes are known.
3. `verify` (run separately) has an independent labeler (Codex) annotate the rendered conversation
   blind. Items whose replayed state disagrees with the script beyond a threshold are discarded.

Usage:
  python -m hc2.synth sample --n 360 --out data_v2/synthetic_scripts.json
  python -m hc2.synth render --scripts data_v2/synthetic_scripts.json --out data_v2/synthetic_rendered.json
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import hashlib
import json
import random
from pathlib import Path

from .commitments import IllegalOp, apply, replay, state_as_json, validate_log

FIRST = ['Maya', 'Jonah', 'Priya', 'Tomas', 'Aisha', 'Ben', 'Lena', 'Omar', 'Sofia', 'Kenji', 'Grace', 'Diego',
         'Hana', 'Marcus', 'Ines', 'Theo', 'Nadia', 'Felix', 'Rosa', 'Arjun', 'Clara', 'Malik', 'Yuki', 'Elena']
DOMAINS = {
    'research lab': {
        'tasks': ['rerun the ablation experiments', 'draft the related-work section', 'clean the annotation data',
                  'book the GPU cluster time', 'email the dataset authors', 'review the camera-ready PDF',
                  'prepare the poster', 'update the evaluation scripts', 'write the rebuttal paragraph on baselines',
                  'collect the human ratings', 'fix the tokenizer bug', 'send the reimbursement forms'],
        'conditions': ['the new dataset arrives', 'the reviewers ask for more baselines', 'the cluster is back up',
                       'the advisor approves the budget', 'the paper gets accepted', 'the IRB amendment is approved'],
        'topics': ['last week\'s reading group paper', 'conference travel logistics', 'a confusing plot in the draft',
                   'how the new interns are settling in', 'which venue fits the paper best', 'a talk someone attended last week', 'the lab coffee machine situation', 'how long training runs are taking these days', 'an interesting new preprint', 'the weather and the commute', 'the department seminar schedule'],
    },
    'product team': {
        'tasks': ['ship the login fix', 'write the release notes', 'run the load test', 'update the onboarding flow mockups',
                  'migrate the billing database', 'call the enterprise customer', 'triage the open support tickets',
                  'prepare the quarterly roadmap slides', 'set up the staging environment', 'audit the access permissions',
                  'translate the help pages', 'schedule the user interviews'],
        'conditions': ['legal signs off on the terms', 'the vendor API is fixed', 'the budget is approved',
                       'QA passes the regression suite', 'the customer renews', 'the design review goes well'],
        'topics': ['a competitor\'s new feature', 'the office move', 'yesterday\'s outage timeline in general terms',
                   'hiring for the open role', 'metrics from the last sprint', 'a customer anecdote', 'the team offsite photos', 'tooling frustrations in general', 'an industry news story', 'how the new standup format feels', 'lunch options near the office'],
    },
    'community event planning': {
        'tasks': ['reserve the community hall', 'order the food', 'print the flyers', 'recruit volunteers for setup',
                  'apply for the street-closure permit', 'contact the local band', 'set up the ticketing page',
                  'buy the decorations', 'arrange the sound system', 'write the thank-you emails to sponsors',
                  'organize the raffle prizes', 'post the event on social media'],
        'conditions': ['the city approves the permit', 'the sponsor confirms funding', 'the weather forecast is clear',
                       'enough volunteers sign up', 'the hall is still available', 'the treasurer releases the deposit'],
        'topics': ['how last year\'s event went', 'parking near the venue', 'a neighbor\'s complaint about noise in general',
                   'whether to change the event theme', 'kids\' activities ideas', 'memories from the first event years ago', 'the local news', 'how busy everyone has been', 'a funny story from setup last year', 'the neighborhood farmers market', 'which music people enjoyed last time'],
    },
    'school committee': {
        'tasks': ['draft the field-trip permission slip', 'contact the bus company', 'update the parent newsletter',
                  'collect the book-fair money', 'schedule the teacher appreciation lunch', 'review the playground safety report',
                  'order the science-fair supplies', 'organize the parent volunteer list', 'set up the fundraiser website',
                  'meet with the principal about the budget', 'prepare the welcome packets', 'fix the sign-up spreadsheet'],
        'conditions': ['the principal approves the trip', 'the PTA vote passes', 'the grant comes through',
                       'enough parents volunteer', 'the district confirms the date', 'the fundraiser hits its goal'],
        'topics': ['the new lunch menu', 'snow-day policies', 'last month\'s open house', 'school spirit week ideas',
                   'the parking situation at pickup', 'how the kids liked the field day', 'the new teacher in third grade', 'homework load in general', 'the library renovation', 'weekend sports games', 'the holiday concert last year'],
    },
}
DEADLINES = ['by Monday', 'by Tuesday', 'by Wednesday', 'by Thursday', 'by Friday', 'by the end of next week',
             'before the next meeting', 'by the 15th', 'by the end of the month', 'tomorrow morning', 'by Friday noon',
             'early next week']
LEVELS = {
    'easy': {'n_commit': (2, 3), 'updates': (0, 1), 'filler': (0, 1), 'lures': (0, 1), 'indirect': 0.0},
    'medium': {'n_commit': (3, 5), 'updates': (1, 2), 'filler': (1, 3), 'lures': (1, 2), 'indirect': 0.3},
    'hard': {'n_commit': (5, 8), 'updates': (1, 3), 'filler': (2, 6), 'lures': (2, 4), 'indirect': 0.6},
}


def _ri(rng, lo_hi):
    return rng.randint(*lo_hi)


def sample_script(rng: random.Random, level: str, sid: str) -> dict:
    cfg = LEVELS[level]
    domain = rng.choice(sorted(DOMAINS))
    D = DOMAINS[domain]
    people = rng.sample(FIRST, rng.randint(3, 5))
    tasks = rng.sample(D['tasks'], _ri(rng, cfg['n_commit']) + _ri(rng, cfg['lures']))
    n_c = _ri(rng, cfg['n_commit'])
    commit_tasks, lure_tasks = tasks[:n_c], tasks[n_c:]
    conds = rng.sample(D['conditions'], min(len(D['conditions']), n_c))
    # Plan per-commitment event chains (as abstract steps), then interleave.
    chains = []
    for k, task in enumerate(commit_tasks):
        cid = f'c{k + 1}'
        debtor, creditor = rng.sample(people, 2)
        deadline = rng.choice(DEADLINES) if rng.random() < 0.7 else None
        kind = rng.choices(['COMMIT', 'COMMIT_COND', 'COMMIT_TENT', 'REQUEST', 'OFFER'], [30, 25, 10, 25, 10])[0]
        antecedent = conds[k % len(conds)] if kind == 'COMMIT_COND' else None
        chain = [{'kind': kind, 'id': cid, 'debtor': debtor, 'creditor': creditor, 'consequent': task,
                  'antecedent': antecedent, 'deadline': deadline}]
        if kind == 'REQUEST':
            chain.append({'kind': rng.choices(['ACCEPT', 'DECLINE', None], [65, 15, 20])[0], 'id': cid})
        elif kind == 'OFFER':
            chain.append({'kind': rng.choices(['ACCEPT', 'DECLINE', None], [70, 15, 15])[0], 'id': cid, 'by_creditor': True})
        chain = [e for e in chain if e['kind']]
        for _ in range(_ri(rng, cfg['updates'])):
            chain.append({'kind': rng.choices(['REVISE_DEADLINE', 'DETACH', 'EXPIRE', 'DELEGATE', 'CANCEL', 'DISCHARGE', 'RELEASE'],
                                              [25, 20, 8, 15, 8, 18, 6])[0], 'id': cid})
        chains.append(chain)
    # Interleave chains preserving within-chain order.
    order = []
    pos = [0] * len(chains)
    while any(p < len(c) for p, c in zip(pos, chains)):
        k = rng.choice([i for i, c in enumerate(chains) if pos[i] < len(c)])
        order.append(chains[k][pos[k]]); pos[k] += 1
    # Materialize into legal ops + utterance specs, skipping steps the FSM rejects.
    store: dict = {}
    specs, ops, next_id = [], [], len(commit_tasks) + 1
    names = {}
    def filler():
        for _ in range(_ri(rng, cfg['filler'])):
            specs.append({'speaker': rng.choice(people), 'kind': 'FILLER',
                          'spec': rng.choice(['Talks about {}.', 'Reacts briefly to the previous speaker, then mentions {}.', 'Asks a casual question about {} (not a request for action).', 'Shares an opinion on {}.']).format(rng.choice(D['topics'])) + ' No new tasks, promises, offers, or requests.'})
    lures = list(lure_tasks)
    for ev in order:
        filler()
        if lures and rng.random() < 0.35:
            t = lures.pop()
            specs.append({'speaker': rng.choice(people), 'kind': 'LURE',
                          'spec': f'Suggests that it might be nice if someone could {t} someday, but nobody takes it on '
                                  f'and the speaker does not volunteer. It must NOT sound like a request to a specific person or a promise.'})
        rec = store.get(ev['id'])
        ref = lambda r: (f'"{r.consequent}"' if rng.random() >= cfg['indirect'] else
                         f'the task "{r.consequent}"' + (f' (current deadline: {r.deadline})' if r.deadline else '') + ' [IN THE UTTERANCE refer to this task indirectly, without restating its wording, but unambiguously for listeners, e.g. by one distinctive object word or its current deadline; never mention a different deadline]')
        k = ev['kind']
        op = None
        if k in ('COMMIT', 'COMMIT_COND', 'COMMIT_TENT', 'REQUEST', 'OFFER'):
            base = {'id': ev['id'], 'debtor': ev['debtor'], 'creditor': ev['creditor'], 'consequent': ev['consequent'],
                    'antecedent': ev['antecedent'], 'deadline': ev['deadline']}
            when = f' {ev["deadline"]}' if ev['deadline'] else ''
            if k == 'REQUEST':
                op = {'op': 'REQUEST', **base}; spk = ev['creditor']
                spec = f'Asks {ev["debtor"]} to {ev["consequent"]}{when}. (Only asks; no answer in this line.)'
            elif k == 'OFFER':
                op = {'op': 'OFFER', **base}; spk = ev['debtor']
                spec = f'Offers to {ev["consequent"]}{when} for {ev["creditor"]}, if {ev["creditor"]} wants that. It is an offer, not yet a promise.'
            else:
                op = {'op': 'COMMIT', **base, 'strength': 'tentative' if k == 'COMMIT_TENT' else 'firm'}; spk = ev['debtor']
                if k == 'COMMIT_COND':
                    spec = f'Promises {ev["creditor"]} to {ev["consequent"]}{when}, but only if {ev["antecedent"]}.'
                elif k == 'COMMIT_TENT':
                    spec = f'Says they will try / hope to {ev["consequent"]}{when}, clearly hedged and not a firm promise, addressed to {ev["creditor"]}.'
                else:
                    spec = f'Clearly promises {ev["creditor"]} to {ev["consequent"]}{when}.'
        elif rec is None:
            continue
        elif k == 'ACCEPT':
            if ev.get('by_creditor'):
                spk = rec.creditor; spec = f'Accepts {rec.debtor}\'s offer about {ref(rec)}.'
            else:
                spk = rec.debtor; spec = f'Explicitly agrees to do {ref(rec)}.'
            op = {'op': 'ACCEPT', 'id': ev['id']}
        elif k == 'DECLINE':
            spk = rec.creditor if ev.get('by_creditor') else rec.debtor
            spec = f'Declines {ref(rec)} (politely refuses).'; op = {'op': 'DECLINE', 'id': ev['id']}
        elif k == 'REVISE_DEADLINE':
            new = rng.choice([d for d in DEADLINES if d != rec.deadline])
            spk = rec.debtor; spec = f'Says {ref(rec)} will now be done {new}' + (f' instead of {rec.deadline}.' if rec.deadline else '.')
            op = {'op': 'REVISE', 'id': ev['id'], 'field': 'deadline', 'value': new}
        elif k == 'DETACH':
            if not rec.antecedent:
                continue
            spk = rng.choice(people); spec = f'Reports that {rec.antecedent} has now happened (state it as a fact; do not mention the task).'
            op = {'op': 'DETACH', 'id': ev['id']}
        elif k == 'EXPIRE':
            if not rec.antecedent:
                continue
            spk = rng.choice(people); spec = f'Reports that it is now certain that it will NOT be the case that {rec.antecedent} (do not mention the task).'
            op = {'op': 'EXPIRE', 'id': ev['id']}
        elif k == 'DELEGATE':
            cand = [p for p in people if p not in (rec.debtor, rec.creditor)]
            if not cand:
                continue
            new = rng.choice(cand); nid = f'c{next_id}'
            spk = rng.choice([rec.debtor, rec.creditor])
            spec = f'Asks {new} to take over {ref(rec)} from {rec.debtor}. (No answer yet.)'
            op = {'op': 'DELEGATE', 'id': nid, 'replaces': ev['id'], 'debtor': new}
            try:
                apply(store, {**op, 'turn': len(specs), 'evidence': ['x']})
            except IllegalOp:
                continue
            next_id += 1
            specs.append({'speaker': spk, 'kind': 'EVENT', 'spec': spec, 'op': op})
            ops.append(op)
            if rng.random() < 0.75:
                filler()
                acc = {'op': 'ACCEPT', 'id': nid}
                apply(store, {**acc, 'turn': len(specs), 'evidence': ['x']})
                specs.append({'speaker': new, 'kind': 'EVENT', 'spec': f'Agrees to take over {ref(store[nid])} from {rec.debtor}.', 'op': acc})
                ops.append(acc)
            continue
        elif k == 'CANCEL':
            spk = rec.debtor; spec = f'Withdraws: says they will no longer do {ref(rec)}.'; op = {'op': 'CANCEL', 'id': ev['id']}
        elif k == 'DISCHARGE':
            spk = rec.debtor; spec = f'Reports that {ref(rec)} is now done.'; op = {'op': 'DISCHARGE', 'id': ev['id']}
        elif k == 'RELEASE':
            spk = rec.creditor; spec = f'Tells {rec.debtor} they no longer need to do {ref(rec)}.'; op = {'op': 'RELEASE', 'id': ev['id']}
        try:
            apply(store, {**op, 'turn': len(specs), 'evidence': ['x']})
        except IllegalOp:
            continue
        specs.append({'speaker': spk, 'kind': 'EVENT', 'spec': spec, 'op': op})
        ops.append(op)
    filler()
    for t in lures:
        specs.append({'speaker': rng.choice(people), 'kind': 'LURE',
                      'spec': f'Muses that someone could {t} at some point; nobody volunteers or is asked.'})
    for i, s in enumerate(specs):
        s['turn'] = i
        if 'op' in s:
            s['op'] = {**s['op'], 'turn': i}
    return {'id': sid, 'domain': 'synthetic', 'setting': domain, 'level': level, 'people': people,
            'specs': specs, 'gold_ops_unanchored': [s['op'] for s in specs if 'op' in s]}


RENDER_SYSTEM = ('You write realistic, natural multi-party meeting dialogue from a line-by-line script. '
                 'Follow each line\'s spec exactly and add nothing that changes who promised, asked, offered, '
                 'accepted, finished, or cancelled what. Do not use tools.')
RENDER_SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['utterances'],
                 'properties': {'utterances': {'type': 'array', 'items': {
                     'type': 'object', 'additionalProperties': False, 'required': ['turn', 'speaker', 'text', 'evidence'],
                     'properties': {'turn': {'type': 'integer'}, 'speaker': {'type': 'string'}, 'text': {'type': 'string'},
                                    'evidence': {'type': ['string', 'null']}}}}}}


def render_prompt(script: dict) -> str:
    lines = '\n'.join(f"[{s['turn']}] {s['speaker']} ({s['kind']}): {s['spec']}" for s in script['specs'])
    return (f"Setting: a {script['setting']} meeting with {', '.join(script['people'])}.\n"
            "Write exactly one utterance per script line, in order, with the given speaker. Make it sound like real "
            "people talking (varied phrasing, some hedges, interruptions, first names), 1-4 sentences each.\n"
            "Rules: EVENT lines must convey exactly the specified act and nothing more. FILLER and LURE lines must not "
            "contain any promise, offer, request to a specific person, acceptance, or completion report. Do not mention "
            "tasks in FILLER lines. When a spec says to refer to a task indirectly, do not restate the task wording.\n"
            "For every EVENT line, set `evidence` to a short exact substring (5-20 words) of your utterance that "
            "carries the act; for other lines set it to null.\n\nSCRIPT:\n" + lines)


def render_one(script: dict, out_dir: Path) -> dict:
    from .annotate import call_claude
    dest = out_dir / f"{script['id']}.json"
    if dest.exists():
        return json.loads(dest.read_text())
    import subprocess, tempfile, time
    prompt = render_prompt(script)
    cmd = ['claude', '-p', '--model', 'claude-opus-5-5', '--tools', '', '--output-format', 'json',
           '--json-schema', json.dumps(RENDER_SCHEMA), '--no-session-persistence', '--strict-mcp-config',
           '--setting-sources', '', '--system-prompt', RENDER_SYSTEM]
    for attempt in range(3):
        t0 = time.monotonic()
        with tempfile.TemporaryDirectory() as d:
            p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=1800, cwd=d)
        try:
            meta = json.loads(p.stdout); out = meta.get('structured_output') or json.loads(meta.get('result'))
            utts = out['utterances']
            if len(utts) == len(script['specs']):
                break
        except Exception:
            utts = None
    if not utts or len(utts) != len(script['specs']):
        return {'id': script['id'], 'error': 'render failed'}
    utterances, ops, problems = [], [], []
    for s, u in zip(script['specs'], utts):
        utterances.append({'turn': s['turn'], 'speaker': s['speaker'], 'text': u['text'].strip()})
        if 'op' in s:
            ev = u.get('evidence') or ''
            if not ev or ev.strip() not in u['text']:
                problems.append(f"turn {s['turn']}: evidence not exact")
                ev = u['text'].strip()[:200]
            ops.append({**s['op'], 'evidence': [ev.strip()]})
    store, errs = validate_log(ops, utterances)
    conv = {'id': script['id'], 'domain': 'synthetic', 'tier': 'C', 'setting': script['setting'], 'level': script['level'],
            'split': 'dev' if int(hashlib.sha256(script['id'].encode()).hexdigest(), 16) % 4 == 0 else 'test',
            'reference_summary': None, 'utterances': utterances,
            'gold': {'participants': [{'speaker': p, 'name_or_role': p, 'evidence': p} for p in script['people']],
                     'ops': ops, 'final_state': state_as_json(store), 'validator_errors': errs},
            'render': {'model': 'claude-opus-5-5', 'seconds': time.monotonic() - t0, 'cost_usd': meta.get('total_cost_usd'),
                       'problems': problems}, 'script': script}
    out_dir.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(conv, ensure_ascii=False, indent=1))
    return conv


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('sample'); s.add_argument('--n', type=int, default=360); s.add_argument('--out', required=True)
    r = sub.add_parser('render'); r.add_argument('--scripts', required=True); r.add_argument('--out-dir', required=True)
    r.add_argument('--workers', type=int, default=6); r.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()
    if a.cmd == 'sample':
        rng = random.Random(848)
        levels = ['easy', 'medium', 'hard']
        scripts = [sample_script(rng, levels[i % 3], f'syn2_{i:04d}') for i in range(a.n)]
        Path(a.out).write_text(json.dumps(scripts, ensure_ascii=False, indent=1))
        import statistics as st
        for lv in levels:
            xs = [x for x in scripts if x['level'] == lv]
            print(lv, len(xs), 'turns median', st.median(len(x['specs']) for x in xs),
                  'ops median', st.median(len(x['gold_ops_unanchored']) for x in xs))
    else:
        scripts = json.loads(Path(a.scripts).read_text())
        if a.limit:
            scripts = scripts[:a.limit]
        out = Path(a.out_dir)
        with cf.ThreadPoolExecutor(a.workers) as ex:
            for conv in ex.map(lambda sc: render_one(sc, out), scripts):
                print('RENDERED', conv['id'], conv.get('error') or len(conv['utterances']), flush=True)


if __name__ == '__main__':
    main()
