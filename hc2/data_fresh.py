"""Tier E: fresh held-out MeetingBank items from meetings unused by tiers A/B, oversampling plan revisions.

Pool = same candidate pool as hc2.data_meetingbank. Excludes every meeting in tier A or B. Items with
chars above the tier B 90th percentile are dropped. Score = revision-cue matches per 1,000 characters
(+ commitment cue_score/1000 words as a small additive term). 75% drawn proportional to (rev_score + 0.5*... see
WEIGHT), 25% uniform; at most one item per meeting; fixed seed. All items split='test'.
This does not touch tier A/B files or their sampling path.

Usage: python3 -m hc2.data_fresh <meetingbank_dir> data
"""
import hashlib
import json
import random
import re
import sys
from pathlib import Path

from hc2 import data_meetingbank as mb

SEED = 8480
N = 60
REV_CUES = [
    r"\binstead\b", r"\bpush(?:ed|ing)? (?:it )?back\b", r"\bmove(?:d)? (?:it|this|that) (?:to|until|out)\b",
    r"\bpostpone[ds]?\b", r"\bpostponement\b", r"\bcontinue[ds]? (?:this|the|it)\b", r"\bcontinuance\b",
    r"\bamend(?:ed|ing|ment|ments)?\b", r"\bfriendly amendment\b", r"\bsubstitute motion\b",
    r"\bwithdr(?:aw|awn|awing|ew)\b", r"\btake (?:it )?over\b", r"\bhand(?:ed|ing)? (?:it )?off\b",
    r"\bno longer\b", r"\bchange the date\b", r"\bextend(?:ed|ing)?\b", r"\bextension\b", r"\brather than\b",
]
REV_RE = [re.compile(c, re.I) for c in REV_CUES]


def rev_score(text: str) -> float:
    return 1000.0 * sum(len(r.findall(text)) for r in REV_RE) / max(1, len(text))


def weight(x):
    # revision-cue density dominates; commitment-cue density (per 1k words) enters at 1/10 scale; floor keeps all items eligible
    return x['rev_score'] + 0.1 * x['cue_score'] + 0.1


