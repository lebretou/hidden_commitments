"""Event-sourced social commitments (see docs/FORMALISM.md).

A conversation is a list of utterances; an annotation is an ordered event log of operations.
State(t) = replay(ops anchored at utterance <= t). The transition table below is the symbolic
validator used both to check gold annotations and to filter LLM-proposed tracker updates.
Standard library only.
"""
from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

STATES = ('requested', 'offered', 'conditional', 'active', 'discharged', 'cancelled',
          'released', 'expired', 'violated', 'declined', 'delegated')
LIVE = frozenset({'requested', 'offered', 'conditional', 'active'})
TERMINAL = frozenset(STATES) - LIVE
CREATING_OPS = frozenset({'COMMIT', 'REQUEST', 'OFFER', 'DELEGATE'})
OPS = ('COMMIT', 'REQUEST', 'OFFER', 'ACCEPT', 'DECLINE', 'DETACH', 'EXPIRE', 'DISCHARGE',
       'CANCEL', 'RELEASE', 'VIOLATE', 'DELEGATE', 'REVISE')
REVISABLE = ('debtor', 'creditor', 'antecedent', 'consequent', 'deadline', 'strength')
STRENGTHS = ('firm', 'tentative')
RECORD_FIELDS = ('debtor', 'creditor', 'antecedent', 'consequent', 'deadline', 'strength')

# (op, current state) -> allowed. Creating ops are handled separately (id must be new).
ALLOWED = {
    'ACCEPT': {'requested', 'offered'},
    'DECLINE': {'requested', 'offered'},
    'DETACH': {'conditional'},
    'EXPIRE': {'conditional', 'offered'},
    'DISCHARGE': {'active', 'conditional'},
    'CANCEL': set(LIVE),
    'RELEASE': {'conditional', 'active'},
    'VIOLATE': {'active'},
    'REVISE': set(LIVE),
}
DELEGABLE = {'conditional', 'active'}

ID_RE = re.compile(r'^c[1-9][0-9]*$')


class IllegalOp(ValueError):
    """Raised when an operation is not permitted by the lifecycle FSM."""


@dataclass
class Record:
    id: str
    debtor: str | None
    creditor: str | None
    antecedent: str | None
    consequent: str
    deadline: str | None = None
    strength: str = 'firm'
    state: str = 'active'
    replaces: str | None = None
    created_at: int = 0
    evidence: list = field(default_factory=list)
    history: list = field(default_factory=list)   # [{'turn', 'op', 'field', 'old', 'new'}]
    states: list = field(default_factory=list)    # [(turn, state)] trajectory

    def to_dict(self) -> dict:
        return {k: copy.deepcopy(getattr(self, k)) for k in self.__dataclass_fields__}


def _norm_optional(v):
    if v is None:
        return None
    if not isinstance(v, str):
        raise IllegalOp(f'expected string or null, got {type(v).__name__}')
    v = v.strip()
    return v or None


def apply(store: dict, op: dict, strict: bool = True) -> dict:
    """Apply one operation to `store` (id -> Record) in place and return it.

    strict=True raises IllegalOp on any FSM violation (the validator).
    strict=False is the "no-validator" ablation: malformed ops are skipped, and illegal
    transitions are forced (the target state is set regardless of the source state).
    """
    try:
        _apply(store, op)
    except IllegalOp:
        if strict:
            raise
        _force(store, op)
    return store


def _target_state(rec: Record, kind: str) -> str:
    return {'ACCEPT': 'conditional' if rec.antecedent else 'active', 'DECLINE': 'declined',
            'DETACH': 'active', 'EXPIRE': 'expired', 'DISCHARGE': 'discharged',
            'CANCEL': 'cancelled', 'RELEASE': 'released', 'VIOLATE': 'violated'}[kind]


