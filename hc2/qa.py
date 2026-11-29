"""Checkpoint selection and question generation from gold commitment state (docs/FORMALISM.md §6).

Questions are a deterministic function of (conversation, gold ops, participants, seed). Distractors
come only from the same conversation (or, for `absent` questions, from a consequent in another
conversation of the same tier). The correct option's position is balanced by construction. The
questions-only control should therefore be near chance; we report it rather than assume it.
"""
from __future__ import annotations

import hashlib
import random

from .commitments import replay, state_as_json

STATUS_TEXT = {
    'requested': 'It was asked of them, but they have not accepted it',
    'offered': 'They offered it, but the offer has not been accepted',
    'conditional': 'They committed, but only if a stated condition is met (not met yet)',
    'active': 'They committed, and it is still outstanding',
    'discharged': 'It was reported as done',
    'cancelled': 'They withdrew from it',
    'released': 'The party it was owed to let them off',
    'expired': 'It no longer applies because its condition failed',
    'violated': 'It was reported as missed',
    'declined': 'They refused it',
    'delegated': 'It was handed over to someone else, who accepted',
}
STATUS_NEIGHBORS = ['requested', 'conditional', 'active', 'discharged', 'cancelled', 'delegated', 'offered', 'expired']
NOT_YET = 'Nothing about this has come up in the conversation so far'
NO_CONDITION = 'No condition was attached'
NO_TIME = 'No time was stated'
NO_OWNER = 'No one has accepted responsibility for it yet'
STATUS_STEM = 'At this point in the conversation, what is the status of this item for {who}: "{q}"?'


def party(p, names):
    if not p:
        return None
    if p in names:
        return f'{p} ({names[p]})'
    return p


def chunk_ends(utterances: list, chunk_chars: int = 2500, max_utts: int = 12) -> list:
    """Fixed, label-independent chunk boundaries (last turn of each chunk). Shared with hc2.methods."""
    ends, size, n = [], 0, 0
    for u in utterances:
        size += len(u['text']); n += 1
        if size >= chunk_chars or n >= max_utts or u['turn'] == len(utterances) - 1:
            ends.append(u['turn']); size = 0; n = 0
    return ends


