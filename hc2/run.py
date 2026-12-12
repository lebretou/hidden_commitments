"""Run all methods for one subject model over a gold bundle + frozen question file.

  python -m hc2.run --subject qwen38 --bundle data/gold/tierA.json --qa data/qa/tierA.json \
      --split test --methods all --workers 16

Output: results/runs/<subject>[_think]/<bundle-stem>/<conv_id>.json, containing per-method sources (hashes),
answers per question, predicted states per checkpoint (structured methods), and the call keys used to
build each source (for token and latency accounting from results/calls). Gold is used only to select
checkpoints and questions, never in a prompt.
"""
from __future__ import annotations

import argparse
import os
import concurrent.futures as cf
import hashlib
import json
import time
import traceback
from pathlib import Path

from . import llm
from .methods import GUESS_PROMPT, Subject, compact_text, inline_text, legacy_to_records, render, state_text

REPO = Path(__file__).resolve().parents[1]
TIER_OF = {'mbA': 'tierA', 'mbB': 'tierB', 'syn': 'tierC', 'ami': 'tierD'}
ALL = ['q_only', 'transcript', 'reference_summary', 'gen_summary', 'legacy_ledger', 'oneshot_formal',
       'tracker_formal', 'tracker_novalid', 'hybrid']
# Oracle conditions (upper bounds; NOT part of `all`): the gold state replayed at the checkpoint, rendered exactly
# like the tracker state, alone or after the transcript. Questions are generated from this state, so
# oracle_state partly measures how well the model reads the record.
ORACLE = ['oracle_state', 'transcript_oracle']
ORACLE_PARA = ['oracle_para_state', 'transcript_oracle_para']  # D-037: gold fields paraphrased by the judge model
# Ablation A (presentation; D-036): label source x rendering. `json` is the existing hybrid / transcript_oracle.
RENDER = ['hyb_compact_tracker', 'hyb_framed_tracker', 'hyb_inline_tracker',
          'hyb_compact_gold', 'hyb_framed_gold', 'hyb_inline_gold']
# Ablation B (label production; D-036): new tracker variants, alone and as transcript+labels with the dev-chosen rendering.
TRACKERS = ['tracker_drop', 'tracker_recall']
TRACKERS2 = ['tracker_dropS', 'hybbest_dropS']  # D-053: drop without the structural confound
BEST_RENDER = os.environ.get('HC2_BEST_RENDER', 'framed')
HYBBEST = ['hybbest_novalid', 'hybbest_formal', 'hybbest_drop', 'hybbest_recall']
NO_SOURCE = 'No conversation or record is provided.'


