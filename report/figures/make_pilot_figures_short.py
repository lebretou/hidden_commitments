"""Plain-language, half-width versions of the first midterm's two figures, for the short report (report/midterm_short.tex).
Same data as make_figures.py (analysis/pilot_results.json); labels, wording and size change so the text stays legible at
half the page width. Outputs figures/pilot_results_short.{pdf,png} and figures/pilot_record_short.{pdf,png}."""
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
ROOT = Path(__file__).resolve().parents[1]
A = json.loads((ROOT / 'analysis/pilot_results.json').read_text())
plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 8, 'pdf.fonttype': 42, 'ps.fonttype': 42,
                     'axes.spines.top': False, 'axes.spines.right': False})
methods = ['transcript', 'generated_summary', 'tracker', 'reference_summary', 'question_only']
labels = ['Transcript', 'Model-written summary', 'Pilot tracker notes', 'Official summary', 'Questions only']
colors = ['#245B78', '#248176', '#C37928', '#82919B', '#55545D']
lookup = {(r['domain'], r['method']): r for r in A['summary'] if r['split'] == 'pilot'}

fig, axs = plt.subplots(1, 2, figsize=(4.4, 2.35), sharey=True)
for ax, domain, title in zip(axs, ['meetingbank', 'synthetic'], ['Meetings', 'Synthetic dialogues']):
    for y, (m, color) in enumerate(zip(methods, colors)):
        row = lookup.get((domain, m))
        if row:
            assert row['n'] == 24
            ax.barh(y, row['correct'], height=.56, color=color, zorder=3)
            ax.text(row['correct'] + .5, y, f"{row['correct']}", va='center', fontsize=7.5)
        else:
            ax.text(.5, y, 'n/a', va='center', color='#697780', fontsize=7.5, style='italic')
    ax.set_title(title, loc='left', fontweight='bold', fontsize=8.5, pad=6)
    ax.set_xlim(0, 28); ax.set_xticks([0, 12, 24]); ax.set_xlabel('Correct of 24', fontsize=7.5)
    ax.set_yticks(range(5), labels); ax.tick_params(axis='y', length=0, pad=4); ax.tick_params(axis='x', labelsize=7.5)
    ax.grid(axis='x', color='#DEE3E6', lw=.6, zorder=0); ax.spines['left'].set_visible(False); ax.spines['bottom'].set_color('#AAB4BB')
axs[0].invert_yaxis(); fig.subplots_adjust(left=.32, right=.98, bottom=.2, top=.88, wspace=.12)
for ext in ('pdf', 'png'):
    fig.savefig(ROOT / f'figures/pilot_results_short.{ext}', dpi=220, bbox_inches='tight')
plt.close(fig)

fig, ax = plt.subplots(figsize=(4.4, 2.35)); ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis('off')
def box(x, y, w, h, color):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle='round,pad=0.012,rounding_size=0.012', facecolor=color, edgecolor='#CBD4D9', lw=.8))
box(.01, .33, .47, .64, '#F0F4F6'); box(.52, .33, .47, .64, '#F8F2E9')
ax.text(.03, .93, 'Meeting excerpt (pilot, mb_00)', fontsize=7.5, fontweight='bold', va='top', color='#245B78')
ax.text(.03, .82, 'End of the previous item:', fontsize=7, fontweight='bold', va='top')
ax.text(.03, .74, '"Motion carries. Thank you.\nNext item, please"', fontsize=7, va='top', linespacing=1.3)
ax.text(.03, .58, 'Current item:', fontsize=7, fontweight='bold', va='top')
ax.text(.03, .50, '"Recommendation to authorize\nthe city manager to execute\nall documents"', fontsize=7, va='top', linespacing=1.3)
ax.text(.54, .93, "Pilot tracker's record", fontsize=7.5, fontweight='bold', va='top', color='#97591E')
ax.text(.54, .82, 'Owner: city manager\nTask: execute the documents\nStatus: committed\nMarked uncertain: no\nEvidence: "Motion carries"',
        fontsize=7, va='top', linespacing=1.45)
ax.annotate('', xy=(.515, .65), xytext=(.485, .65), arrowprops={'arrowstyle': '->', 'color': '#657781', 'lw': 1.1})
box(.01, .02, .98, .25, '#E8F2EE')
ax.text(.03, .22, '3 of 3 questions correct, but the record is wrong.', fontsize=7.5, fontweight='bold', va='top', color='#216852')
ax.text(.03, .12, 'An authorization is not an acceptance, and the quoted\nvote belongs to the previous item.', fontsize=7, va='top', color='#485A64', linespacing=1.3)
fig.subplots_adjust(left=.01, right=.99, bottom=.02, top=.98)
for ext in ('pdf', 'png'):
    fig.savefig(ROOT / f'figures/pilot_record_short.{ext}', dpi=220, bbox_inches='tight')
plt.close(fig)
print('Generated pilot_results_short and pilot_record_short (PDF and PNG).')
