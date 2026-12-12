"""LaTeX tables for the final report, generated from results/final/summary.json (no hand-typed numbers).

  python3 -m hc2.final_analysis && python3 -m hc2.final_tables     # writes report/final/tables/final_*.tex
"""
from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
S = json.loads((REPO / 'results' / 'final' / 'summary.json').read_text())
OUT = REPO / 'report' / 'final' / 'tables'
NAME = {'qwen38': 'Qwen3.8-27B', 'muse30': 'Muse-Glimmer-30B', 'gemma4moe': 'Gemma-4-26B-A4B',
        'gpt6sol_think': 'GPT-6-sol', 'sonnet55_think': 'Claude Sonnet 5.5',
        'gptoss120': 'gpt-oss-120b', 'gptoss120_think': 'gpt-oss-120b', 'qwen35': 'Qwen3.5-35B-A3B', 'qwen35_think': 'Qwen3.5-35B-A3B',
        'qwen38gguf': 'Qwen3.8-27B (llama.cpp)', 'qwen38gguf_think': 'Qwen3.8-27B (llama.cpp)'}
REASON = {'qwen38': 'off', 'muse30': 'low', 'gemma4moe': 'off', 'gpt6sol_think': 'high', 'sonnet55_think': 'high',
          'gptoss120': 'low', 'gptoss120_think': 'high', 'qwen35': 'off', 'qwen35_think': 'on', 'qwen38gguf': 'off', 'qwen38gguf_think': 'on'}


def cell(sec, s, key, m, ci=False):
    try:
        r = S[sec][s][key]['acc'][m]
    except KeyError:
        return '--'
    if not r:
        return '--'
    return f"{r['acc']:.2f} {{\\scriptsize[{r['lo']:.2f}, {r['hi']:.2f}]}}" if ci else f"{r['acc']:.2f}"


def n_of(sec, s, key='ai_gold'):
    try:
        return S[sec][s][key]['n_common']
    except KeyError:
        return 0


def star(sec, s, key, m):
    try:
        t = S[sec][s][key]['vs_transcript'][m]
    except KeyError:
        return ''
    return '$^{*}$' if t['p_holm'] < 0.05 else ''


def write(name, text):
    OUT.mkdir(parents=True, exist_ok=True); (OUT / name).write_text(text); print('wrote', name)


def primary():
    subs = ['qwen38', 'muse30', 'gemma4moe']
    rows = [('Questions only (abstains)', 'q_only'), ('Model-written summary', 'gen_summary'), ('Our tracker\'s list only', 'tracker_formal'),
            ('Transcript', 'transcript'), ('Transcript + our tracker\'s list', 'hybrid'),
            ('Transcript + labelers\' list, reworded', 'transcript_oracle_para')]
    L = ['\\begin{tabular}{l' + 'cc' * 3 + '}', '\\toprule',
         ' & ' + ' & '.join(f'\\multicolumn{{2}}{{c}}{{{NAME[s]}}}' for s in subs) + ' \\\\',
         'Answer key & ' + ' & '.join('AI labels & Panel' for _ in subs) + ' \\\\', '\\midrule']
    for label, m in rows:
        if m == 'transcript':
            L.append('\\midrule')
        L.append(label + ' & ' + ' & '.join(cell('primary_V', s, 'ai_gold', m) + star('primary_V', s, 'ai_gold', m) + ' & ' +
                                            cell('primary_V', s, 'panel', m) + star('primary_V', s, 'panel', m) for s in subs) + ' \\\\')
    L.append('\\midrule')
    L.append('Questions & ' + ' & '.join(f"{n_of('primary_V', s)} & {n_of('primary_V', s, 'panel')}" for s in subs) + ' \\\\')
    L += ['\\bottomrule', '\\end{tabular}']
    write('final_primary.tex', '\n'.join(L))


