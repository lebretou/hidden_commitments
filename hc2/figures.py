"""Aggregate scores into report tables and figures.

Reads results_v2/scores/<subject>_<tier>.json; writes results_v2/summary.json, report/figures/*.pdf|png and
report/tables/*.tex. Palette: validated categorical slots 1-3 (dataviz reference palette, all-pairs PASS);
the aqua slot is below 3:1 contrast, so each model also gets a distinct marker shape and the legend is always
shown (secondary encoding).
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
SC = REPO / 'results_v2' / 'scores'
FIG = REPO / 'report' / 'figures'; TAB = REPO / 'report' / 'tables'
SUBJECTS = [('qwen38', 'Qwen3.8-27B'), ('muse30', 'Muse-Glimmer-30B'), ('gemma4moe', 'Gemma-4-26B-A4B')]
COLORS = {'qwen38': '#2a78d6', 'muse30': '#eb6834', 'gemma4moe': '#1baf7a'}
MARKERS = {'qwen38': 'o', 'muse30': 's', 'gemma4moe': 'D'}
TIERS = [('tierA', 'MeetingBank A'), ('tierB', 'MeetingBank B'), ('tierC', 'Synthetic C'), ('tierD', 'AMI D')]
METHODS = [('transcript', 'Transcript'), ('hybrid', 'Transcript + tracker'), ('tracker_formal', 'Tracker (ours)'),
           ('tracker_novalid', 'Tracker, no validator'), ('oneshot_formal', 'One-shot extraction'),
           ('legacy_ledger', 'v0.2 ledger'), ('gen_summary', 'Generated summary'),
           ('reference_summary', 'Reference summary*'), ('q_only', 'Questions only')]
INK = '#0b0b0b'; INK2 = '#52514e'; GRID = '#e4e3df'
plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 9, 'pdf.fonttype': 42, 'axes.spines.top': False,
                     'axes.spines.right': False, 'axes.edgecolor': '#9a9993', 'axes.labelcolor': INK,
                     'xtick.color': INK2, 'ytick.color': INK})


def load():
    S = {}
    for f in SC.glob('*.json'):
        if f.stem.startswith('probe'):
            continue
        subj, tier = f.stem.rsplit('_', 1)
        S[(subj, tier)] = json.loads(f.read_text())
    return S


def fig_qa(S):
    tiers = [t for t in TIERS if any((s, t[0]) in S for s, _ in SUBJECTS)]
    fig, axs = plt.subplots(1, len(tiers), figsize=(2.6 * len(tiers) + 1.6, 3.6), sharey=True, squeeze=False)
    axs = axs[0]
    ys = list(range(len(METHODS)))
    for ax, (tier, tname) in zip(axs, tiers):
        for k, (s, sname) in enumerate(SUBJECTS):
            sc = S.get((s, tier))
            if not sc:
                continue
            for y, (m, _) in zip(ys, METHODS):
                v = sc['qa'].get(m)
                if not v:
                    continue
                yy = y + (k - 1) * 0.22
                ax.plot(v['ci95'], [yy, yy], color=COLORS[s], lw=1.6, solid_capstyle='round', zorder=2)
                ax.plot(v['acc'], yy, MARKERS[s], color=COLORS[s], ms=5, mec='white', mew=0.8, zorder=3,
                        label=sname if y == 0 else None)
            ch = sc['qa'].get('q_only', {}).get('chance')
        if ch:
            ax.axvline(ch, color=INK2, lw=0.8, ls=(0, (3, 3)), zorder=1)
            ax.text(ch + 0.02, -0.75, 'chance', color=INK2, fontsize=7, ha='left')
        ax.set_title(tname, loc='left', fontsize=9, fontweight='bold', color=INK)
        ax.set_xlim(0, 1.02); ax.set_xticks([0, .25, .5, .75, 1], ['0', '.25', '.5', '.75', '1']); ax.grid(axis='x', color=GRID, lw=0.6, zorder=0)
        ax.set_xlabel('QA accuracy (95% CI)')
    axs[0].set_yticks(ys, [n for _, n in METHODS]); axs[0].invert_yaxis(); axs[0].tick_params(axis='y', length=0)
    h, l = axs[0].get_legend_handles_labels()
    fig.legend(h, l, loc='lower center', ncol=3, frameon=False, bbox_to_anchor=(0.55, -0.02))
    fig.subplots_adjust(left=0.2, right=0.98, bottom=0.25, top=0.9, wspace=0.18)
    for ext in ('pdf', 'png'):
        fig.savefig(FIG / f'qa_by_method.{ext}', dpi=220, bbox_inches='tight')
    plt.close(fig)


def fig_levels(S):
    """Synthetic difficulty curve: QA accuracy by level for key methods (one panel per model)."""
    rows = [(s, n) for s, n in SUBJECTS if (s, 'tierC') in S]
    if not rows:
        return
    keym = [('transcript', 'Transcript', '#2a78d6', 'o'), ('hybrid', 'Transcript + tracker', '#eb6834', 's'),
            ('tracker_formal', 'Tracker (ours)', '#1baf7a', 'D'), ('gen_summary', 'Generated summary', '#eda100', '^')]
    fig, axs = plt.subplots(1, len(rows), figsize=(3.0 * len(rows), 2.8), sharey=True, squeeze=False)
    for ax, (s, sname) in zip(axs[0], rows):
        lv = S[(s, 'tierC')]['qa_by_level']
        for m, mn, c, mk in keym:
            if m not in lv:
                continue
            xs = ['easy', 'medium', 'hard']; vals = [lv[m].get(x, {}).get('acc') for x in xs]
            ax.plot(range(3), vals, '-', color=c, lw=2, marker=mk, ms=6, mec='white', mew=0.8, label=mn)
        ax.set_xticks(range(3), ['easy', 'medium', 'hard']); ax.set_ylim(0, 1)
        ax.grid(axis='y', color=GRID, lw=0.6); ax.set_title(sname, loc='left', fontsize=9, fontweight='bold')
    axs[0][0].set_ylabel('QA accuracy (synthetic)')
    h, l = axs[0][0].get_legend_handles_labels()
    fig.legend(h, l, loc='lower center', ncol=4, frameon=False, bbox_to_anchor=(0.5, -0.06))
    fig.subplots_adjust(bottom=0.25, wspace=0.08)
    for ext in ('pdf', 'png'):
        fig.savefig(FIG / f'synthetic_levels.{ext}', dpi=220, bbox_inches='tight')
    plt.close(fig)


def tables(S):
    TAB.mkdir(parents=True, exist_ok=True)
    tiers = [t for t in TIERS if any((s, t[0]) in S for s, _ in SUBJECTS)]
    # QA table: rows = methods, cols = model x tier
    lines = [r'\begin{tabular}{l' + 'c' * (len(SUBJECTS) * len(tiers)) + '}', r'\toprule',
             ' & ' + ' & '.join(rf'\multicolumn{{{len(SUBJECTS)}}}{{c}}{{{tn}}}' for _, tn in tiers) + r' \\',
             ' & ' + ' & '.join(['Q', 'M', 'G'] * len(tiers)) + r' \\', r'\midrule']
    for m, mn in METHODS:
        cells = []
        for t, _ in tiers:
            vals = {s: (S.get((s, t)) or {}).get('qa', {}).get(m, {}).get('acc') for s, _ in SUBJECTS}
            for s, _ in SUBJECTS:
                v = vals[s]; cells.append('--' if v is None else f'{v:.2f}')
        lines.append(mn.replace('*', r'$^*$') + ' & ' + ' & '.join(cells) + r' \\')
    nq = ' & '.join(f"{(S.get((SUBJECTS[0][0], t)) or {}).get('n_questions', '')}" for t, _ in tiers)
    lines += [r'\midrule', r'\multicolumn{' + str(1 + len(SUBJECTS) * len(tiers)) + r'}{l}{\footnotesize Q = Qwen3.8-27B, M = Muse-Glimmer-30B, G = Gemma-4-26B-A4B. $^*$final checkpoint only.}\\',
              r'\bottomrule', r'\end{tabular}']
    (TAB / 'qa.tex').write_text('\n'.join(lines))
    # Extraction table (judge-aligned)
    ex = ['tracker_formal', 'tracker_novalid', 'oneshot_formal', 'legacy_ledger']
    lines = [r'\begin{tabular}{ll' + 'ccc' * len(SUBJECTS) + '}', r'\toprule',
             ' & & ' + ' & '.join(rf'\multicolumn{{3}}{{c}}{{{n}}}' for _, n in SUBJECTS) + r' \\',
             'Tier & Method & ' + ' & '.join(['F1', 'State', 'Tok/c'] * len(SUBJECTS)) + r' \\', r'\midrule']
    for t, tn in tiers:
        for m in ex:
            cells = []
            for s, _ in SUBJECTS:
                sc = S.get((s, t)) or {}
                e = ((sc.get('extraction') or {}).get(m) or {}).get('judge') or {}
                c = (sc.get('cost') or {}).get(m) or {}
                cells += [f"{e['f1']:.2f}" if e.get('f1') is not None else '--',
                          f"{e['state_acc']:.2f}" if e.get('state_acc') is not None else '--',
                          f"{(c.get('prompt', 0) + c.get('completion', 0)) / 1000:.0f}k" if c else '--']
            lines.append(f"{tn} & {dict(METHODS)[m]} & " + ' & '.join(cells) + r' \\')
        lines.append(r'\midrule')
    lines[-1] = r'\bottomrule'; lines.append(r'\end{tabular}')
    (TAB / 'extraction.tex').write_text('\n'.join(lines))


LADDER = [('transcript', 'Transcript'), ('hybrid', '+ tracker labels (json)'), ('hyb_framed_tracker', '+ tracker labels (framed)'),
          ('hybbest_recall', '+ recall-pass labels'), ('transcript_oracle_para', '+ gold labels, paraphrased'),
          ('transcript_oracle', '+ gold labels, verbatim')]


def fig_supplement(S, ladder=None, tier_names=None, name='supplement'):
    """Primary comparison (D-035): transcript alone vs transcript + labels, with gold-label ceilings.
    ladder / tier_names override the row and panel labels (the short report uses plain-language labels)."""
    LADDER_ = ladder or LADDER
    tiers = [(t, (tier_names or {}).get(t, n)) for t, n in TIERS if any((s, t) in S for s, _ in SUBJECTS)]
    fig, axs = plt.subplots(1, len(tiers), figsize=(2.4 * len(tiers) + 1.9, 2.9), sharey=True, squeeze=False)
    axs = axs[0]; ys = list(range(len(LADDER_)))
    for ax, (tier, tname) in zip(axs, tiers):
        for k, (s, sname) in enumerate(SUBJECTS):
            sc = S.get((s, tier))
            if not sc:
                continue
            for y, (m, _) in zip(ys, LADDER_):
                v = sc['qa'].get(m)
                if not v:
                    continue
                yy = y + (k - 1) * 0.22
                ax.plot(v['ci95'], [yy, yy], color=COLORS[s], lw=1.6, solid_capstyle='round', zorder=2)
                ax.plot(v['acc'], yy, MARKERS[s], color=COLORS[s], ms=5, mec='white', mew=0.8, zorder=3,
                        label=sname if y == 0 else None)
        ax.axhline(3.5, color=GRID, lw=0.8)
        ax.set_title(tname, loc='left', fontsize=9, fontweight='bold', color=INK)
        ax.set_xlim(0.6, 1.005); ax.set_xticks([.6, .7, .8, .9, 1], ['.6', '.7', '.8', '.9', '1'])
        ax.grid(axis='x', color=GRID, lw=0.6, zorder=0); ax.set_xlabel('QA accuracy (95% CI)')
    axs[0].set_yticks(ys, [n for _, n in LADDER_]); axs[0].invert_yaxis(); axs[0].tick_params(axis='y', length=0)
    h, l = axs[0].get_legend_handles_labels()
    fig.legend(h, l, loc='lower center', ncol=3, frameon=False, bbox_to_anchor=(0.55, -0.03))
    fig.subplots_adjust(left=0.22, right=0.98, bottom=0.28, top=0.9, wspace=0.15)
    for ext in ('pdf', 'png'):
        fig.savefig(FIG / f'{name}.{ext}', dpi=220, bbox_inches='tight')
    plt.close(fig)


FDR = {}  # table name -> {cell key: {'p': raw, 'q': BH-adjusted}}; written to results_v2/fdr.json


def bh(ps):
    """Benjamini-Hochberg adjusted q-values for a list of p-values (None entries stay None)."""
    idx = sorted((p, i) for i, p in enumerate(ps) if p is not None)
    m = len(idx); q = [None] * len(ps); run = 1.0
    for rank in range(m, 0, -1):
        p, i = idx[rank - 1]; run = min(run, p * m / rank); q[i] = run
    return q


def _star(q):
    return '' if q is None else ('$^{**}$' if q < 0.01 else '$^{*}$' if q < 0.05 else '')


def _grid_table(S, rows, tiers, name, value, note):
    """rows: list of (label, method) or (None, section title). value(score, method) -> str."""
    nc = 1 + len(SUBJECTS) * len(tiers)
    lines = [r'\begin{tabular}{l' + 'c' * (nc - 1) + '}', r'\toprule',
             ' & ' + ' & '.join(rf'\multicolumn{{{len(SUBJECTS)}}}{{c}}{{{tn}}}' for _, tn in tiers) + r' \\',
             ' & ' + ' & '.join(['Q', 'M', 'G'] * len(tiers)) + r' \\', r'\midrule']
    for lab, m in rows:
        if lab is None:
            lines.append(rf'\multicolumn{{{nc}}}{{l}}{{\textit{{{m}}}}} \\'); continue
        cells = [(value(S.get((s, t)) or {}, m), f'{s}|{t}|{m}') for t, _ in tiers for s, _ in SUBJECTS]
        lines.append((lab, cells))
    flat = [c for l in lines if isinstance(l, tuple) for c in l[1]]
    qs = dict(zip([k for (_, k) in flat], bh([v[1] if isinstance(v, tuple) else None for v, _ in flat])))
    FDR[name] = {k: {'p': v[1], 'q': qs[k]} for v, k in flat if isinstance(v, tuple) and v[1] is not None}
    out = []
    for l in lines:
        if isinstance(l, tuple):
            out.append(l[0] + ' & ' + ' & '.join((v[0] + _star(qs[k])) if isinstance(v, tuple) else v for v, k in l[1]) + r' \\')
        else:
            out.append(l)
    out += [r'\midrule', rf'\multicolumn{{{nc}}}{{l}}{{\footnotesize {note}}}\\', r'\bottomrule', r'\end{tabular}']
    (TAB / name).write_text('\n'.join(out))


def _acc_delta(ref):
    def f(sc, m):
        q = sc.get('qa', {})
        if m not in q:
            return '--'
        if m == ref or ref not in q:
            return f"{q[m]['acc']:.3f}"
        p = (sc.get('paired', {}).get(f'{ref}_vs_{m}') or {}).get('p_mcnemar')
        d = (q[m]['acc'] - q[ref]['acc']) * 100
        return (f"{d:+.1f}", p)
    return f


def tables_ablation(S):
    tiers = [t for t in TIERS if any((s, t[0]) in S for s, _ in SUBJECTS)]
    note = (r'Transcript row: accuracy. Other rows: points vs.\ transcript alone (McNemar, Benjamini--Hochberg within this table: $^{*}q<.05$, $^{**}q<.01$).')
    rows = [('Transcript', 'transcript'), (None, 'A: label format (tracker labels)'),
            ('json', 'hybrid'), ('compact', 'hyb_compact_tracker'), ('framed', 'hyb_framed_tracker'), ('inline', 'hyb_inline_tracker'),
            (None, 'A: label format (gold labels)'), ('json', 'transcript_oracle'), ('compact', 'hyb_compact_gold'),
            ('framed', 'hyb_framed_gold'), ('inline', 'hyb_inline_gold'), ('json, paraphrased', 'transcript_oracle_para'),
            (None, 'B: label production (framed)'), ('T0 no semantic validator', 'hybbest_novalid'), ('T1 validator + repair (ours)', 'hybbest_formal'),
            ('T2 validator, drop', 'hybbest_drop'), ('T2-S drop, structural repair', 'hybbest_dropS'), ('T3 T1 + recall pass', 'hybbest_recall')]
    _grid_table(S, rows, tiers, 'ablation_supplement.tex', _acc_delta('transcript'), note)
    note2 = r'T1 row: accuracy. Other rows: points vs.\ T1 (McNemar, BH within table: $^{*}q<.05$, $^{**}q<.01$). Labels only, no transcript.'
    rows2 = [('T1 validator + repair (ours)', 'tracker_formal'), ('T0 no semantic validator', 'tracker_novalid'),
             ('T2 validator, drop', 'tracker_drop'), ('T2-S drop, structural repair', 'tracker_dropS'), ('T3 T1 + recall pass', 'tracker_recall'),
             ('Gold labels, paraphrased', 'oracle_para_state'), ('Gold labels, verbatim', 'oracle_state')]
    _grid_table(S, rows2, tiers, 'ablation_labels_only.tex', _acc_delta('tracker_formal'), note2)
    def rec(sc, m):
        e = ((sc.get('extraction') or {}).get(m) or {}).get('judge') or {}
        return '--' if e.get('recall') is None else f"{e['precision']:.2f}/{e['recall']:.2f}"
    rows3 = [('T1 validator + repair (ours)', 'tracker_formal'), ('T0 no semantic validator', 'tracker_novalid'),
             ('T2 validator, drop', 'tracker_drop'), ('T2-S drop, structural repair', 'tracker_dropS'), ('T3 T1 + recall pass', 'tracker_recall')]
    _grid_table(S, rows3, tiers, 'ablation_extraction.tex', rec, 'Judge-aligned precision/recall of tracker records against gold, all checkpoints.')


def tables_slices():
    f = REPO / 'results_v2' / 'slices_test.json'
    if not f.exists():
        return
    d = json.loads(f.read_text())
    types = ['status', 'owner', 'deadline', 'condition', 'condition_resolution', 'revision']
    lines = [r'\begin{tabular}{l' + 'r' * (len(types) + 2) + '}', r'\toprule',
             'Tier & ' + ' & '.join(t.replace('condition_resolution', 'cond.\\ res.').replace('_', ' ') for t in types) + r' & changed & total \\', r'\midrule']
    for t, tn in TIERS:
        m = d['mix'][t]
        lines.append(tn + ' & ' + ' & '.join(str(m['types'].get(x, 0)) for x in types) +
                     f" & {m['n_changed']} ({m['n_changed'] / m['n']:.0%}) & {m['n']}".replace('%', r'\%') + r' \\')
    lines += [r'\bottomrule', r'\end{tabular}']
    (TAB / 'question_mix.tex').write_text('\n'.join(lines))
    meths = [('Transcript', 'transcript'), ('+ tracker labels (json)', 'hybrid'), ('+ tracker labels (framed)', 'hybbest_formal'),
             ('+ recall-pass labels', 'hybbest_recall'), ('Tracker labels only', 'tracker_formal'), ('+ gold labels, paraphrased', 'transcript_oracle_para')]
    lines = [r'\begin{tabular}{l' + 'c' * 6 + '}', r'\toprule',
             r' & \multicolumn{3}{c}{MeetingBank B (n = %d)} & \multicolumn{3}{c}{Synthetic C (n = %d)} \\' % (d['mix']['tierB']['n_changed'], d['mix']['tierC']['n_changed']),
             r' & Q & M & G & Q & M & G \\', r'\midrule']
    grid = []
    for lab, m in meths:
        for t in ('tierB', 'tierC'):
            for s, _ in SUBJECTS:
                v = d['changed'].get(f'{s}_{t}', {}).get(m)
                p = None if not v or m == 'transcript' else (v.get('vs_transcript') or {}).get('p_mcnemar')
                grid.append((lab, f'{s}|{t}|{m}', v, p))
    qs = bh([g[3] for g in grid])
    FDR['changed_plan.tex'] = {g[1]: {'p': g[3], 'q': q} for g, q in zip(grid, qs) if g[3] is not None}
    for lab, _ in meths:
        cells = [('--' if not v else f"{v['acc']:.3f}" + _star(q)) for (l, k, v, p), q in zip(grid, qs) if l == lab]
        lines.append(lab + ' & ' + ' & '.join(cells) + r' \\')
    lines += [r'\midrule', r'\multicolumn{7}{l}{\footnotesize Questions about a record revised, cancelled, declined, released, delegated or expired before the checkpoint.}\\',
              r'\multicolumn{7}{l}{\footnotesize McNemar vs.\ transcript, Benjamini--Hochberg within this table: $^{*}q<.05$, $^{**}q<.01$.}\\', r'\bottomrule', r'\end{tabular}']
    (TAB / 'changed_plan.tex').write_text('\n'.join(lines))


def tables_hypo():
    f = REPO / 'results_v2' / 'scores_hypo' / 'conditional_only_test.json'
    if not f.exists():
        return
    d = json.loads(f.read_text())
    meths = [('Questions only', 'q_only'), ('Transcript', 'transcript'), ('Tracker labels only', 'tracker_formal'), ('Transcript + tracker labels', 'hybrid')]
    cols = [(s, t) for t in ('tierB', 'tierC', 'pooled') for s, _ in SUBJECTS]
    ns = {t: d.get(f'qwen38/{t}', {}).get('qa', {}).get('transcript', {}) for t in ('tierB', 'tierC', 'pooled')}
    lines = [r'\begin{tabular}{l' + 'c' * len(cols) + '}', r'\toprule',
             ' & ' + ' & '.join(rf"\multicolumn{{3}}{{c}}{{{n} (n = {ns[t].get('n', '?')}, {ns[t].get('n_conv', '?')} conv.)}}"
                                for t, n in (('tierB', 'B'), ('tierC', 'C'), ('pooled', 'Pooled'))) + r' \\',
             ' & ' + ' & '.join(['Q', 'M', 'G'] * 3) + r' \\', r'\midrule']
    for lab, m in meths:
        cells = [f"{d[f'{s}/{t}']['qa'][m]['acc']:.2f}" if m in d.get(f'{s}/{t}', {}).get('qa', {}) else '--' for s, t in cols]
        lines.append(lab + ' & ' + ' & '.join(cells) + r' \\')
    lines += [r'\bottomrule', r'\end{tabular}']
    (TAB / 'hypothetical.tex').write_text('\n'.join(lines))


SHORT_TIERS = {'tierA': 'MeetingBank (small)', 'tierB': 'MeetingBank (large)', 'tierC': 'Synthetic', 'tierD': 'AMI'}
SHORT_LADDER = [('transcript', 'Transcript'), ('hybrid', "+ our tracker's list"), ('hyb_framed_tracker', "+ tracker's list, with caution note"),
                ('hybbest_recall', "+ tracker's list, extra search pass"), ('transcript_oracle_para', "+ labelers' list, reworded"),
                ('transcript_oracle', "+ labelers' list")]


def table_short(S):
    """Compact main table for the short midterm report: selected sources, all tiers, three models."""
    rows = [('Questions only (control)', 'q_only'), ('Official meeting summary (end only)', 'reference_summary'), ('Model-written summary', 'gen_summary'),
            ('Single pass (all commitments at once)', 'oneshot_formal'), ("Our tracker's list only", 'tracker_formal'),
            ('Transcript', 'transcript'), ("Transcript + our tracker's list", 'hybrid'), ("Transcript + labelers' list, reworded", 'transcript_oracle_para')]
    tiers = [(t, SHORT_TIERS.get(t, n)) for t, n in TIERS if any((s, t) in S for s, _ in SUBJECTS)]
    def val(sc, m):
        v = (sc.get('qa') or {}).get(m)
        return '--' if not v else f"{v['acc']:.2f}"
    nc = 1 + len(SUBJECTS) * len(tiers)
    lines = [r'\begin{tabular}{l' + 'c' * (nc - 1) + '}', r'\toprule',
             ' & ' + ' & '.join(rf'\multicolumn{{{len(SUBJECTS)}}}{{c}}{{{tn}}}' for _, tn in tiers) + r' \\',
             ' & ' + ' & '.join(['Q', 'M', 'G'] * len(tiers)) + r' \\', r'\midrule']
    for i, (lab, m) in enumerate(rows):
        if i == 5:
            lines.append(r'\midrule')
        lines.append(lab + ' & ' + ' & '.join(val(S.get((s, t)) or {}, m) for t, _ in tiers for s, _ in SUBJECTS) + r' \\')
    lines += [r'\bottomrule', r'\end{tabular}']
    (TAB / 'short_main.tex').write_text('\n'.join(lines))


def main():
    FIG.mkdir(parents=True, exist_ok=True)
    S = load()
    summary = {f'{s}_{t}': {'qa': v['qa'], 'extraction': v['extraction'], 'paired': v['paired'], 'cost': v['cost'],
                            'n_questions': v['n_questions'], 'n_conversations': v['n_conversations']} for (s, t), v in S.items()}
    (REPO / 'results_v2' / 'summary.json').write_text(json.dumps(summary, indent=1))
    fig_qa(S); fig_levels(S); tables(S); fig_supplement(S); tables_ablation(S); tables_slices(); tables_hypo(); table_short(S)
    fig_supplement(S, SHORT_LADDER, SHORT_TIERS, 'supplement_short')
    (REPO / 'results_v2' / 'fdr.json').write_text(json.dumps(FDR, indent=1))
    print('wrote', sorted(f'{s}_{t}' for s, t in S))


if __name__ == '__main__':
    main()
