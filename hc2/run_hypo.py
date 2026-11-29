"""Answer the hypothetical-premise questions (data_v2/qa_hypo/<tier>.json; hc2/qa_hypo.py) for one subject model.

  python3 -m hc2.run_hypo --subject gemma4moe --tier tierB --split dev --workers 8

Methods: q_only, transcript, tracker_formal, hybrid. Sources are built exactly as in hc2/run.py; the tracker state
is NOT recomputed but read from the existing main run file results_v2/runs/<subject>/<tier>/<conv>.json
(states.tracker_formal[t], tracker_participants), which this module only reads. Answers use the unchanged
Subject.answer (QA_PROMPT, QA_SCHEMA); the only new text is the premise inside each question (qa_hypo.prompt_texts).

Batching (D-045): questions at a checkpoint are split so that no call contains two questions about the same
record (a main item and its control differ only in the premise; seeing both side by side would let the model
contrast them). Output: results_v2/runs_hypo/<subject>/<tier>/<conv>.json, in the same layout as hc2/run.py
output so hc2.score.score can read it.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import hashlib
import json
import time
import traceback
from pathlib import Path

from .methods import Subject, render, state_text
from .run import NO_SOURCE

REPO = Path(__file__).resolve().parents[1]
METHODS = ['q_only', 'transcript', 'tracker_formal', 'hybrid']
HYBRID_SEP = '\n\nCOMMITMENT TRACKER STATE (derived from the transcript above):\n'   # as in hc2/run.py
MAX_WORKERS = 8


def read_json(path: Path, tries: int = 5):
    """Main run files are rewritten atomically by background jobs; retry if a read races a replace."""
    for i in range(tries):
        try:
            return json.loads(path.read_text())
        except (json.JSONDecodeError, FileNotFoundError):
            if i == tries - 1:
                raise
            time.sleep(1 + i)


def batches(questions: list) -> list:
    """Split one checkpoint's questions so that each batch has at most one question per record (file order kept)."""
    out, seen = [], {}
    for q in questions:
        k = seen.get(q['record_id'], 0); seen[q['record_id']] = k + 1
        while len(out) <= k:
            out.append([])
        out[k].append(q)
    return out


def run_conversation(subj: Subject, tier: str, conv: dict, questions: list, methods: list, out: Path) -> dict:
    dest = out / f"{conv['id']}.json"
    qhash = hashlib.sha256(json.dumps(questions, sort_keys=True).encode()).hexdigest()
    if dest.exists():
        prev = json.loads(dest.read_text())
        if prev.get('qa_sha256') == qhash and set(methods) <= set(prev['methods_done']):
            return prev
    by_cp = {}
    for q in questions:
        by_cp.setdefault(q['checkpoint'], []).append(q)
    cps = sorted(by_cp)
    res = {'conversation_id': conv['id'], 'subject': subj.name, 'thinking': subj.thinking, 'checkpoints': cps,
           'qa_sha256': qhash, 'methods_done': [], 'answers': {}, 'states': {}, 'source_calls': {}, 'source_chars': {},
           'finish_reasons': {}, 'unparsed_calls': {}, 'tracker_source': None, 'errors': []}
    t0 = time.monotonic()

    def qa(method, t, source):
        for batch in batches(by_cp[t]):
            ans, r = subj.answer(conv['id'], f'hypo_{method}', t, source, batch)
            res['answers'].setdefault(method, {}).update({q['id']: ans.get(q['id']) for q in batch})
            res['source_calls'].setdefault(method, []).append(r['key'])
            res['finish_reasons'].setdefault(method, []).append(r.get('finish_reason'))
            if not ans:
                res['unparsed_calls'].setdefault(method, []).append(r['key'])
        res['source_chars'].setdefault(method, {})[str(t)] = len(source)

    tracker = None
    if {'tracker_formal', 'hybrid'} & set(methods):
        f = REPO / 'results_v2' / 'runs' / subj.name / tier / f"{conv['id']}.json"
        main = read_json(f)
        snaps = main['states']['tracker_formal']
        tracker = {'snapshots': {t: snaps[str(t)] for t in cps}, 'participants': main['tracker_participants']}
        res['tracker_source'] = {'file': str(f.relative_to(REPO)), 'main_qa_sha256': main.get('qa_sha256'),
                                 'state_sha256': {str(t): hashlib.sha256(json.dumps(snaps[str(t)], sort_keys=True).encode()).hexdigest()
                                                  for t in cps}}
    for m in methods:
        try:
            for t in cps:
                utts = conv['utterances'][:t + 1]
                if m == 'q_only':
                    src = NO_SOURCE
                elif m == 'transcript':
                    src = render(utts)
                else:
                    st = state_text(tracker['snapshots'][t], tracker['participants'])
                    src = render(utts) + HYBRID_SEP + st if m == 'hybrid' else st
                qa(m, t, src)
            res['methods_done'].append(m)
        except Exception as e:
            res['errors'].append({'method': m, 'error': repr(e)[:500], 'trace': traceback.format_exc()[-1500:]})
    res['seconds'] = time.monotonic() - t0
    out.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix('.tmp'); tmp.write_text(json.dumps(res, ensure_ascii=False)); tmp.replace(dest)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--subject', required=True); ap.add_argument('--tier', required=True)
    ap.add_argument('--split', default='test'); ap.add_argument('--methods', default=','.join(METHODS))
    ap.add_argument('--ids', default=''); ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--workers', type=int, default=MAX_WORKERS)
    a = ap.parse_args()
    methods = a.methods.split(',')
    assert set(methods) <= set(METHODS), methods
    workers = min(a.workers, MAX_WORKERS)   # GPU servers are shared with running jobs
    bundle = json.loads((REPO / 'data_v2' / 'gold' / f'{a.tier}.json').read_text())
    qs = {}
    for q in json.loads((REPO / 'data_v2' / 'qa_hypo' / f'{a.tier}.json').read_text()):
        qs.setdefault(q['conversation_id'], []).append(q)
    convs = [c for c in bundle if (a.split == 'all' or c['split'] == a.split) and c['id'] in qs]
    if a.ids:
        convs = [c for c in convs if c['id'] in set(a.ids.split(','))]
    if a.limit:
        convs = convs[:a.limit]
    subj = Subject(a.subject)
    out = REPO / 'results_v2' / 'runs_hypo' / a.subject / a.tier
    print(f'{a.subject} {a.tier} {a.split}: {len(convs)} conversations, {sum(len(qs[c["id"]]) for c in convs)} questions, '
          f'methods={methods}, workers={workers}', flush=True)
    t0 = time.monotonic(); done = 0
    with cf.ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(run_conversation, subj, a.tier, c, qs[c['id']], methods, out): c['id'] for c in convs}
        for f in cf.as_completed(futs):
            done += 1
            try:
                r = f.result()
                trunc = sum(x == 'length' for v in r['finish_reasons'].values() for x in v)
                print(f"[{done}/{len(convs)}] {futs[f]} done={len(r['methods_done'])} errors={len(r['errors'])} "
                      f"truncated={trunc} unparsed={sum(len(v) for v in r['unparsed_calls'].values())} "
                      f"elapsed={time.monotonic() - t0:.0f}s", flush=True)
            except Exception as e:
                print(f'[{done}/{len(convs)}] {futs[f]} FAIL {e!r}', flush=True)
    print('=== done', flush=True)


if __name__ == '__main__':
    main()