def reasoning():
    """Main models and frontier readers on the whole reasoning subset; off/on pairs on their matched questions."""
    f = lambda v: '--' if v is None else f'{v:.2f}'
    def v(sec, s, m):
        try:
            return S[sec][s]['ai_gold']['acc'][m]['acc']
        except (KeyError, TypeError):
            return None
    L = ['\\begin{tabular}{llrccccccc}', '\\toprule',
         ' & & & \\multicolumn{3}{c}{All questions} & \\multicolumn{2}{c}{Status questions} & \\multicolumn{2}{c}{Changed plans} \\\\',
         'Model & Reasoning & $n$ & Transcript & + list & Gap & Transcript & + list & Transcript & + list \\\\', '\\midrule']
    def full_row(s):
        t, o = v('SB_all', s, 'transcript'), v('SB_all', s, 'transcript_oracle_para')
        L.append(f"{NAME[s]} & {REASON[s]} & {n_of('SB_all', s)} & {f(t)} & {f(o)} & {100 * (o - t):.0f} & {f(v('SB_status', s, 'transcript'))} & "
                 f"{f(v('SB_status', s, 'transcript_oracle_para'))} & {f(v('SB_changed', s, 'transcript'))} & {f(v('SB_changed', s, 'transcript_oracle_para'))} \\\\")
    for s in ('qwen38', 'muse30', 'gemma4moe'):
        full_row(s)
    L.append('\\midrule')
    for base in ('qwen35', 'gptoss120', 'qwen38gguf'):
        d = S.get('reasoning_matched', {}).get(base, {}).get('SB')
        if not d:
            continue
        for lab in ('off', 'on'):
            a, st, ch = d['all'], d['status'] or {}, d['changed'] or {}
            rs = REASON[base + ('_think' if lab == 'on' else '')]
            L.append(f"{NAME[base]} & {rs} & {a['n']} & {f(a[f'transcript_{lab}'])} & {f(a[f'list_{lab}'])} & {100 * a[f'gap_{lab}']:.0f} & "
                     f"{f(st.get(f'transcript_{lab}'))} & {f(st.get(f'list_{lab}'))} & {f(ch.get(f'transcript_{lab}'))} & {f(ch.get(f'list_{lab}'))} \\\\")
    L.append('\\midrule')
    for s in ('gpt6sol_think', 'sonnet55_think'):
        full_row(s)
    L += ['\\bottomrule', '\\end{tabular}']
    write('final_reasoning.tex', '\n'.join(L))


def fresh():
    """Fresh sets E and F, one block per set; only conditions that finished for that model and set."""
    order = ['qwen35', 'qwen35_think', 'gptoss120', 'gptoss120_think', 'gpt6sol_think', 'sonnet55_think']
    L = ['\\begin{tabular}{llrcccccc}', '\\toprule',
         ' & & & \\multicolumn{4}{c}{All questions} & \\multicolumn{2}{c}{Changed plans} \\\\',
         'Model & Reasoning & $n$ & Quest.\\ only & Transcript & + tracker & + labelers\' list & Transcript & + labelers\' list \\\\']
    for sec, title in (('fresh_E', 'Set E (60 conversations, 533 questions, 29 changed)'), ('fresh_F', 'Set F (70 conversations, 717 questions, 64 changed)')):
        if sec not in S:
            continue
        ch = sec + '_changed'
        L += ['\\midrule', f'\\multicolumn{{9}}{{l}}{{\\emph{{{title}}}}} \\\\']
        total = S['subset_sizes']['E_questions' if sec == 'fresh_E' else 'F_questions']
        for s in order:
            if s not in S[sec] or n_of(sec, s) < 0.98 * total:  # unfinished runs are left out
                continue
            L.append(f"{NAME[s]} & {REASON[s]} & {n_of(sec, s)} & {cell(sec, s, 'ai_gold', 'q_only')} & {cell(sec, s, 'ai_gold', 'transcript', True)} & {cell(sec, s, 'ai_gold', 'hybrid')} & "
                     f"{cell(sec, s, 'ai_gold', 'transcript_oracle', True)} & {cell(ch, s, 'ai_gold', 'transcript')} & {cell(ch, s, 'ai_gold', 'transcript_oracle')} \\\\")
    L += ['\\bottomrule', '\\end{tabular}']
    write('final_fresh.tex', '\n'.join(L))


