"""Final-report analysis (D-063..D-066). Read-only over run files, panel files and the human labels.

  python3 -m hc2.final_analysis            # writes results/final/summary.json and prints tables

Sections
  panel      agreement among the four panel annotators, with the AI gold, and with the human labels
  primary    every condition rescored on the validated subset, under the AI gold key and the panel key
  frontier   frontier readers with high reasoning (validation subset and changed-plan slice)
  reasoning  reasoning off vs on for the open models that ran
  fresh      the fresh changed-plan test set (tier E)
  qonly      why the questions-only control falls below random guessing
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from .metrics import cluster_bootstrap, cohen_kappa, mcnemar_exact
from .panel import ANNOTATORS, OUT as PANEL
from .slices import changed

REPO = Path(__file__).resolve().parents[1]
RUNS = REPO / 'results' / 'runs'
SUB = json.loads((REPO / 'data' / 'final_subsets.json').read_text())
OPEN = ['qwen38', 'muse30', 'gemma4moe']
NONE_OPTS = {'Nothing about this has come up in the conversation so far', 'No one has accepted responsibility for it yet',
             'No time was stated', 'There was never a condition', 'No condition was attached', 'It was never changed'}
NAMES = {'qwen38': 'Qwen3.8-27B', 'muse30': 'Muse-Glimmer-30B', 'gemma4moe': 'Gemma-4-26B-A4B',
         'gpt6sol_think': 'GPT-6-sol (high)', 'sonnet55_think': 'Claude Sonnet 5.5 (high)',
         'gptoss120': 'gpt-oss-120b (low)', 'gptoss120_think': 'gpt-oss-120b (high)',
         'qwen35': 'Qwen3.5-35B-A3B (off)', 'qwen35_think': 'Qwen3.5-35B-A3B (on)',
         'qwen38_think': 'Qwen3.8-27B (on)', 'muse30_think': 'Muse-Glimmer-30B (high)', 'gemma4moe_think': 'Gemma-4-26B-A4B (on)'}


def load_tier(tier):
    f = REPO / 'data' / 'gold' / f'{tier}.json'
    if not f.exists():
        return {}, []
    convs = {c['id']: c for c in json.loads(f.read_text()) if c['split'] == 'test'}
    qs = [q for q in json.loads((REPO / 'data' / 'qa' / f'{tier}.json').read_text()) if q['conversation_id'] in convs]
    for q in qs:
        q['tier'] = tier; q['changed'] = changed(q, convs[q['conversation_id']])
    return convs, qs


def answers(subject, tier, method):
    out = {}
    d = RUNS / subject / tier
    if d.exists():
        for f in d.glob('*.json'):
            out.update(json.loads(f.read_text())['answers'].get(method, {}))
    return out


def holm(ps):
    """ps: dict name -> p. Returns dict name -> Holm-adjusted p."""
    order = sorted(ps, key=ps.get); m = len(order); adj = {}; run = 0.0
    for i, k in enumerate(order):
        run = max(run, min(1.0, (m - i) * ps[k])); adj[k] = run
    return adj


def acc_ci(qs, ans, key):
    """qs: questions; ans: qid -> letter; key: qid -> correct letter. Cluster bootstrap over conversations."""
    groups = defaultdict(list)
    for q in qs:
        if q['id'] in ans and key.get(q['id']):
            groups[q['conversation_id']].append(ans[q['id']] == key[q['id']])
    n = sum(len(v) for v in groups.values())
    if not n:
        return None
    p, lo, hi = cluster_bootstrap(groups, lambda xs: sum(xs) / len(xs) if xs else 0.0, n=1000)
    return {'acc': round(p, 4), 'lo': round(lo, 4), 'hi': round(hi, 4), 'n': n}


def paired(qs, a1, a2, key):
    b = c = 0
    for q in qs:
        k = key.get(q['id'])
        if k and q['id'] in a1 and q['id'] in a2:
            x, y = a1[q['id']] == k, a2[q['id']] == k
            b += x and not y; c += y and not x
    return {'only_first': b, 'only_second': c, 'p': mcnemar_exact(b, c)}


def fleiss(rows):
    """rows: list of lists of category labels (same number of raters per row)."""
    if not rows:
        return None
    n = len(rows[0]); cats = sorted({x for r in rows for x in r})
    pj = {c: sum(r.count(c) for r in rows) / (len(rows) * n) for c in cats}
    Pi = [(sum(r.count(c) ** 2 for c in cats) - n) / (n * (n - 1)) for r in rows]
    P = sum(Pi) / len(Pi); Pe = sum(v * v for v in pj.values())
    return (P - Pe) / (1 - Pe) if Pe < 1 else 1.0


# ---------------------------------------------------------------- panel
def panel_answers(tier_qs):
    """Returns r1[annotator][qid], final[annotator][qid] (round 2 overrides round 1 where present), conf[annotator][qid]."""
    r1 = {a: {} for a in ANNOTATORS}; fin = {a: {} for a in ANNOTATORS}; conf = {a: {} for a in ANNOTATORS}
    groups = {(q['conversation_id'], q['checkpoint']) for q in tier_qs}
    for a in ANNOTATORS:
        for cid, t in groups:
            for rnd in (1, 2):
                f = PANEL / f'r{rnd}' / a / f'{cid}_t{t}.json'
                if f.exists():
                    for x in json.loads(f.read_text()).get('answers') or []:
                        if rnd == 1:
                            r1[a][x['id']] = x['answer']
                        fin[a][x['id']] = x['answer']; conf[a][x['id']] = x.get('confident', True)
    return r1, fin, conf


def consensus(fin, qid, need=3):
    votes = [fin[a].get(qid) for a in ANNOTATORS]
    if None in votes:
        return None, votes
    top, k = Counter(votes).most_common(1)[0]
    return (top if k >= need else 'AMBIG'), votes


def panel_section(allq, human):
    r1, fin, conf = panel_answers(allq)
    done = [q for q in allq if all(q['id'] in r1[a] for a in ANNOTATORS)]
    out = {'n_questions_labelled': len(done), 'n_conversations': len({q['conversation_id'] for q in done})}
    if not done:
        return out, {}, {}
    gold = {q['id']: q['answer'] for q in done}
    out['pairwise_kappa_round1'] = {f'{a}|{b}': round(cohen_kappa([r1[a][q['id']] for q in done], [r1[b][q['id']] for q in done]), 3)
                                    for a, b in combinations(ANNOTATORS, 2)}
    out['pairwise_agreement_round1'] = {f'{a}|{b}': round(sum(r1[a][q['id']] == r1[b][q['id']] for q in done) / len(done), 3)
                                        for a, b in combinations(ANNOTATORS, 2)}
    out['fleiss_kappa_round1'] = round(fleiss([[r1[a][q['id']] for a in ANNOTATORS] for q in done]), 3)
    out['unanimous_round1'] = round(sum(len({r1[a][q['id']] for a in ANNOTATORS}) == 1 for q in done) / len(done), 3)
    out['annotator_vs_gold_round1'] = {a: {'agreement': round(sum(r1[a][q['id']] == gold[q['id']] for q in done) / len(done), 3),
                                           'kappa': round(cohen_kappa([r1[a][q['id']] for q in done], [gold[q['id']] for q in done]), 3),
                                           'X_rate': round(sum(r1[a][q['id']] == 'X' for q in done) / len(done), 3)}
                                       for a in ANNOTATORS}
    key = {}; cons = {}
    for q in done:
        c, votes = consensus(fin, q['id']); cons[q['id']] = c
        if c in 'ABCD' and c is not None and len(c) == 1:
            key[q['id']] = c
    cnt = Counter('letter' if c in ('A', 'B', 'C', 'D') else c for c in cons.values())
    out['final_consensus'] = {'letter': cnt['letter'], 'X_flawed_or_none': cnt['X'], 'ambiguous_no_majority': cnt['AMBIG'],
                              'unanimous_final': sum(len({fin[a][q['id']] for a in ANNOTATORS}) == 1 for q in done)}
    kq = [q for q in done if q['id'] in key]
    out['consensus_vs_gold'] = {
        'agreement_on_consensus_items': round(sum(key[q['id']] == gold[q['id']] for q in kq) / len(kq), 4),
        'kappa_on_consensus_items': round(cohen_kappa([key[q['id']] for q in kq], [gold[q['id']] for q in kq]), 3),
        'gold_confirmed_share_of_all': round(sum(key.get(q['id']) == gold[q['id']] for q in done) / len(done), 4),
        'n_consensus': len(kq), 'n_all': len(done)}
    def split(name, f):
        d = defaultdict(list)
        for q in done:
            d[f(q)].append(q)
        out[name] = {str(k): {'n': len(v), 'gold_confirmed': round(sum(key.get(q['id']) == gold[q['id']] for q in v) / len(v), 3),
                              'consensus_disagrees_with_gold': sum(q['id'] in key and key[q['id']] != gold[q['id']] for q in v),
                              'X': sum(cons[q['id']] == 'X' for q in v), 'ambiguous': sum(cons[q['id']] == 'AMBIG' for q in v)}
                     for k, v in sorted(d.items(), key=lambda kv: str(kv[0]))}
    split('by_tier', lambda q: q['tier']); split('by_type', lambda q: q['type']); split('by_changed_plan', lambda q: q['changed'])
    # annotators that did not produce the original labels
    new = ['sonnet55', 'gpt6luna']
    both = [q for q in done if r1[new[0]][q['id']] == r1[new[1]][q['id']]]
    out['new_annotators_only'] = {'kappa_between': out['pairwise_kappa_round1'].get('sonnet55|gpt6luna'),
                                  'agree_with_each_other': round(len(both) / len(done), 3),
                                  'gold_agreement_when_they_agree': round(sum(r1[new[0]][q['id']] == gold[q['id']] for q in both) / max(1, len(both)), 3)}
    out['low_confidence_share'] = {a: round(sum(not conf[a].get(q['id'], True) for q in done) / len(done), 3) for a in ANNOTATORS}
    out['disagreements_with_gold'] = [{'id': q['id'], 'type': q['type'], 'gold': gold[q['id']], 'panel': key[q['id']],
                                       'votes': [fin[a][q['id']] for a in ANNOTATORS]} for q in kq if key[q['id']] != gold[q['id']]]
    if human:
        hq = [q for q in done if q['id'] in human]
        h = {q['id']: human[q['id']] for q in hq}
        out['human'] = {'n': len(hq), 'n_conversations': len({q['conversation_id'] for q in hq}),
                        'human_vs_gold_agreement': round(sum(h[q['id']] == gold[q['id']] for q in hq) / max(1, len(hq)), 3),
                        'human_vs_gold_kappa': cohen_kappa([h[q['id']] for q in hq], [gold[q['id']] for q in hq]),
                        'human_vs_panel_agreement': round(sum(h[q['id']] == cons[q['id']] for q in hq) / max(1, len(hq)), 3),
                        'human_vs_panel_kappa': cohen_kappa([h[q['id']] for q in hq], [cons[q['id']] for q in hq]),
                        'human_vs_each_annotator_kappa': {a: cohen_kappa([h[q['id']] for q in hq], [fin[a][q['id']] for q in hq]) for a in ANNOTATORS},
                        'human_X': sum(v == 'X' for v in h.values()),
                        'items': [{'id': q['id'], 'human': h[q['id']], 'gold': gold[q['id']], 'panel': cons[q['id']]} for q in hq
                                  if not (h[q['id']] == gold[q['id']] == cons[q['id']])]}
    # Cross-family keys (D-064): a reader is never graded against its own model family. For Claude readers the key
    # is the letter both GPT annotators chose in round 1; for GPT readers, the letter both Claude annotators chose.
    xkey = {'claude_readers': {q['id']: r1['gpt6sol'][q['id']] for q in done
                               if r1['gpt6sol'][q['id']] == r1['gpt6luna'][q['id']] and r1['gpt6sol'][q['id']] != 'X'},
            'gpt_readers': {q['id']: r1['opus55'][q['id']] for q in done
                            if r1['opus55'][q['id']] == r1['sonnet55'][q['id']] and r1['opus55'][q['id']] != 'X'}}
    out['cross_family_key_sizes'] = {k: len(v) for k, v in xkey.items()}
    return out, key, xkey


# ---------------------------------------------------------------- scoring tables
def table(subjects, methods, tiers_qs, keys, pair=('transcript', None)):
    """accuracy per subject x method pooled over the given questions, for each key (dict name -> qid->letter)."""
    out = {}
    for s in subjects:
        ans = {m: {} for m in methods}
        for tier in {q['tier'] for q in tiers_qs}:
            for m in methods:
                ans[m].update(answers(s, tier, m))
        if not any(set(a) & {q['id'] for q in tiers_qs} for a in ans.values()):
            continue
        out[s] = {}
        for kname, key in keys.items():
            # compare methods on the questions every available method answered
            pool = {q['id'] for q in tiers_qs}
            cover = {m: len(pool & set(ans[m])) for m in methods}
            top = max(cover.values())
            # a method still running (covering under 90% of the best-covered method) is left out until it finishes
            avail = [m for m in methods if cover[m] and (cover[m] >= 0.98 * top or m.startswith('q_only_guess') or m.endswith('_single'))]
            core = [m for m in avail if not m.startswith('q_only_guess') and not m.endswith('_single')]  # the guess control ran on fewer conversations
            common = [q for q in tiers_qs if key.get(q['id']) and all(q['id'] in ans[m] for m in core)]
            row = {m: acc_ci(common, ans[m], key) for m in avail}
            tests = {m: paired(common, ans[m], ans['transcript'], key) for m in avail if m != 'transcript' and 'transcript' in avail}
            adj = holm({m: t['p'] for m, t in tests.items()}) if tests else {}
            for m, t in tests.items():
                t['p_holm'] = adj[m]; t['delta_vs_transcript'] = round(row[m]['acc'] - row['transcript']['acc'], 4) if row[m] and row['transcript'] else None
                if m in ('hybrid', 'transcript_oracle_para', 'transcript_oracle') and row[m] and row['transcript']:
                    g = defaultdict(list)  # paired difference per question, resampled by whole conversation
                    for q in common:
                        g[q['conversation_id']].append((ans[m][q['id']] == key[q['id']]) - (ans['transcript'][q['id']] == key[q['id']]))
                    _, lo, hi = cluster_bootstrap(g, lambda xs: sum(xs) / len(xs) if xs else 0.0, n=1000)
                    t['delta_ci'] = [round(lo, 4), round(hi, 4)]
            out[s][kname] = {'acc': row, 'vs_transcript': tests, 'n_common': len(common)}
    return out


def qonly_section(tiers):
    out = {}
    for tier, qs in tiers.items():
        if not qs:
            continue
        none_letter = {q['id']: next((k for k, v in q['options'].items() if v in NONE_OPTS), None) for q in qs}
        row = {'n': len(qs), 'random_guess': round(sum(1 / q['n_options'] for q in qs) / len(qs), 3),
               'always_none_option': round(sum(none_letter[q['id']] == q['answer'] for q in qs) / len(qs), 3),
               'has_none_option': round(sum(v is not None for v in none_letter.values()) / len(qs), 3), 'models': {}}
        for s in OPEN + ['gpt6sol_think', 'sonnet55_think', 'gptoss120', 'qwen35', 'gptoss120_think', 'qwen35_think']:
            a = answers(s, tier, 'q_only'); sub = [q for q in qs if q['id'] in a]
            if sub:
                row['models'][s] = {'n': len(sub), 'acc': round(sum(a[q['id']] == q['answer'] for q in sub) / len(sub), 3),
                                    'picks_none_option': round(sum(a[q['id']] == none_letter[q['id']] for q in sub) / len(sub), 3),
                                    'acc_when_none_is_correct': round(sum(a[q['id']] == q['answer'] for q in sub if none_letter[q['id']] == q['answer']) / max(1, sum(none_letter[q['id']] == q['answer'] for q in sub)), 3),
                                    'acc_when_none_is_wrong': round(sum(a[q['id']] == q['answer'] for q in sub if none_letter[q['id']] != q['answer']) / max(1, sum(none_letter[q['id']] != q['answer'] for q in sub)), 3)}
        out[tier] = row
    return out


def prior_section(tiers):
    """How far answer priors alone go (D-065). (1) A prior baseline fitted on the development split: for each question
    type, pick the option whose text is the most frequent correct answer text on dev if it is offered, else a fixed
    fallback order of status texts, else the first option. (2) The guess control (q_only_guess) by question type."""
    out = {}
    for tier in ('tierA', 'tierB', 'tierD', 'tierE'):
        qs = tiers.get(tier) or []
        if not qs:
            continue
        src = 'tierB' if tier in ('tierA', 'tierE') else tier
        bundle = {c['id']: c['split'] for c in json.loads((REPO / 'data' / 'gold' / f'{src}.json').read_text())}
        dev = [q for q in json.loads((REPO / 'data' / 'qa' / f'{src}.json').read_text()) if bundle[q['conversation_id']] == 'dev']
        if tier == 'tierD':  # AMI has one dev meeting; use MeetingBank-large dev priors instead
            bundle = {c['id']: c['split'] for c in json.loads((REPO / 'data' / 'gold' / 'tierB.json').read_text())}
            dev = [q for q in json.loads((REPO / 'data' / 'qa' / 'tierB.json').read_text()) if bundle[q['conversation_id']] == 'dev']
        rank = defaultdict(Counter)
        for q in dev:
            rank[q['type']][q['options'][q['answer']]] += 1
        def guess(q):
            for text, _ in rank[q['type']].most_common():
                for k, v in q['options'].items():
                    if v == text:
                        return k
            return sorted(q['options'])[0]
        row = {'n': len(qs), 'dev_prior_baseline': round(sum(guess(q) == q['answer'] for q in qs) / len(qs), 3),
               'dev_prior_by_type': {}, 'guess_control': {}}
        types = sorted({q['type'] for q in qs})
        for t in types:
            sub = [q for q in qs if q['type'] == t]
            row['dev_prior_by_type'][t] = {'n': len(sub), 'acc': round(sum(guess(q) == q['answer'] for q in sub) / len(sub), 3)}
        for s in ['gpt6sol_think', 'sonnet55_think', 'qwen35', 'gptoss120', 'qwen35_think', 'gptoss120_think', 'qwen38gguf', 'qwen38gguf_think']:
            a = answers(s, tier, 'q_only_guess'); sub = [q for q in qs if q['id'] in a]
            if sub:
                row['guess_control'][s] = {'n': len(sub), 'acc': round(sum(a[q['id']] == q['answer'] for q in sub) / len(sub), 3),
                                           'by_type': {t: round(sum(a[q['id']] == q['answer'] for q in sub if q['type'] == t) / max(1, sum(q['type'] == t for q in sub)), 3) for t in types},
                                           'dev_prior_on_same_questions': round(sum(guess(q) == q['answer'] for q in sub) / len(sub), 3)}
        # the same guess control with one question per request (no sibling questions), on the questions both versions saw
        for sname in ['gpt6sol_think']:
            b, o = answers(sname, tier, 'q_only_guess'), answers(sname, tier, 'q_only_guess_single')
            sub = [q for q in qs if q['id'] in b and q['id'] in o]
            if sub:
                f = lambda a_, t=None: round(sum(a_[q['id']] == q['answer'] for q in sub if t in (None, q['type'])) / max(1, sum(t in (None, q['type']) for q in sub)), 3)
                row.setdefault('single_question', {})[sname] = {'n': len(sub), 'batched': f(b), 'single': f(o),
                                                                'by_type': {t: {'batched': f(b, t), 'single': f(o, t)} for t in types},
                                                                'dev_prior_on_same_questions': round(sum(guess(q) == q['answer'] for q in sub) / len(sub), 3)}
        out[tier] = row
    return out


def reasoning_matched(qs_by_name, gold):
    """Reasoning off vs on within one model, on exactly the questions that both settings were asked (D-066).
    An answer that is missing because the reasoning ran into the output limit counts as wrong and is counted."""
    out = {}
    for base in ('qwen35', 'gptoss120', 'qwen38gguf', 'gemma4gguf'):
        for name, qs in qs_by_name.items():
            if not qs:
                continue
            tiers = {q['tier'] for q in qs}
            list_m = 'transcript_oracle_para' if tiers == {'tierB'} else 'transcript_oracle'
            A = {}
            for suf in ('', '_think'):
                for m in ('transcript', list_m, 'hybrid', 'tracker_formal'):
                    d = {}
                    for t in tiers:
                        d.update(answers(base + suf, t, m))
                    A[(suf, m)] = d
            both = [q for q in qs if all(q['id'] in A[(suf, m)] for suf in ('', '_think') for m in ('transcript', list_m))]
            if not both:
                continue
            def acc(suf, m, sub):
                return round(sum(A[(suf, m)].get(q['id']) == gold[q['id']] for q in sub) / len(sub), 4) if sub else None
            def block(sub):
                if not sub:
                    return None
                r = {'n': len(sub), 'n_conversations': len({q['conversation_id'] for q in sub})}
                for suf, lab in (('', 'off'), ('_think', 'on')):
                    r[f'transcript_{lab}'] = acc(suf, 'transcript', sub); r[f'list_{lab}'] = acc(suf, list_m, sub)
                    r[f'gap_{lab}'] = round(r[f'list_{lab}'] - r[f'transcript_{lab}'], 4)
                    r[f'unanswered_transcript_{lab}'] = sum(A[(suf, 'transcript')].get(q['id']) is None for q in sub)
                    r[f'unanswered_list_{lab}'] = sum(A[(suf, list_m)].get(q['id']) is None for q in sub)
                    ok = [q for q in sub if A[(suf, 'transcript')].get(q['id']) is not None and A[(suf, list_m)].get(q['id']) is not None]
                    r[f'answered_{lab}'] = {'n': len(ok), 'transcript': acc(suf, 'transcript', ok), 'list': acc(suf, list_m, ok)}
                    r[f'gap_test_{lab}'] = paired(sub, A[(suf, list_m)], A[(suf, 'transcript')], gold)
                    g = defaultdict(list)
                    for q in sub:
                        g[q['conversation_id']].append((A[(suf, list_m)].get(q['id']) == gold[q['id']]) - (A[(suf, 'transcript')].get(q['id']) == gold[q['id']]))
                    _, lo, hi = cluster_bootstrap(g, lambda xs: sum(xs) / len(xs) if xs else 0.0, n=1000)
                    r[f'gap_ci_{lab}'] = [round(lo, 4), round(hi, 4)]
                r['transcript_on_vs_off'] = paired(sub, A[('_think', 'transcript')], A[('', 'transcript')], gold)
                hb = [q for q in sub if all(q['id'] in A[(suf, m)] for suf in ('', '_think') for m in ('hybrid', 'tracker_formal'))]
                if hb:
                    r['tracker'] = {'n': len(hb), **{f'{m}_{lab}': acc(suf, m, hb) for suf, lab in (('', 'off'), ('_think', 'on')) for m in ('transcript', 'hybrid', 'tracker_formal')}}
                return r
            out.setdefault(base, {})[name] = {'all': block(both), 'status': block([q for q in both if q['type'] == 'status']),
                                               'changed': block([q for q in both if q['changed']]), 'list_method': list_m}
    return out


def main():
    tiers = {}; convs = {}
    for t in ('tierA', 'tierB', 'tierC', 'tierD', 'tierE', 'tierF'):
        convs[t], tiers[t] = load_tier(t)
    V = [q for t in ('tierA', 'tierB', 'tierD') for q in tiers[t] if q['conversation_id'] in set(SUB['V'][t])]
    VE = V + tiers['tierE']
    SB = [q for q in tiers['tierB'] if q['conversation_id'] in set(SUB['SB'])]
    hf = REPO / 'review' / 'human_packet' / 'human_labels.json'
    human = {a['id']: a['choice'] for a in json.loads(hf.read_text())['answers'] if a.get('choice')} if hf.exists() else {}
    S = {}
    S['panel'], pkey, xkey = panel_section(VE, human)
    gold = {q['id']: q['answer'] for t in tiers.values() for q in t}
    keys = {'ai_gold': gold, 'panel': pkey} if pkey else {'ai_gold': gold}
    M = ['q_only', 'q_only_guess', 'q_only_guess_single', 'transcript_single', 'transcript_oracle_para_single', 'transcript', 'hybrid', 'hyb_framed_tracker', 'tracker_formal', 'transcript_oracle_para', 'transcript_oracle', 'gen_summary']
    Vp = [q for q in V if q['id'] in pkey] if pkey else V
    S['subset_sizes'] = {'V_questions': len(V), 'V_conversations': len({q['conversation_id'] for q in V}),
                         'V_changed_plan': sum(q['changed'] for q in V), 'V_with_panel_key': len(Vp),
                         'V_by_tier': Counter(q['tier'] for q in V), 'V_by_type': Counter(q['type'] for q in V),
                         'SB_questions': len(SB), 'SB_conversations': len({q['conversation_id'] for q in SB}), 'SB_changed_plan': sum(q['changed'] for q in SB),
                         'E_questions': len(tiers['tierE']), 'E_conversations': len(convs['tierE']), 'E_changed_plan': sum(q['changed'] for q in tiers['tierE']),
                         'E_by_type': Counter(q['type'] for q in tiers['tierE'])}
    FR = ['gpt6sol_think', 'sonnet55_think']
    TUO = ['gptoss120', 'gptoss120_think', 'qwen35', 'qwen35_think', 'qwen38gguf', 'qwen38gguf_think', 'gemma4gguf', 'gemma4gguf_think', 'qwen38_think', 'muse30_think', 'gemma4moe_think']
    if xkey:
        S['frontier_cross_family_V'] = {**table(['sonnet55_think'], M, V, {'ai_gold': gold, 'gpt_pair_key': xkey['claude_readers']}),
                                        **table(['gpt6sol_think'], M, V, {'ai_gold': gold, 'claude_pair_key': xkey['gpt_readers']})}
        S['frontier_cross_family_E'] = {**table(['sonnet55_think'], M, tiers['tierE'], {'ai_gold': gold, 'gpt_pair_key': xkey['claude_readers']}),
                                        **table(['gpt6sol_think'], M, tiers['tierE'], {'ai_gold': gold, 'claude_pair_key': xkey['gpt_readers']})}
    S['primary_V'] = table(OPEN + FR, M, V, keys)
    S['primary_V_changed'] = table(OPEN + FR, M, [q for q in V if q['changed']], keys)
    S['primary_V_tierB'] = table(OPEN + FR, M, [q for q in V if q['tier'] == 'tierB'], keys)
    S['SB_all'] = table(OPEN + FR + TUO, M, SB, {'ai_gold': gold})
    S['SB_changed'] = table(OPEN + FR + TUO, M, [q for q in SB if q['changed']], {'ai_gold': gold})
    S['SB_unchanged'] = table(OPEN + FR + TUO, M, [q for q in SB if not q['changed']], {'ai_gold': gold})
    if tiers['tierE']:
        S['fresh_E'] = table(OPEN + FR + TUO, M, tiers['tierE'], keys)
        S['fresh_E_changed'] = table(OPEN + FR + TUO, M, [q for q in tiers['tierE'] if q['changed']], keys)
    # Guess-resistant subsets (D-065): owner questions are answerable from the wording of sibling questions.
    S['primary_V_status'] = table(OPEN + FR, M, [q for q in V if q['type'] == 'status'], keys)
    S['primary_V_no_owner'] = table(OPEN + FR, M, [q for q in V if q['type'] != 'owner'], keys)
    S['SB_status'] = table(OPEN + FR + TUO, M, [q for q in SB if q['type'] == 'status'], {'ai_gold': gold})
    if tiers['tierE']:
        S['fresh_E_status'] = table(OPEN + FR + TUO, M, [q for q in tiers['tierE'] if q['type'] == 'status'], keys)
    full = [q for t in ('tierA', 'tierB', 'tierD') for q in tiers[t]]
    S['full_real_test'] = table(OPEN, M, full, {'ai_gold': gold})
    S['full_real_test_status'] = table(OPEN, M, [q for q in full if q['type'] == 'status'], {'ai_gold': gold})
    S['full_real_test_no_owner'] = table(OPEN, M, [q for q in full if q['type'] != 'owner'], {'ai_gold': gold})
    if tiers.get('tierF'):
        EF = tiers['tierE'] + tiers['tierF']
        S['subset_sizes'].update({'F_questions': len(tiers['tierF']), 'F_conversations': len(convs['tierF']),
                                  'F_changed_plan': sum(q['changed'] for q in tiers['tierF']), 'F_by_type': Counter(q['type'] for q in tiers['tierF'])})
        for nm, qs in (('fresh_F', tiers['tierF']), ('fresh_F_changed', [q for q in tiers['tierF'] if q['changed']]), ('fresh_EF', EF), ('fresh_EF_changed', [q for q in EF if q['changed']]),
                       ('fresh_EF_status', [q for q in EF if q['type'] == 'status'])):
            S[nm] = table(OPEN + FR + TUO, M, qs, {'ai_gold': gold})
    S['reasoning_matched'] = reasoning_matched({'SB': SB, 'fresh_E': tiers['tierE'], 'fresh_F': tiers.get('tierF') or []}, gold)
    S['qonly'] = qonly_section(tiers)
    S['priors'] = prior_section(tiers)
    out = REPO / 'results' / 'final'; out.mkdir(parents=True, exist_ok=True)
    (out / 'summary.json').write_text(json.dumps(S, indent=1, default=str))
    # compact printout
    print(json.dumps(S['subset_sizes'], default=str))
    print(json.dumps({k: v for k, v in S['panel'].items() if k not in ('disagreements_with_gold',)}, indent=1, default=str))
    for sec in ('primary_V', 'primary_V_changed', 'frontier_cross_family_V', 'frontier_cross_family_E', 'SB_all', 'SB_changed', 'fresh_E', 'fresh_E_changed'):
        print('\n##', sec)
        for s, d in S.get(sec, {}).items():
            for k, v in d.items():
                cells = '  '.join(f"{m}={r['acc']:.3f}[{r['lo']:.2f},{r['hi']:.2f}]" for m, r in v['acc'].items() if r)
                tests = '  '.join(f"{m}:d={t['delta_vs_transcript']:+.3f},p={t['p']:.2g},holm={t['p_holm']:.2g}" for m, t in v['vs_transcript'].items() if t['delta_vs_transcript'] is not None)
                print(f"{NAMES.get(s, s):28s} {k:8s} n={v['n_common']:5d}  {cells}\n{'':40s}{tests}")
    print('\n## priors'); print(json.dumps(S['priors'], indent=1))


if __name__ == '__main__':
    main()
