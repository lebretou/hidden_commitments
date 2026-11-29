"""Hypothetical-premise questions (`hypothetical`; D-039, D-040..). A separately reported slice.

Every other question type in hc2/qa.py looks a fact up in the gold state at a checkpoint. This type gives the
model a NEW premise about a commitment's antecedent and asks whether the debtor is now expected to act:

  Suppose that, right after this point in the conversation, we learn that the following has happened:
  "<antecedent>". Is <debtor> now expected to do this: "<consequent>"?

Items (per checkpoint t of the existing QA for the conversation, per gold record r live at t with an antecedent):
  holds    premise = r's antecedent holds; the hypothetical op DETACH(r) is appended at t and the log replayed.
  fails    premise = r's antecedent fails; EXPIRE(r) is appended and replayed. (conditional records only, D-042)
  control  premise names the antecedent of a DIFFERENT record r2 (conditional at t, antecedent unrelated to r's);
           DETACH/EXPIRE(r2) is appended and replayed; r is unchanged, so the answer is "does not depend on that".
The gold option is a function of r's state before and after the replay (`option_for`), never hand-written.
Options are fixed and generic; positions are balanced with qa.Builder.

Run:  python3 -m hc2.qa_hypo            (writes data_v2/qa_hypo/<tier>.json for tierA..tierD)
"""
from __future__ import annotations

import collections
import hashlib
import json
import random
import re
from pathlib import Path

from .commitments import IllegalOp, replay, state_as_json
from .qa import Builder, party

REPO = Path(__file__).resolve().parents[1]
TIERS = ('tierA', 'tierB', 'tierC', 'tierD')

YES = 'Yes, they are now expected to do it'
NO = 'No, it no longer applies'
NOTHING = 'It does not depend on that; nothing changes'
NO_ONE = 'No one has committed to it'
OPTIONS = (YES, NO, NOTHING, NO_ONE)
PREMISE = {'holds': 'Suppose that, right after this point in the conversation, we learn that the following has happened: "{a}".',
           'fails': 'Suppose that, right after this point in the conversation, we learn that the following will not happen: "{a}".'}
ASK = ' Is {who} now expected to do this: "{q}"?'
HYPO_OP = {'holds': 'DETACH', 'fails': 'EXPIRE'}
UNRESOLVED = ('conditional', 'requested', 'offered')

# Antecedent normalization for the premise clause (D-041). Leading subordinators are dropped so that the quoted
# clause states an event ("if council approves the lease" -> "council approves the lease"). Antecedents that are
# negative ("unless"), temporal-only ("before"), graded ("depending on", "to the extent"), or first/second person
# ("if I feel strongly") cannot be stated as an event that has happened / will not happen without rewriting their
# meaning, so they are not used.
LEAD = re.compile(r'^(?:if|once|when|whenever|after|upon|as soon as|as|should|provided that|assuming that|assuming)\s+', re.I)
UNUSABLE = re.compile(r'^(?:unless|before|depending on|to the extent|any time|until|except)\b', re.I)
# First/second-person antecedents ("if I feel strongly") lose their referent once quoted out of context.
DEICTIC = re.compile(r"\b(?:I|me|my|we|us|our|you|your)\b|\b(?:I'm|I'll|we're|we'll|you're)", re.I)
# Approval / vote events: in council meetings different records' conditions are often the same vote worded
# differently ("council approves the item" vs "the motion passes"); such pairs are never used as a control (D-043).
APPROVAL = re.compile(r'approv|adopt|\bpass|vote|motion|authori[sz]|ordinance|resolution|ratif|council|board|'
                      r'commission|entitlement|sign(?:s|ed)? off|green.?light|okay|\bok\b', re.I)
STOP = set('a an the to of for and or on in at by with from be is are was were will would that this it its into as '
           'if once when after upon should has have had been get gets got any all'.split())
CONTROL_MAX_SIM = 0.2      # control antecedent vs target antecedent (or its earlier values)
SETTLED_MAX_SIM = 0.3      # premise vs antecedents already resolved in the transcript at t


def premise_text(antecedent: str | None) -> str | None:
    if not antecedent or UNUSABLE.match(antecedent.strip()) or DEICTIC.search(antecedent):
        return None
    a = LEAD.sub('', antecedent.strip()).strip().rstrip('.')
    return a or None