def qonly():
    q, pr = S['qonly'].get('tierB', {}), S['priors'].get('tierB', {})
    L = ['\\begin{tabular}{lc}', '\\toprule', 'Strategy (MeetingBank large, test) & Accuracy \\\\', '\\midrule',
         f"Random guessing & {q['random_guess']:.2f} \\\\", f"Always the ``nothing/none'' option & {q['always_none_option']:.2f} \\\\"]
    for s in ['qwen38', 'muse30', 'gemma4moe']:
        m = q['models'][s]
        L.append(f"{NAME[s]}, questions only & {m['acc']:.2f} \\\\ % picks none {m['picks_none_option']}")
    L.append('\\midrule')
    L.append(f"Most frequent development answer per type & {pr['dev_prior_baseline']:.2f} \\\\")
    for s in ['qwen35', 'gptoss120', 'gpt6sol_think', 'sonnet55_think']:
        g = pr['guess_control'].get(s)
        if g:
            L.append(f"{NAME[s]} ({REASON[s]}), told to guess & {g['acc']:.2f} \\\\ % n={g['n']}")
    L += ['\\bottomrule', '\\end{tabular}']
    write('final_qonly.tex', '\n'.join(L))


def appendix_full():
    """Every accuracy with its 95% interval, per section."""
    M = [('q_only', 'Q only'), ('q_only_guess', 'Q guess'), ('tracker_formal', 'Tracker'), ('transcript', 'Transcript'), ('hybrid', 'T + tracker'),
         ('transcript_oracle_para', 'T + list (reworded)'), ('transcript_oracle', 'T + list')]
    secs = [('primary_V', 'Panel-checked subset V'), ('frontier_cross_family_V', 'V, frontier readers under cross-family keys'), ('frontier_cross_family_E', 'Fresh set E, frontier readers under cross-family keys'), ('primary_V_status', 'V, status questions'), ('primary_V_changed', 'V, changed plans'),
            ('SB_all', 'Reasoning subset (MeetingBank large)'), ('SB_status', 'Reasoning subset, status questions'), ('SB_changed', 'Reasoning subset, changed plans'),
            ('fresh_E', 'Fresh set E'), ('fresh_E_changed', 'Fresh set E, changed plans'), ('fresh_F', 'Fresh set F'), ('fresh_F_changed', 'Fresh set F, changed plans'), ('full_real_test', 'Full real-meeting test sets'),
            ('full_real_test_status', 'Full real-meeting test sets, status questions')]
    def build(part):
        L = ['\\begin{tabular}{lll' + 'c' * len(M) + '}', '\\toprule', 'Model & Key & $n$ & ' + ' & '.join(n for _, n in M) + ' \\\\']
        for sec, title in part:
            if sec not in S:
                continue
            L += ['\\midrule', f'\\multicolumn{{{3 + len(M)}}}{{l}}{{\\emph{{{title}}}}} \\\\']
            for s_, d in S[sec].items():
                for key in d:
                    kn = {'ai_gold': 'AI', 'panel': 'panel', 'gpt_pair_key': 'GPT pair', 'claude_pair_key': 'Claude pair'}.get(key, key)
                    L.append(f"{NAME.get(s_, s_)} ({REASON.get(s_, '')}) & {kn} & {n_of(sec, s_, key)} & " + ' & '.join(cell(sec, s_, key, m, True) for m, _ in M) + ' \\\\')
        return '\n'.join(L + ['\\bottomrule', '\\end{tabular}'])
    write('final_appendix_full_a.tex', build(secs[:5]))
    write('final_appendix_full_b.tex', build(secs[5:9]))
    write('final_appendix_full_c.tex', build(secs[9:]))


