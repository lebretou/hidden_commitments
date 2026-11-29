"""Blind adjudication of two labelers' event logs (Claude Opus as adjudicator).

The adjudicator sees the guide, the transcript, and two candidate logs labelled X and Y in a per-conversation
random order (it is not told which model wrote which). It returns one final log, which passes the same
FSM/quote validator. The X/Y mapping is saved, so adjudicator bias toward either labeler can be measured
(hc2.agreement on adjudicated vs each labeler).

Usage: python -m hc2.adjudicate --data data_v2/meetingbank_tierA.json ... --tag final --workers 6
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import hashlib
import json
import random
import time
from pathlib import Path

from .annotate import GUIDE, OUT, call, clean_ops, render_transcript, repair_prompt
from .commitments import state_as_json, validate_log

ADJ_INSTR = """You are the adjudicator. Two annotators (X and Y) independently produced commitment event logs for
the conversation below, following the guide above. Produce the single best FINAL log:
- Keep every record that is correct under the guide, whichever annotator found it (union of correct records).
- When X and Y disagree on a record (scope, op type, state, debtor, condition, deadline, turn), decide by
  re-reading the cited utterances and applying the guide. Do not prefer either annotator by default.
- Drop records that the guide puts out of scope, even if both annotators included them.
- Add a record that both missed only if it is clearly in scope.
- Renumber ids c1, c2, ... in order of creation. Copy evidence quotes exactly from the anchored utterance.
Return JSON with `participants` and `ops`, in the same format as the annotators. Use `note` to briefly explain
non-obvious decisions."""


def adjudicate_one(conv, tag, guide, labelers=('claude', 'codex'), force=False):
    dest = OUT / 'adjudicated' / tag / f"{conv['id']}.json"
    if dest.exists() and not force:
        return json.loads(dest.read_text())
    logs = {}
    for lab in labelers:
        f = OUT / lab / tag / f"{conv['id']}.json"
        if not f.exists():
            return None
        logs[lab] = json.loads(f.read_text())
    rng = random.Random(int(hashlib.sha256(conv['id'].encode()).hexdigest(), 16))
    order = list(labelers); rng.shuffle(order)
    mapping = {'X': order[0], 'Y': order[1]}
    cand = {k: {'participants': logs[v]['participants'], 'ops': logs[v]['ops']} for k, v in mapping.items()}
    base = (f"{guide}\n\n---\n\n{ADJ_INSTR}\n\nTRANSCRIPT ({len(conv['utterances'])} utterances):\n{render_transcript(conv)}\n\n"
            f"ANNOTATOR X:\n{json.dumps(cand['X'], ensure_ascii=False)}\n\nANNOTATOR Y:\n{json.dumps(cand['Y'], ensure_ascii=False)}\n")
    rounds = []
    r = call('claude', base); rounds.append({k: v for k, v in r.items() if k != 'output'} | {'raw': r.get('output')})
    out = r.get('output') or {'participants': [], 'ops': []}
    ops = clean_ops(out.get('ops'))
    _, errors = validate_log(ops, conv['utterances'])
    if errors:
        r2 = call('claude', repair_prompt(base, out, errors))
        rounds.append({k: v for k, v in r2.items() if k != 'output'} | {'raw': r2.get('output')})
        if r2.get('output'):
            out = r2['output']; ops = clean_ops(out.get('ops')); _, errors = validate_log(ops, conv['utterances'])
    bad = {e['index'] for e in errors}
    kept = [op for i, op in enumerate(ops) if i not in bad]
    store, residual = validate_log(kept, conv['utterances'])
    while residual:
        bad2 = {e['index'] for e in residual}
        kept = [op for i, op in enumerate(kept) if i not in bad2]
        store, residual = validate_log(kept, conv['utterances'])
    rec = {'conversation_id': conv['id'], 'labeler': 'adjudicated', 'model': 'claude-opus-5-5', 'tag': tag,
           'blind_mapping': mapping, 'guide_sha256': hashlib.sha256(guide.encode()).hexdigest(),
           'participants': out.get('participants', []), 'ops': kept, 'dropped': errors, 'n_proposed': len(ops),
           'final_state': state_as_json(store), 'calls': rounds, 'created': time.strftime('%Y-%m-%dT%H:%M:%S')}
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(rec, ensure_ascii=False, indent=1))
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', nargs='+', required=True); ap.add_argument('--tag', required=True)
    ap.add_argument('--workers', type=int, default=6); ap.add_argument('--force', action='store_true')
    a = ap.parse_args()
    convs = [c for f in a.data for c in json.loads(Path(f).read_text())]
    guide = Path(GUIDE).read_text()
    with cf.ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(adjudicate_one, c, a.tag, guide, force=a.force): c['id'] for c in convs}
        for f in cf.as_completed(futs):
            try:
                r = f.result()
                print('SKIP (labels missing)' if r is None else f"ADJ {futs[f]} ops={len(r['ops'])} dropped={len(r['dropped'])}",
                      futs[f], flush=True)
            except Exception as e:
                print('FAIL', futs[f], repr(e), flush=True)


if __name__ == '__main__':
    main()