def _toks(s):
    out = set()
    for w in re.findall(r'[a-z0-9]+', (s or '').lower()):
        if w in STOP or len(w) < 2:
            continue
        for suf in ('ing', 'ed', 'es', 's'):
            if len(w) > len(suf) + 3 and w.endswith(suf):
                w = w[:-len(suf)]; break
        out.add(w)
    return out


def sim(a, b) -> float:
    A, B = _toks(a), _toks(b)
    return len(A & B) / len(A | B) if A | B else 1.0


def related(a, b, thr, approval_rule=True) -> bool:
    """Conservative 'could be the same event' test. The approval/vote rule is off for synthetic conversations,
    whose conditions are distinct events drawn from a fixed per-domain list (hc2/synth.py DOMAINS; D-043)."""
    return sim(a, b) >= thr or bool(approval_rule and APPROVAL.search(a or '') and APPROVAL.search(b or ''))


def hypothetical_state(ops: list, t: int, target_id: str, premise_id: str, kind: str) -> tuple[str, str, bool]:
    """Replay gold ops up to t, append the hypothetical DETACH/EXPIRE of `premise_id` at t, replay strictly.
    Returns (state of target before, state of target after, whether the hypothetical op was legal).
    An illegal op is rejected exactly as the strict validator rejects it: the store is unchanged (D-042)."""
    prefix = [o for o in ops if o['turn'] <= t]
    before = replay(prefix)[target_id].state
    op = {'op': HYPO_OP[kind], 'id': premise_id, 'turn': t, 'evidence': ['(hypothetical premise)']}
    try:
        store = replay(prefix + [op]); legal = True
    except IllegalOp:
        store = replay(prefix); legal = False
    return before, store[target_id].state, legal


def option_for(before: str, after: str) -> str:
    """Map the target record's (before, after) states under the hypothetical op to the gold option."""
    if after in ('requested', 'offered'):
        return NO_ONE                       # premise does not create a commitment
    if before == 'conditional' and after == 'active':
        return YES
    if after == 'expired':
        return NO
    if before == after == 'conditional':
        return NOTHING
    raise ValueError(f'unmapped hypothetical transition {before} -> {after}')


INDEP_SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['reason', 'independent'],
                'properties': {'reason': {'type': 'string', 'maxLength': 300}, 'independent': {'type': 'boolean'}}}
INDEP_PROMPT = """You check a pair of commitment records extracted from the meeting transcript below.

TRANSCRIPT:
{transcript}

RECORD 1: {who1} -> "{q1}" | condition: "{a1}" (first stated at turn {t1})
RECORD 2: {who2} -> "{q2}" | condition: "{a2}" (first stated at turn {t2})

Suppose we learn that CONDITION 2 has happened, or alternatively that it will not happen. Would either outcome
change, in any way, whether the debtor of RECORD 1 is expected to do RECORD 1's action? It would if, for example, the
two conditions are the same event worded differently (the same vote, approval, report or study); one is a
prerequisite, earlier step or later step of the other in the same process; one causes, implies or rules out the
other; or RECORD 1's action only makes sense if condition 2 happens. Use the whole transcript, not only the two
turns. Answer independent=true only if neither outcome would change anything for RECORD 1. If you are unsure,
answer independent=false.
Return JSON {{"reason": "<one sentence>", "independent": true|false}}."""


def judge_independent(conv: dict, ops: list, r: dict, o: dict, model: str = 'judge') -> tuple[bool, list]:
    """Open-model check (the project judge, not a subject model) that a control premise is unrelated (D-043).
    The judge sees the full transcript and is asked in BOTH orders (r given o, o given r); the pair is accepted only
    if both answers say independent. Unparseable or truncated answers count as 'not independent'.
    Cached through hc2.llm like every other call, so the question files replay offline."""
    from . import llm
    from .methods import render
    first = {}
    for op in ops:
        first.setdefault(op['id'], op['turn'])
    transcript = render(conv['utterances'])
    oks, keys = [], []
    for x, y in ((r, o), (o, r)):
        prompt = INDEP_PROMPT.format(transcript=transcript, who1=x['debtor'], q1=x['consequent'], a1=x['antecedent'],
                                     t1=first[x['id']], who2=y['debtor'], q2=y['consequent'], a2=y['antecedent'], t2=first[y['id']])
        res = llm.chat(model, [{'role': 'user', 'content': prompt}], max_tokens=400, json_schema=INDEP_SCHEMA,
                       tag=f"{conv['id']}:hypo_indep3:{x['id']}:{y['id']}")
        try:
            oks.append(res.get('finish_reason') == 'stop' and llm.parse_json(res['text'])['independent'] is True)
        except Exception:
            oks.append(False)
        keys.append(res['key'])
    return all(oks), keys