def choose_checkpoints(ops: list, n_turns: int, max_interior: int = 2, allowed: list | None = None) -> list:
    """Final turn plus up to `max_interior` interior checkpoints placed just before state changes.
    With `allowed` (fixed chunk ends), each interior checkpoint snaps to the last allowed turn before the change,
    so checkpoint positions never require label-dependent chunking."""
    last = n_turns - 1
    if not ops:
        return [last]
    first = min(o['turn'] for o in ops)
    creating = {'COMMIT', 'REQUEST', 'OFFER', 'DELEGATE'}
    raw = {o['turn'] - 1 for o in ops if o['op'] not in creating and o['turn'] - 1 >= first}
    if allowed is not None:
        al = sorted(allowed)
        raw = {max([a for a in al if a <= k], default=-1) for k in raw}
        raw = {k for k in raw if k >= first}
    cand = sorted(raw - {last})
    if not cand:
        ct = sorted(o['turn'] for o in ops if o['op'] in creating)
        mid = ct[len(ct) // 2]
        if allowed is not None:
            mid = max([a for a in sorted(allowed) if a <= mid], default=-1)
        cand = [mid] if first <= mid < last and any(t > mid for t in ct) else []
    if len(cand) > max_interior:
        step = len(cand) / max_interior
        cand = [cand[int(i * step + step / 2)] for i in range(max_interior)]
    return cand + [last]


class Builder:
    def __init__(self, conv_id, rng):
        self.conv_id = conv_id; self.rng = rng; self.qs = []; self.slot = rng.randrange(4)

    def add(self, qtype, checkpoint, record_id, stem, correct, distractors, optional=(), meta=None):
        """`distractors` are always included (if distinct); `optional` fills up to 3 distractors at random."""
        seen = {correct.lower()}; req, opt = [], []
        for pool, out in ((distractors, req), (optional, opt)):
            for d in pool:
                if d and d.lower() not in seen:
                    seen.add(d.lower()); out.append(d)
        self.rng.shuffle(opt)
        ds = (req + opt)[:3]
        if len(ds) < 2:
            return  # not enough in-conversation distractors; skip rather than invent
        self.rng.shuffle(ds)
        n = len(ds) + 1
        pos = self.slot % n; self.slot += 1
        opts = ds[:pos] + [correct] + ds[pos:]
        letters = 'ABCD'[:n]
        qid = f'{self.conv_id}_t{checkpoint}_{len(self.qs)}'
        self.qs.append({'id': qid, 'conversation_id': self.conv_id, 'checkpoint': checkpoint, 'type': qtype,
                        'record_id': record_id, 'text': stem, 'options': dict(zip(letters, opts)),
                        'answer': letters[pos], 'n_options': n, **(meta or {})})


def generate(conv: dict, ops: list, participants: list, foreign_consequents: list, seed: int = 848,
             max_per_checkpoint: int = 14) -> list:
    names = {p['speaker']: p['name_or_role'] for p in participants or []}
    rng = random.Random(int(hashlib.sha256(f"{seed}:{conv['id']}".encode()).hexdigest(), 16))
    b = Builder(conv['id'], rng)
    n_turns = len(conv['utterances'])
    full = state_as_json(replay(ops))
    all_debtors = [party(r['debtor'], names) for r in full if r['debtor']]
    all_creditors = [party(r['creditor'], names) for r in full if r['creditor']]
    speakers_named = [party(s, names) for s in names]
    all_ante = [r['antecedent'] for r in full if r['antecedent']] + \
               [h['old'] for r in full for h in r['history'] if h['field'] == 'antecedent' and h['old']]
    all_deadlines = [r['deadline'] for r in full if r['deadline']] + \
                    [h['old'] for r in full for h in r['history'] if h['field'] == 'deadline' and h['old']]

    for t in choose_checkpoints(ops, n_turns, allowed=chunk_ends(conv['utterances'])):
        start = len(b.qs)
        state = state_as_json(replay(ops, upto_turn=t))
        live_ids = {r['id'] for r in state}
        for r in state:
            who = party(r['debtor'], names) or 'the responsible party'
            q = r['consequent']
            # status (same wording as the negative probes below, so the question alone cannot reveal which is which)
            traj = [s for _, s in r['states'][:-1]]
            core = [NOT_YET] + [STATUS_TEXT[s] for s in ('active', 'requested') if s != r['state']]
            rest = [STATUS_TEXT[s] for s in traj if s != r['state']] + \
                   [STATUS_TEXT[s] for s in rng.sample(STATUS_NEIGHBORS, len(STATUS_NEIGHBORS)) if s != r['state']]
            b.add('status', t, r['id'], STATUS_STEM.format(who=who, q=q), STATUS_TEXT[r['state']], core, rest)
            # owner
            if r['state'] not in ('delegated', 'declined', 'requested', 'offered') and r['debtor']:
                prev = [party(h['old'], names) for h in r['history'] if h['field'] == 'debtor']
                if r['replaces']:
                    old = next((x for x in full if x['id'] == r['replaces']), None)
                    prev += [party(old['debtor'], names)] if old else []
                b.add('owner', t, r['id'], f'Who is currently responsible for this: "{q}"?', who, [NO_OWNER] + prev,
                      [party(r['creditor'], names)] + all_debtors + all_creditors + speakers_named)
            # condition
            if r['state'] not in ('requested',):
                correct = r['antecedent'] or NO_CONDITION
                ds = [h['old'] for h in r['history'] if h['field'] == 'antecedent' and h['old']] + \
                     ([NO_CONDITION] if r['antecedent'] else []) + all_ante
                b.add('condition', t, r['id'], f'What condition, if any, applies to {who} doing this: "{q}"?', correct, ds)
            # condition resolution / counterfactual
            if r['antecedent'] and r['state'] in ('conditional', 'active', 'expired', 'discharged'):
                detached = any(s == 'active' for _, s in r['states']) and r['states'][0][1] == 'conditional'
                status = {'conditional': 'Not yet; it is still open', 'expired': 'No; it failed'}.get(
                    r['state'], 'Yes, it has been met' if detached else 'Not yet; it is still open')
                b.add('condition_resolution', t, r['id'],
                      f'For {who}\'s item "{q}", has its condition ("{r["antecedent"]}") been met?',
                      status, ['Yes, it has been met', 'Not yet; it is still open', 'No; it failed',
                               'There was never a condition'])
            # deadline
            if r['deadline'] or any(h['field'] == 'deadline' for h in r['history']) or all_deadlines:
                correct = r['deadline'] or NO_TIME
                ds = [h['old'] for h in r['history'] if h['field'] == 'deadline' and h['old']] + \
                     ([NO_TIME] if r['deadline'] else []) + all_deadlines
                b.add('deadline', t, r['id'], f'By when is this expected: "{q}" ({who})?', correct, ds)
            # revision history
            for h in r['history']:
                if h['field'] in ('deadline', 'debtor', 'antecedent') and h['old']:
                    old = party(h['old'], names) if h['field'] == 'debtor' else h['old']
                    new = party(h['new'], names) if h['field'] == 'debtor' and h['new'] else (h['new'] or 'none')
                    pool = (all_deadlines if h['field'] == 'deadline' else all_debtors if h['field'] == 'debtor' else all_ante)
                    b.add('revision', t, r['id'], f'Before it was changed, what was the original {h["field"]} for "{q}"?',
                          old, [new] + pool + ['It was never changed'])
        # not-yet-discussed: records created after t (temporal grounding), else a foreign consequent
        future = [r for r in full if r['id'] not in live_ids]
        probes = [(r['consequent'], party(r['debtor'], names) or 'the responsible party') for r in future[:2]]
        if not probes and foreign_consequents:
            fc = rng.choice(foreign_consequents)
            probes = [(fc, rng.choice(all_debtors) if all_debtors else 'the responsible party')]
        for q, who in probes:
            b.add('status', t, None, STATUS_STEM.format(who=who, q=q), NOT_YET,
                  [STATUS_TEXT['active'], STATUS_TEXT['requested']],
                  [STATUS_TEXT[x] for x in rng.sample(['conditional', 'discharged', 'offered', 'cancelled'], 4)],
                  meta={'probe': 'not_yet'})
        # cap per checkpoint, stratified by type
        chunk = b.qs[start:]
        if len(chunk) > max_per_checkpoint:
            by = {}
            for x in chunk:
                by.setdefault(x['type'], []).append(x)
            keep = []
            while len(keep) < max_per_checkpoint:
                for k in sorted(by):
                    if by[k] and len(keep) < max_per_checkpoint:
                        keep.append(by[k].pop(0))
            b.qs[start:] = sorted(keep, key=lambda x: int(x['id'].rsplit('_', 1)[1]))
    return b.qs


def strip_answers(qs: list) -> list:
    return [{k: q[k] for k in ('id', 'conversation_id', 'checkpoint', 'type', 'text', 'options')} for q in qs]