def _force(store: dict, op: dict) -> None:
    kind = op.get('op'); cid = op.get('id'); turn = op.get('turn', 0)
    try:
        if kind in CREATING_OPS and cid not in store:
            _apply(store, op)
        elif cid in store and kind in ALLOWED and kind != 'REVISE':
            rec = store[cid]
            rec.state = _target_state(rec, kind); rec.states.append((turn, rec.state))
        elif cid in store and kind == 'REVISE' and op.get('field') in REVISABLE:
            rec = store[cid]
            rec.history.append({'turn': turn, 'op': 'REVISE', 'field': op['field'],
                                'old': getattr(rec, op['field']), 'new': op.get('value')})
            setattr(rec, op['field'], op.get('value'))
    except (IllegalOp, KeyError, TypeError):
        pass  # unusable op: silently dropped in lenient mode


def _apply(store: dict, op: dict) -> None:
    if not isinstance(op, dict):
        raise IllegalOp('operation must be an object')
    kind = op.get('op')
    if kind not in OPS:
        raise IllegalOp(f'unknown op {kind!r}')
    cid = op.get('id')
    if not isinstance(cid, str) or not ID_RE.match(cid):
        raise IllegalOp(f'bad id {cid!r}')
    turn = op.get('turn', 0)
    if not isinstance(turn, int) or turn < 0:
        raise IllegalOp('turn must be a non-negative integer')

    if kind in CREATING_OPS:
        if cid in store:
            raise IllegalOp(f'{kind}: id {cid} already exists')
        if kind == 'DELEGATE':
            old_id = op.get('replaces')
            if old_id not in store:
                raise IllegalOp(f'DELEGATE: unknown replaced id {old_id!r}')
            old = store[old_id]
            if old.state not in DELEGABLE:
                raise IllegalOp(f'DELEGATE: cannot delegate {old_id} in state {old.state}')
            debtor = _norm_optional(op.get('debtor'))
            if not debtor:
                raise IllegalOp('DELEGATE: new debtor required')
            rec = Record(id=cid, debtor=debtor, creditor=old.creditor, antecedent=old.antecedent,
                         consequent=old.consequent, deadline=old.deadline, strength=old.strength,
                         state='requested', replaces=old_id, created_at=turn)
        else:
            consequent = _norm_optional(op.get('consequent'))
            if not consequent:
                raise IllegalOp(f'{kind}: consequent required')
            strength = op.get('strength') or 'firm'
            if strength not in STRENGTHS:
                raise IllegalOp(f'bad strength {strength!r}')
            antecedent = _norm_optional(op.get('antecedent'))
            if kind == 'COMMIT':
                state = 'conditional' if antecedent else 'active'
            else:
                state = 'requested' if kind == 'REQUEST' else 'offered'
            rec = Record(id=cid, debtor=_norm_optional(op.get('debtor')),
                         creditor=_norm_optional(op.get('creditor')), antecedent=antecedent,
                         consequent=consequent, deadline=_norm_optional(op.get('deadline')),
                         strength=strength, state=state, created_at=turn)
        rec.evidence = list(op.get('evidence') or [])
        rec.states.append((turn, rec.state))
        store[cid] = rec
        return

    if cid not in store:
        raise IllegalOp(f'{kind}: unknown id {cid}')
    rec = store[cid]
    if rec.state not in ALLOWED[kind]:
        raise IllegalOp(f'{kind} not allowed in state {rec.state} (id {cid})')

    if kind == 'REVISE':
        fld = op.get('field')
        if fld not in REVISABLE:
            raise IllegalOp(f'REVISE: bad field {fld!r}')
        value = op.get('value')
        if fld == 'strength':
            if value not in STRENGTHS:
                raise IllegalOp('REVISE strength must be firm|tentative')
        elif fld == 'consequent':
            value = _norm_optional(value)
            if not value:
                raise IllegalOp('REVISE consequent cannot be empty')
        else:
            value = _norm_optional(value)
        old = getattr(rec, fld)
        if old == value:
            raise IllegalOp(f'REVISE {fld}: value unchanged')
        rec.history.append({'turn': turn, 'op': 'REVISE', 'field': fld, 'old': old, 'new': value})
        setattr(rec, fld, value)
        if fld == 'antecedent' and value is None and rec.state == 'conditional':
            rec.state = 'active'; rec.states.append((turn, rec.state))
    else:
        rec.state = _target_state(rec, kind)
        rec.states.append((turn, rec.state))
        if kind == 'ACCEPT' and rec.replaces:
            old = store.get(rec.replaces)
            if old is not None and old.state in DELEGABLE:
                old.state = 'delegated'; old.states.append((turn, 'delegated'))
    rec.evidence.extend(op.get('evidence') or [])