def run_conversation(subj: Subject, conv: dict, questions: list, methods: list, out: Path) -> dict:
    dest = out / f"{conv['id']}.json"
    qhash = hashlib.sha256(json.dumps(questions, sort_keys=True).encode()).hexdigest()
    if dest.exists():
        prev = json.loads(dest.read_text())
        if set(methods) <= set(prev['methods_done']) and prev.get('qa_sha256') == qhash:
            return prev
    by_cp = {}
    for q in questions:
        by_cp.setdefault(q['checkpoint'], []).append(q)
    cps = sorted(by_cp)
    last = len(conv['utterances']) - 1
    res = {'conversation_id': conv['id'], 'subject': subj.name, 'thinking': subj.thinking, 'checkpoints': cps, 'qa_sha256': qhash,
           'methods_done': [], 'answers': {}, 'states': {}, 'source_calls': {}, 'source_chars': {}, 'errors': []}
    if dest.exists():  # same questions: keep finished methods and add only the missing ones
        prev = json.loads(dest.read_text())
        if prev.get('qa_sha256') == qhash:
            res = prev; res['errors'] = [e for e in prev.get('errors', []) if e['method'] in methods and e['method'] in prev['methods_done']]
            if 'tracker_formal' in prev['methods_done'] and 'hybrid' in methods and 'hybrid' not in prev['methods_done']:
                methods = [m for m in methods if m != 'hybrid']  # hybrid needs the live tracker object; rerun both if needed
            methods = [m for m in methods if m not in prev['methods_done']]
    t0 = time.monotonic()

    def qa(method, t, source, head=None):
        ans, r = subj.answer(conv['id'], method, t, source, by_cp[t], head)
        res['answers'].setdefault(method, {}).update({q['id']: ans.get(q['id']) for q in by_cp[t]})
        res['source_calls'].setdefault(method, []).append(r['key'])
        res['source_chars'].setdefault(method, {})[str(t)] = len(source)

    tracked = None
    for m in methods:
        try:
            if m == 'q_only':
                for t in cps: qa(m, t, NO_SOURCE)
            elif m == 'q_only_guess':  # D-065: same control without the abstain instruction
                for t in cps: qa(m, t, NO_SOURCE, GUESS_PROMPT)
            elif m in ('q_only_guess_single', 'transcript_single', 'transcript_oracle_para_single'):  # D-065: one question per request (no sibling questions)
                for t in cps:
                    src = NO_SOURCE if m == 'q_only_guess_single' else render(conv['utterances'][:t + 1])
                    if m == 'transcript_oracle_para_single':  # same source text as transcript_oracle_para
                        from .commitments import replay as _replay, state_as_json as _saj
                        from .paraphrase import load as _lp, paraphrased_ops as _po
                        _mp = _lp(conv.get('tier_name') or TIER_OF.get(conv['id'][:3], ''))['maps'].get(conv['id'], {})
                        _st = state_text(_saj(_replay(_po(conv['gold']['ops'], _mp), t)), conv['gold']['participants'])
                        src = src + '\n\nCOMMITMENT TRACKER STATE (derived from the transcript above):\n' + _st
                    for q in by_cp[t]:
                        ans, rr = subj.answer(conv['id'], f"{m}:{q['id']}", t, src, [q], GUESS_PROMPT if m == 'q_only_guess_single' else None)
                        res['answers'].setdefault(m, {})[q['id']] = ans.get(q['id'])
                        res['source_calls'].setdefault(m, []).append(rr['key'])
            elif m == 'transcript':
                for t in cps: qa(m, t, render(conv['utterances'][:t + 1]))
            elif m == 'reference_summary':
                if conv.get('reference_summary') and last in by_cp:
                    qa(m, last, conv['reference_summary'])
            elif m == 'gen_summary':
                for t in cps:
                    s, r = subj.summary(conv, t); res['source_calls'].setdefault(m, []).append(r['key']); qa(m, t, s)
            elif m == 'legacy_ledger':
                L = subj.legacy(conv, cps); res['source_calls'].setdefault(m, []).extend(L['calls'])
                res['states'][m] = {str(t): legacy_to_records(L['snapshots'].get(t, [])) for t in cps}
                for t in cps: qa(m, t, json.dumps({'current_records': L['snapshots'].get(t, [])}, ensure_ascii=False))
            elif m == 'oneshot_formal':
                for t in cps:
                    O = subj.oneshot(conv, t); res['source_calls'].setdefault(m, []).extend(O['calls'])
                    res['states'].setdefault(m, {})[str(t)] = O['state']
                    qa(m, t, state_text(O['state'], O['participants']))
            elif m in RENDER or m in HYBBEST or m in TRACKERS or m in TRACKERS2:
                from .commitments import replay, state_as_json
                if m in TRACKERS or m in HYBBEST or m in TRACKERS2:
                    variant = m.split('_', 1)[1]
                    kw = {'novalid': {'mode': 'none'}, 'formal': {'mode': 'repair'}, 'drop': {'mode': 'drop'}, 'dropS': {'mode': 'dropS'},
                          'recall': {'mode': 'repair', 'recall': True}}[variant]
                    T = subj.track(conv, cps, **kw)
                    if m.startswith('tracker_'):
                        res['source_calls'].setdefault(m, []).extend(T['calls'])
                        res['states'][m] = {str(t): T['snapshots'][t] for t in cps}
                    style, ops, parts, snaps = BEST_RENDER, T['ops'], T['participants'], T['snapshots']
                else:
                    style, source = m.split('_')[1], m.split('_')[2]
                    if source == 'tracker':
                        T = subj.track(conv, cps, mode='repair')
                        ops, parts, snaps = T['ops'], T['participants'], T['snapshots']
                    else:
                        ops, parts = conv['gold']['ops'], conv['gold']['participants']
                        snaps = {t: state_as_json(replay(ops, t)) for t in cps}
                for t in cps:
                    utts = conv['utterances'][:t + 1]
                    if m.startswith('tracker_'):  # labels only (TRACKERS and TRACKERS2); fixed D-053 incident
                        src = state_text(snaps[t], parts)
                    elif style == 'inline':
                        src = inline_text(utts, [o for o in ops if o['turn'] <= t], parts, framed=True)
                    else:
                        src = render(utts) + '\n\n' + compact_text(snaps[t], parts, framed=(style == 'framed'))
                    qa(m, t, src)
            elif m in ORACLE_PARA:
                from .commitments import replay, state_as_json
                from .paraphrase import load as load_para, paraphrased_ops
                mp = load_para(conv.get('tier_name') or TIER_OF.get(conv['id'][:3], ''))['maps'].get(conv['id'], {})
                pops = paraphrased_ops(conv['gold']['ops'], mp)
                for t in cps:
                    st = state_text(state_as_json(replay(pops, t)), conv['gold']['participants'])
                    src = (render(conv['utterances'][:t + 1]) + '\n\nCOMMITMENT TRACKER STATE (derived from the transcript above):\n' + st) if m == 'transcript_oracle_para' else st
                    qa(m, t, src)
            elif m in ORACLE:
                from .commitments import replay, state_as_json
                for t in cps:
                    st = state_text(state_as_json(replay(conv['gold']['ops'], t)), conv['gold']['participants'])
                    src = (render(conv['utterances'][:t + 1]) + '\n\nCOMMITMENT TRACKER STATE (derived from the transcript above):\n' + st) if m == 'transcript_oracle' else st
                    qa(m, t, src)
            elif m in ('tracker_formal', 'tracker_novalid', 'hybrid'):
                if m == 'hybrid':
                    T = tracked
                else:
                    T = subj.track(conv, cps, validate=(m == 'tracker_formal'))
                    res['source_calls'].setdefault(m, []).extend(T['calls'])
                    res['states'][m] = {str(t): T['snapshots'][t] for t in cps}
                    if m == 'tracker_formal':
                        tracked = T; res['tracker_participants'] = T['participants']
                for t in cps:
                    st = state_text(T['snapshots'][t], T['participants'])
                    src = (render(conv['utterances'][:t + 1]) + '\n\nCOMMITMENT TRACKER STATE (derived from the transcript above):\n' + st) if m == 'hybrid' else st
                    qa(m, t, src)
            res['methods_done'].append(m)
        except Exception as e:
            res['errors'].append({'method': m, 'error': repr(e)[:500], 'trace': traceback.format_exc()[-1500:]})
    res['seconds'] = res.get('seconds', 0) + (time.monotonic() - t0)
    out.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix('.tmp'); tmp.write_text(json.dumps(res, ensure_ascii=False)); tmp.replace(dest)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--subject', required=True); ap.add_argument('--thinking', action='store_true')
    ap.add_argument('--bundle', required=True); ap.add_argument('--qa', required=True)
    ap.add_argument('--split', default='test'); ap.add_argument('--methods', default='all')
    ap.add_argument('--ids', default=''); ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--workers', type=int, default=16)
    a = ap.parse_args()
    methods = {'all': ALL, 'oracle': ORACLE, 'oracle_para': ORACLE_PARA, 'render': RENDER, 'trackers': TRACKERS + HYBBEST, 'trackers2': TRACKERS2}.get(a.methods) or a.methods.split(',')
    if 'hybrid' in methods and 'tracker_formal' not in methods:
        methods.insert(methods.index('hybrid'), 'tracker_formal')
    if 'hybrid' in methods:  # hybrid must follow tracker_formal
        methods.remove('hybrid'); methods.insert(methods.index('tracker_formal') + 1, 'hybrid')
    bundle = json.loads(Path(a.bundle).read_text()); qa = json.loads(Path(a.qa).read_text())
    qs = {}
    for q in qa:
        qs.setdefault(q['conversation_id'], []).append(q)
    convs = [c for c in bundle if (a.split == 'all' or c['split'] == a.split) and c['id'] in qs]
    if a.ids:
        convs = [c for c in convs if c['id'] in set(a.ids.split(','))]
    if a.limit:
        convs = convs[:a.limit]
    subj = Subject(a.subject, thinking=a.thinking)
    out = REPO / 'results' / 'runs' / (a.subject + ('_think' if a.thinking else '')) / Path(a.bundle).stem
    print(f'{a.subject} thinking={a.thinking}: {len(convs)} conversations, methods={methods}', flush=True)
    t0 = time.monotonic(); done = 0
    with cf.ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(run_conversation, subj, c, qs[c['id']], methods, out): c['id'] for c in convs}
        for f in cf.as_completed(futs):
            done += 1
            try:
                r = f.result()
                print(f"[{done}/{len(convs)}] {futs[f]} done={len(r['methods_done'])} errors={len(r['errors'])} "
                      f"{r.get('seconds', 0):.0f}s elapsed={time.monotonic() - t0:.0f}s", flush=True)
            except Exception as e:
                print(f'[{done}/{len(convs)}] {futs[f]} FAIL {e!r}', flush=True)


if __name__ == '__main__':
    main()