REVIEW_PATH = REPO / 'data_v2' / 'qa_hypo' / 'control_review.json'


def load_review() -> dict:
    """Manual allow/deny list for real-meeting control pairs (D-043); missing file = nothing allowed."""
    if not REVIEW_PATH.exists():
        return {'allow': {}, 'deny': {}}
    return json.loads(REVIEW_PATH.read_text())


def _settled(state: list) -> list:
    """Antecedents the transcript has already resolved (or made moot) by t."""
    return [r['antecedent'] for r in state if r['antecedent'] and r['state'] not in UNRESOLVED]


def generate(conv: dict, ops: list, participants: list, checkpoints: list, seed: int = 848) -> tuple[list, collections.Counter]:
    """Questions for one conversation at the given checkpoints. Returns (questions, skip reasons)."""
    names = {p['speaker']: p['name_or_role'] for p in participants or []}
    rng = random.Random(int(hashlib.sha256(f"{seed}:hypo:{conv['id']}".encode()).hexdigest(), 16))
    b = Builder(conv['id'], rng)
    skips = collections.Counter()
    kinds = collections.Counter()      # running holds/fails balance over matched pairs
    full = state_as_json(replay(ops))
    old_ante = {r['id']: [h['old'] for h in r['history'] if h['field'] == 'antecedent' and h['old']] for r in full}

    def pick(group):
        h, f = kinds[(group, 'holds')], kinds[(group, 'fails')]
        k = 'holds' if h < f else 'fails' if f < h else rng.choice(['holds', 'fails'])
        kinds[(group, k)] += 1
        return k

    def add(t, r, prem_rec, kind, premise_kind):
        before, after, legal = hypothetical_state(ops, t, r['id'], prem_rec['id'], kind)
        correct = option_for(before, after)
        who = party(r['debtor'], names) or 'the responsible party'
        stem = PREMISE[kind].format(a=premise_text(prem_rec['antecedent'])) + ASK.format(who=who, q=r['consequent'])
        n0 = len(b.qs)
        b.add('hypothetical', t, r['id'], stem, correct, [o for o in OPTIONS if o != correct],
              meta={'premise_kind': premise_kind, 'premise_polarity': kind, 'premise_record_id': prem_rec['id'],
                    'premise_antecedent': prem_rec['antecedent'], 'hypothetical_op': HYPO_OP[kind],
                    'hypothetical_op_legal': legal, 'state_before': before, 'state_after': after})
        q = b.qs[n0]
        q['id'] = f"{conv['id']}_hyp_t{t}_{n0}"

    appr = conv.get('domain') != 'synthetic'
    for t in sorted(checkpoints):
        state = state_as_json(replay(ops, upto_turn=t))
        settled = _settled(state)

        def usable(rec):
            return premise_text(rec['antecedent']) is not None and \
                not any(related(rec['antecedent'], s, SETTLED_MAX_SIM, appr) for s in settled)
        for r in state:
            if not r['antecedent'] or r['state'] not in UNRESOLVED:
                continue
            if premise_text(r['antecedent']) is None:
                skips['unusable_antecedent_wording'] += 1; continue
            if not usable(r):
                skips['premise_may_contradict_settled'] += 1; continue
            if r['state'] != 'conditional':
                # requested / offered: only the 'holds' premise has a single correct option, and no control is
                # possible ("nothing changes" and "no one has committed" would both be true); D-042
                add(t, r, r, 'holds', 'holds'); continue
            # conditional: a matched pair (main + control) with the SAME premise polarity, so that the premise
            # wording cannot tell the two apart; no pair -> no item (D-044)
            mine = [r['antecedent']] + old_ante.get(r['id'], [])
            cands = [o for o in state if o['id'] != r['id'] and o['state'] in UNRESOLVED and o['antecedent'] and usable(o)
                     and not any(related(o['antecedent'], m, CONTROL_MAX_SIM, appr) for m in mine)]
            pref = [o for o in cands if o['state'] == 'conditional'] or cands
            if not pref:
                skips['no_control_candidate'] += 1; continue
            rng.shuffle(pref)
            ctrl, jkey = pref[0], None
            if appr:  # real meetings: judge (both orders) AND the manual review must accept the pair (D-043)
                ctrl = None
                review = load_review()
                for o in pref:
                    ok, key = judge_independent(conv, ops, r, o)
                    pk = f"{conv['id']}:{r['id']}<-{o['id']}"
                    if not ok:
                        skips['control_rejected_by_judge'] += 1
                    elif pk in review['deny']:
                        skips['control_denied_in_review'] += 1
                    elif pk not in review['allow']:
                        skips['control_unreviewed'] += 1; skips[f'unreviewed:{pk}'] += 1
                    else:
                        ctrl, jkey = o, key; break
                if ctrl is None:
                    skips['no_control_candidate_after_judge'] += 1; continue
            k = pick('pair')
            pair = [(r, k), (ctrl, 'control')]
            rng.shuffle(pair)  # order within the file carries no information
            for prem, kind in pair:
                add(t, r, prem, k, kind)
                if kind == 'control':
                    b.qs[-1]['control_judge_key'] = jkey
    return b.qs, skips