def replay(ops: Iterable[dict], upto_turn: int | None = None, strict: bool = True) -> dict:
    """Fold ops (sorted by turn, stable) into a store; only ops with turn <= upto_turn."""
    store: dict = {}
    for op in sorted(ops, key=lambda o: o.get('turn', 0) if isinstance(o, dict) else 0):
        if upto_turn is not None and isinstance(op, dict) and op.get('turn', 0) > upto_turn:
            continue
        apply(store, op, strict=strict)
    return store


def state_as_json(store: dict) -> list:
    return [store[k].to_dict() for k in sorted(store, key=lambda s: int(s[1:]))]


# --------------------------------------------------------------------------------------------
# Validation of a full annotation (gold or predicted) against its transcript.

def check_evidence(op: dict, utterances: list) -> list:
    """Every quote must occur verbatim in the anchored utterance (whitespace-normalized)."""
    errs = []
    t = op.get('turn')
    if not isinstance(t, int) or not (0 <= t < len(utterances)):
        return [f'turn {t!r} out of range']
    quotes = op.get('evidence')
    if not isinstance(quotes, list) or not quotes:
        return ['evidence must be a non-empty list of exact quotes']
    text = _ws(utterances[t]['text'])
    for q in quotes:
        if not isinstance(q, str) or not q.strip():
            errs.append('empty quote')
        elif _ws(q) not in text:
            errs.append(f'quote not found in turn {t}: {q[:60]!r}')
    return errs


def _ws(s: str) -> str:
    return re.sub(r'\s+', ' ', s).strip().lower()


def validate_log(ops: list, utterances: list, check_quotes: bool = True) -> tuple[dict, list]:
    """Replay strictly, collecting (index, error) for every rejected op; returns (store, errors).

    Rejected ops are skipped, so later ops are judged against the state that a strict validator
    would actually hold.
    """
    store: dict = {}
    errors = []
    last_turn = -1
    for i, op in enumerate(ops):
        errs = []
        if isinstance(op, dict) and isinstance(op.get('turn'), int) and op['turn'] < last_turn:
            errs.append('ops must be in non-decreasing turn order')
        if check_quotes and isinstance(op, dict):
            errs.extend(check_evidence(op, utterances))
        if not errs:
            try:
                _apply(store, op)
                last_turn = op.get('turn', last_turn)
            except IllegalOp as e:
                errs.append(str(e))
        if errs:
            errors.append({'index': i, 'op': op, 'errors': errs})
    return store, errors


# --------------------------------------------------------------------------------------------
# JSON schema (for labeler / tracker structured output).

OP_SCHEMA: dict[str, Any] = {
    'type': 'object',
    'additionalProperties': False,
    'required': ['op', 'id', 'turn', 'evidence'],
    'properties': {
        'op': {'type': 'string', 'enum': list(OPS)},
        'id': {'type': 'string', 'pattern': '^c[1-9][0-9]*$'},
        'turn': {'type': 'integer', 'minimum': 0},
        'evidence': {'type': 'array', 'items': {'type': 'string'}, 'minItems': 1},
        'debtor': {'type': ['string', 'null']},
        'creditor': {'type': ['string', 'null']},
        'antecedent': {'type': ['string', 'null']},
        'consequent': {'type': ['string', 'null']},
        'deadline': {'type': ['string', 'null']},
        'strength': {'type': ['string', 'null'], 'enum': ['firm', 'tentative', None]},
        'replaces': {'type': ['string', 'null']},
        'field': {'type': ['string', 'null']},
        'value': {'type': ['string', 'null']},
        'note': {'type': ['string', 'null']},
    },
}
LOG_SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['ops'],
              'properties': {'ops': {'type': 'array', 'items': OP_SCHEMA}}}


if __name__ == '__main__':
    print(json.dumps(LOG_SCHEMA, indent=1))