def numbers():
    """Macros for the label-validation numbers quoted in the text (report/final/tables/final_numbers.tex)."""
    p = S['panel']; z = S['subset_sizes']; fc = p['final_consensus']; cg = p['consensus_vs_gold']
    k1 = p['pairwise_kappa_round1']
    M = {'pNq': f"{p['n_questions_labelled']:,}".replace(',', '{,}'), 'pNconv': p['n_conversations'],
         'pFleiss': f"{p['fleiss_kappa_round1']:.2f}", 'pKmin': f"{min(k1.values()):.2f}", 'pKmax': f"{max(k1.values()):.2f}",
         'pUnanOne': f"{100 * p['unanimous_round1']:.0f}", 'pUnanFinal': f"{100 * fc['unanimous_final'] / p['n_questions_labelled']:.0f}",
         'pConsN': f"{fc['letter']:,}".replace(',', '{,}'), 'pConsPct': f"{100 * fc['letter'] / p['n_questions_labelled']:.1f}",
         'pX': fc['X_flawed_or_none'], 'pAmbig': fc['ambiguous_no_majority'],
         'pAgreeGold': f"{100 * cg['agreement_on_consensus_items']:.1f}", 'pKappaGold': f"{cg['kappa_on_consensus_items']:.2f}",
         'pGoldConfirmed': f"{100 * cg['gold_confirmed_share_of_all']:.1f}", 'pDisagree': len(p['disagreements_with_gold']),
         'pNewKappa': f"{p['new_annotators_only']['kappa_between']:.2f}",
         'pNewAgreeGold': f"{100 * p['new_annotators_only']['gold_agreement_when_they_agree']:.1f}",
         'pChangedConfirmed': f"{100 * p['by_changed_plan']['True']['gold_confirmed']:.1f}", 'pChangedN': p['by_changed_plan']['True']['n'],
         'vNq': z['V_questions'], 'vNconv': z['V_conversations'], 'vChanged': z['V_changed_plan'], 'vKeyed': z['V_with_panel_key'],
         'sbNq': f"{z['SB_questions']:,}".replace(',', '{,}'), 'sbNconv': z['SB_conversations'], 'sbChanged': z['SB_changed_plan']}
    for a, nm in (('opus55', 'Opus'), ('sonnet55', 'Sonnet'), ('gpt6sol', 'Sol'), ('gpt6luna', 'Luna')):
        M['pGold' + nm] = f"{p['annotator_vs_gold_round1'][a]['kappa']:.2f}"
    h = p.get('human')
    if h:
        f2 = lambda x: '--' if x is None else f'{x:.2f}'
        M.update({'hN': h['n'], 'hNconv': h['n_conversations'], 'hGoldAgree': f"{100 * h['human_vs_gold_agreement']:.0f}",
                  'hPanelAgree': f"{100 * h['human_vs_panel_agreement']:.0f}", 'hKappaGold': f2(h['human_vs_gold_kappa']),
                  'hKappaPanel': f2(h['human_vs_panel_kappa']), 'hX': h['human_X']})
    else:
        M.update({k: '\\textbf{[pending]}' for k in ('hN', 'hNconv', 'hGoldAgree', 'hPanelAgree', 'hKappaGold', 'hKappaPanel', 'hX')})
    # reasoning off vs on, matched questions (reasoning subset)
    for base, tag in (('qwen35', 'rQ'), ('gptoss120', 'rG'), ('qwen38gguf', 'rM')):
        d = S.get('reasoning_matched', {}).get(base, {}).get('SB')
        if not d:
            continue
        r = d['all']; ps = lambda x: ('%.3f' % x) if x >= 0.001 else '<0.001'
        M.update({tag + 'N': f"{r['n']:,}".replace(',', '{,}'), tag + 'Toff': f"{r['transcript_off']:.2f}", tag + 'Ton': f"{r['transcript_on']:.2f}",
                  tag + 'Loff': f"{r['list_off']:.2f}", tag + 'Lon': f"{r['list_on']:.2f}",
                  tag + 'Goff': f"{100 * r['gap_off']:.0f}", tag + 'Gon': f"{100 * r['gap_on']:.0f}",
                  tag + 'GonLo': f"{100 * r['gap_ci_on'][0]:.0f}", tag + 'GonHi': f"{100 * r['gap_ci_on'][1]:.0f}",
                  tag + 'Lost': r['unanswered_transcript_on'], tag + 'LostPct': f"{100 * r['unanswered_transcript_on'] / r['n']:.0f}",
                  tag + 'LostList': r['unanswered_list_on'],
                  tag + 'AnsN': f"{r['answered_on']['n']:,}".replace(',', '{,}'), tag + 'AnsT': f"{r['answered_on']['transcript']:.2f}", tag + 'AnsL': f"{r['answered_on']['list']:.2f}",
                  tag + 'AnsG': f"{100 * (r['answered_on']['list'] - r['answered_on']['transcript']):.0f}",
                  tag + 'P': ps(r['transcript_on_vs_off']['p']), tag + 'Nconv': r['n_conversations'],
                  tag + 'GoffLo': f"{100 * r['gap_ci_off'][0]:.0f}", tag + 'GoffHi': f"{100 * r['gap_ci_off'][1]:.0f}"})
        st = d.get('status')
        if st:
            M.update({tag + 'StN': st['n'], tag + 'StToff': f"{st['transcript_off']:.2f}", tag + 'StTon': f"{st['transcript_on']:.2f}", tag + 'StLon': f"{st['list_on']:.2f}", tag + 'StGon': f"{100 * st['gap_on']:.0f}", tag + 'StGoff': f"{100 * st['gap_off']:.0f}"})
        c = d.get('changed')
        if c:
            M.update({tag + 'ChN': c['n'], tag + 'ChToff': f"{c['transcript_off']:.2f}", tag + 'ChTon': f"{c['transcript_on']:.2f}",
                      tag + 'ChLoff': f"{c['list_off']:.2f}", tag + 'ChLon': f"{c['list_on']:.2f}"})
        t = r.get('tracker')
        if t:
            M.update({tag + 'TrN': t['n'], tag + 'TrToff': f"{t['transcript_off']:.2f}", tag + 'TrHoff': f"{t['hybrid_off']:.2f}", tag + 'TrLoff': f"{t['tracker_formal_off']:.2f}",
                      tag + 'TrTon': f"{t['transcript_on']:.2f}", tag + 'TrHon': f"{t['hybrid_on']:.2f}", tag + 'TrLon': f"{t['tracker_formal_on']:.2f}"})
    flag = '\\newif\\ifhuman\n' + ('\\humantrue' if h else '\\humanfalse') + '\n'
    write('final_numbers.tex', flag + '\n'.join(f'\\newcommand{{\\{k}}}{{{v}}}' for k, v in M.items()) + '\n')
    # panel table
    names = {'opus55': 'Claude Opus 5.5$^\\dagger$', 'sonnet55': 'Claude Sonnet 5.5', 'gpt6sol': 'GPT-6-sol$^\\dagger$', 'gpt6luna': 'GPT-6-luna'}
    order = list(names)
    L = ['\\begin{tabular}{lccccc}', '\\toprule', ' & Opus & Sonnet & sol & luna & vs.\\ AI labels \\\\', '\\midrule']
    for i, a in enumerate(order):
        cells = []
        for j, b in enumerate(order):
            cells.append('--' if i == j else (f"{k1.get(a + '|' + b, k1.get(b + '|' + a)):.2f}" if j > i else ''))
        L.append(f"{names[a]} & " + ' & '.join(cells) + f" & {p['annotator_vs_gold_round1'][a]['kappa']:.2f} \\\\")
    L += ['\\midrule', f"Panel consensus & \\multicolumn{{4}}{{c}}{{Fleiss $\\kappa$ = {p['fleiss_kappa_round1']:.2f}}} & {cg['kappa_on_consensus_items']:.2f} \\\\",
          '\\bottomrule', '\\end{tabular}']
    write('final_panel.tex', '\n'.join(L))
    # by tier / type
    L = ['\\begin{tabular}{lrrrr}', '\\toprule', 'Subset & Questions & Label confirmed & Panel disagrees & No consensus \\\\', '\\midrule']
    lab = {'tierA': 'MeetingBank small (A)', 'tierB': 'MeetingBank large (B)', 'tierD': 'AMI (D)', 'tierE': 'Fresh set E', 'True': 'Changed plan', 'False': 'No changed plan'}
    head = {'by_tier': 'By dataset', 'by_type': 'By question type', 'by_changed_plan': 'By changed-plan status'}
    for grp in ('by_tier', 'by_type', 'by_changed_plan'):
        L.append(f'\\multicolumn{{5}}{{l}}{{\\emph{{{head[grp]} (each block sums to all {p["n_questions_labelled"]} questions)}}}} \\\\')
        for k, v in p[grp].items():
            L.append(f"{lab.get(k, k.replace('_', ' ').capitalize())} & {v['n']} & {100 * v['gold_confirmed']:.1f}\\% & {v['consensus_disagrees_with_gold']} & {v['X'] + v['ambiguous']} \\\\")
        L.append('\\midrule')
    L[-1] = '\\bottomrule'; L.append('\\end{tabular}')
    write('final_panel_breakdown.tex', '\n'.join(L))


if __name__ == '__main__':
    primary(); reasoning(); fresh(); qonly(); appendix_full(); numbers()