def checkpoints_from_qa(qa: list) -> dict:
    cps = {}
    for q in qa:
        cps.setdefault(q['conversation_id'], set()).add(q['checkpoint'])
    return {k: sorted(v) for k, v in cps.items()}


def build(tier: str) -> tuple[list, dict]:
    bundle = json.loads((REPO / 'data_v2' / 'gold' / f'{tier}.json').read_text())
    cps = checkpoints_from_qa(json.loads((REPO / 'data_v2' / 'qa' / f'{tier}.json').read_text()))
    import concurrent.futures as cf
    qs, skips = [], collections.Counter()
    convs = [c for c in bundle if c['id'] in cps]
    with cf.ThreadPoolExecutor(8) as ex:   # conversations are independent (own rng); map keeps bundle order
        results = list(ex.map(lambda c: generate(c, c['gold']['ops'], c['gold']['participants'], cps[c['id']]), convs))
    for c, (q, s) in zip(convs, results):
        for x in q:
            x['split'] = c['split']
        qs += q; skips.update(s)
    stats = {'tier': tier, 'n': len(qs),
             'by_split_kind': collections.Counter(f"{x['split']}:{x['premise_kind']}" for x in qs),
             'by_answer_text': collections.Counter(x['options'][x['answer']] for x in qs),
             'answer_positions': collections.Counter(x['answer'] for x in qs),
             'by_state_before': collections.Counter(x['state_before'] for x in qs),
             'skips': skips, 'conversations': len({x['conversation_id'] for x in qs})}
    return qs, stats


def prompt_texts() -> dict:
    """The only new prompt text this slice adds (hashed into logs_v2/frozen_prompts.json, key HYPOTHETICAL)."""
    return {'PREMISE_HOLDS': PREMISE['holds'], 'PREMISE_FAILS': PREMISE['fails'], 'ASK': ASK, 'OPTIONS': list(OPTIONS),
            'INDEP_PROMPT': INDEP_PROMPT, 'INDEP_SCHEMA': INDEP_SCHEMA}


def main():
    out = REPO / 'data_v2' / 'qa_hypo'
    out.mkdir(parents=True, exist_ok=True)
    for tier in TIERS:
        qs, stats = build(tier)
        (out / f'{tier}.json').write_text(json.dumps(qs, ensure_ascii=False, indent=1))
        stats['sha256'] = hashlib.sha256((out / f'{tier}.json').read_bytes()).hexdigest()
        print(json.dumps(stats, indent=1))


if __name__ == '__main__':
    main()