def main(root, out):
    root, out = Path(root), Path(out)
    used = set()
    chars = []
    for t in 'AB':
        rows = json.loads((out / f'meetingbank_tier{t}.json').read_text())
        used |= {r['meeting'] for r in rows}
        if t == 'B':
            chars = sorted(r['chars'] for r in rows)
    cap = chars[int(0.9 * len(chars))]
    pool = mb.build_pool(root)
    cand = [p for p in pool if p['meeting'] not in used and p['chars'] <= cap]
    for p in cand:
        p['rev_text'] = '\n'.join(t['text'] for t in p['turns'])
        p['rev_score'] = rev_score(p['rev_text'])
    rng = random.Random(SEED)
    chosen = []
    def take(k, sampler, label):
        nonlocal cand
        for _ in range(k):
            if not cand:
                break
            x = sampler()
            x['selection'] = label
            cand = [c for c in cand if c['meeting'] != x['meeting']]
            chosen.append(x)
    def wsamp():
        return cand[rng.choices(range(len(cand)), weights=[weight(c) for c in cand])[0]]
    nw = round(0.75 * N)
    take(nw, wsamp, 'rev_weighted')
    take(N - nw, lambda: rng.choice(cand), 'uniform')
    convs = []
    for p in chosen:
        c = mb.to_conversation(p, 'E')
        c['id'] = 'mbE_' + hashlib.sha256(p['uid'].encode()).hexdigest()[:8]
        c['split'] = 'test'
        c['rev_score'] = round(p['rev_score'], 3)
        convs.append(c)
    (out / 'meetingbank_tierE.json').write_text(json.dumps(convs, ensure_ascii=False, indent=1))
    sel = {'seed': SEED, 'n': N, 'chars_cap_tierB_p90': cap, 'n_excluded_meetings': len(used),
           'n_candidates_after_filter': None, 'rev_cues': REV_CUES,
           'weight': 'rev_score + 0.1*cue_score + 0.1', 'items': [
               {'id': c['id'], 'source_uid': c['source_uid'], 'meeting': c['meeting'], 'selection': c['selection'],
                'rev_score': c['rev_score'], 'cue_score': c['cue_score'], 'chars': c['chars']} for c in convs]}
    (out / 'tierE_selection.json').write_text(json.dumps(sel, indent=1))
    print(len(convs), 'cap', cap, 'median chars', sorted(c['chars'] for c in convs)[len(convs) // 2],
          'weighted', sum(c['selection'] == 'rev_weighted' for c in convs))




# ---------------------------------------------------------------------------------------------
# Tier F: model-screened. Candidates = all pool items (several per meeting allowed) from meetings
# not in tiers A, B or E, same char cap. Screen with Codex (no gold, never an answer source),
# keep items whose screen says the plan changes inside the excerpt.
# ---------------------------------------------------------------------------------------------
SEED_F = 8481
SCREEN_PROMPT = """Below is an excerpt of a city council meeting (one agenda item), with numbered turns.
Decide:
- has_commitment: does somebody within this excerpt take on, or get asked to take on, a task (a commitment or request to do something)?
- plan_changes: AND does that plan later change inside the excerpt? Count: a deadline moved, the task handed to someone else, withdrawn or cancelled, declined after being asked, released, a condition failing, or the content of the commitment amended. Routine approvals, votes, or simply scheduling a later report do NOT count as changes.
Return JSON: has_commitment (bool), plan_changes (bool), n_changes (int, number of distinct changes), evidence_turns (list of turn numbers showing the change), summary (one sentence).

TRANSCRIPT:
"""
SCREEN_SCHEMA = {'type': 'object', 'additionalProperties': False,
                 'required': ['has_commitment', 'plan_changes', 'n_changes', 'evidence_turns', 'summary'],
                 'properties': {'has_commitment': {'type': 'boolean'}, 'plan_changes': {'type': 'boolean'},
                                'n_changes': {'type': 'integer'}, 'evidence_turns': {'type': 'array', 'items': {'type': 'integer'}},
                                'summary': {'type': 'string'}}}


def candidates_F(root, out):
    out = Path(out)
    used = set()
    for f in ('meetingbank_tierA.json', 'meetingbank_tierB.json', 'meetingbank_tierE.json'):
        used |= {r['meeting'] for r in json.loads((out / f).read_text())}
    chars = sorted(r['chars'] for r in json.loads((out / 'meetingbank_tierB.json').read_text()))
    cap = chars[int(0.9 * len(chars))]
    cand = [p for p in mb.build_pool(Path(root)) if p['meeting'] not in used and p['chars'] <= cap]
    return cand, cap


def _screen_one(conv, cache_dir):
    import subprocess, tempfile, os
    dest = cache_dir / f"{conv['id']}.json"
    if dest.exists():
        return json.loads(dest.read_text())
    text = '\n'.join(f"[{u['turn']}] {u['speaker']}: {u['text']}" for u in conv['utterances'])
    res = None
    for attempt in range(3):
        with tempfile.TemporaryDirectory() as d:
            sch = Path(d) / 's.json'; sch.write_text(json.dumps(SCREEN_SCHEMA)); o = Path(d) / 'o.json'
            cmd = ['codex', 'exec', '-m', 'gpt-6-sol', '-c', 'model_reasoning_effort=medium', '--sandbox', 'read-only',
                   '--skip-git-repo-check', '--ephemeral', '-C', d, '--output-schema', str(sch), '-o', str(o), '-']
            try:
                subprocess.run(cmd, input=SCREEN_PROMPT + text, capture_output=True, text=True, timeout=1200)
                if o.exists() and o.read_text().strip():
                    res = json.loads(o.read_text()); break
            except Exception:
                pass
    if res is None:
        return {'id': conv['id'], 'error': True}
    res['id'] = conv['id']
    dest.write_text(json.dumps(res))
    return res


def screen_F(root, out, workers=12):
    from concurrent.futures import ThreadPoolExecutor
    out = Path(out)
    cand, cap = candidates_F(root, out)
    convs = []
    for p in cand:
        p['selection'] = 'screen'
        c = mb.to_conversation(p, 'F')
        c['id'] = 'mbF_' + hashlib.sha256(p['uid'].encode()).hexdigest()[:8]
        c['split'] = 'test'
        convs.append(c)
    cache = out.parent / 'annotations' / 'screen_F'; cache.mkdir(parents=True, exist_ok=True)
    print('candidates', len(convs), 'cap', cap, flush=True)
    with ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(lambda c: _screen_one(c, cache), convs))
    ok = {r['id']: r for r in res if not r.get('error')}
    print('screened', len(ok), 'failed', len(res) - len(ok), flush=True)
    pos = [c for c in convs if ok.get(c['id'], {}).get('plan_changes')]
    rng = random.Random(SEED_F)
    key = lambda c: (-ok[c['id']]['n_changes'], rng.random())
    chosen = sorted(pos, key=key)[:70]
    note = f'{len(pos)} screen-positive'
    if len(pos) < 25:
        rest = [c for c in convs if c['id'] in ok and c not in pos]
        rest.sort(key=lambda c: (-len(ok[c['id']]['evidence_turns']), rng.random()))
        chosen += rest[:25 - len(pos)]
        note += f'; padded to {len(chosen)} by evidence-turn count'
    for c in chosen:
        c['screen'] = {k: ok[c['id']][k] for k in ('plan_changes', 'n_changes', 'evidence_turns', 'summary')}
    (out / 'meetingbank_tierF.json').write_text(json.dumps(chosen, ensure_ascii=False, indent=1))
    sel = {'seed': SEED_F, 'chars_cap': cap, 'n_candidates': len(convs), 'n_failed_screen': len(res) - len(ok),
           'note': note, 'screen_model': 'codex gpt-6-sol, reasoning medium', 'prompt': SCREEN_PROMPT,
           'selected': [c['id'] for c in chosen],
           'screens': [{**r, 'source_uid': next(c['source_uid'] for c in convs if c['id'] == r['id']),
                        'selected': r['id'] in {c['id'] for c in chosen}} for r in res]}
    (out / 'tierF_selection.json').write_text(json.dumps(sel, indent=1))
    print(note, 'selected', len(chosen))


if __name__ == '__main__':
    if len(sys.argv) > 3 and sys.argv[3] == 'F':
        screen_F(*sys.argv[1:3])
    else:
        main(*sys.argv[1:3])
