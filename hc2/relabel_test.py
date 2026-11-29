"""Pre-registered adoption test for guide v2.5 (D-033): Claude-vs-Codex agreement on the fixed 40 conversations,
under v2.4 (tag `final`) vs v2.5 (tag `r3`). Adopt iff judge-aligned F1 improves by >= 0.03 and matched state accuracy
drops by no more than 0.02."""
import json
from pathlib import Path

from .judge import compare_with_judge
from .metrics import summarize, compare_states

ANN = Path(__file__).resolve().parents[1] / 'annotations_v2'
ids = (Path(__file__).resolve().parents[1] / 'logs_v2' / 'relabel_fixed40.txt').read_text().strip().split(',')
res = {}
for tag in ('final', 'r3'):
    rows = []
    for cid in ids:
        a = json.loads((ANN / 'claude' / tag / f'{cid}.json').read_text()); b = json.loads((ANN / 'codex' / tag / f'{cid}.json').read_text())
        c = compare_with_judge(a['final_state'], b['final_state'], a['participants'], b['participants'], tag=f'relabel:{tag}:{cid}')
        rows.append(c if c is not None else compare_states(a['final_state'], b['final_state']))
    res[tag] = summarize(rows)
d_f1 = res['r3']['f1'] - res['final']['f1']; d_st = (res['r3']['state_acc'] or 0) - (res['final']['state_acc'] or 0)
res['decision'] = {'delta_f1': d_f1, 'delta_state_acc': d_st, 'adopt': d_f1 >= 0.03 and d_st >= -0.02}
print(json.dumps({k: ({x: round(v[x], 3) if isinstance(v[x], float) else v[x] for x in v} if isinstance(v, dict) else v) for k, v in res.items()}, indent=1))
(Path(__file__).resolve().parents[1] / 'results_v2' / 'relabel_test_v25.json').write_text(json.dumps(res, indent=1))
