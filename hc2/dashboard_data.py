"""Export current results to small JSON row files for the project dashboard artifact.

  python -m hc2.dashboard_data <out_dir>
Writes qa.json, levels.json, extraction.json, labelq.json, status.json, decisions.json.
"""
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MODELS = {'qwen38': 'Qwen3.8-27B', 'muse30': 'Muse-Glimmer-30B', 'gemma4moe': 'Gemma-4-26B-A4B',
          'qwen38think': 'Qwen3.8-27B (thinking)'}
TIERS = {'tierA': 'MeetingBank A', 'tierB': 'MeetingBank B', 'tierC': 'Synthetic C', 'tierD': 'AMI D'}
METHODS = {'transcript_oracle': 'Transcript + gold labels', 'transcript_oracle_para': 'Transcript + gold, reworded',
           'transcript': 'Transcript', 'hybrid': 'Transcript + tracker', 'hyb_framed_tracker': 'Transcript + tracker, framed',
           'hybbest_recall': 'Transcript + tracker, recall', 'tracker_formal': 'Tracker (ours)',
           'tracker_recall': 'Tracker with recall pass', 'tracker_dropS': 'Tracker, no repair (T2-S)',
           'tracker_novalid': 'Tracker, no validator', 'oneshot_formal': 'One-shot extraction',
           'legacy_ledger': 'v0.2 ledger', 'gen_summary': 'Generated summary', 'reference_summary': 'Reference summary',
           'q_only': 'Questions only'}
ORDER = list(METHODS)


def main(out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    qa, lv, ex = [], [], []
    for f in sorted((REPO / 'results_v2' / 'scores').glob('*.json')):
        if f.stem.startswith('probe'):
            continue
        subj, tier = f.stem.rsplit('_', 1)
        if subj not in MODELS or tier not in TIERS:
            continue
        s = json.loads(f.read_text())
        for m, v in s['qa'].items():
            if m not in METHODS:
                continue
            qa.append({'key': f'{subj}|{tier}|{m}', 'model': MODELS[subj], 'tier': TIERS[tier], 'method': METHODS[m],
                       'order': ORDER.index(m), 'acc': round(v['acc'], 4), 'lo': round(v['ci95'][0], 4),
                       'hi': round(v['ci95'][1], 4), 'n': v['n']})
        if tier == 'tierC':
            for m, d in s['qa_by_level'].items():
                if m not in METHODS:
                    continue
                for level, v in d.items():
                    lv.append({'key': f'{subj}|{m}|{level}', 'model': MODELS[subj], 'method': METHODS[m], 'level': level,
                               'acc': round(v['acc'], 4), 'n': v['n']})
        for m, d in s['extraction'].items():
            if m not in METHODS:
                continue
            j = d.get('judge') or {}
            c = s['cost'].get(m, {})
            ex.append({'key': f'{subj}|{tier}|{m}', 'model': MODELS[subj], 'tier': TIERS[tier], 'method': METHODS[m],
                       'f1': j.get('f1'), 'precision': j.get('precision'), 'recall': j.get('recall'),
                       'state_acc': j.get('state_acc'),
                       'ktokens_per_conv': round((c.get('prompt', 0) + c.get('completion', 0)) / 1000, 1)})
    lq = json.loads((REPO / 'results_v2' / 'label_quality_all.json').read_text())['summary']
    names = {'claude_codex': 'Claude vs Codex', 'claude_adj': 'Claude vs adjudicated gold', 'codex_adj': 'Codex vs adjudicated gold'}
    labelq = [{'comparison': names[k], 'precision': round(lq[k]['precision'], 3), 'recall': round(lq[k]['recall'], 3),
               'f1': round(lq[k]['f1'], 3), 'state_acc': round(lq[k]['state_acc'], 3), 'debtor_acc': round(lq[k]['debtor_acc'], 3)}
              for k in names]
    labelq.append({'comparison': 'AMI human action items covered by gold', 'precision': None, 'recall':
                   round(lq['ami_human_action_coverage']['rate'], 3), 'f1': None, 'state_acc': None, 'debtor_acc': None})
    status = json.loads((REPO / 'logs_v2' / 'dashboard_status.json').read_text())
    dec = []
    for line in (REPO / 'DECISIONS.md').read_text().splitlines():
        m = re.match(r'^\| (D-\d+) \| (.+?) \| .* \| (OPEN[^|]*|CONFIRMED[^|]*|SUPERSEDED[^|]*) \|\s*$', line)
        if m:
            text = re.sub(r'[*`]', '', m.group(2))
            dec.append({'id': m.group(1), 'decision': text[:220] + ('…' if len(text) > 220 else ''), 'status': m.group(3).strip()})
    for name, rows in (('qa', qa), ('levels', lv), ('extraction', ex), ('labelq', labelq), ('status', status), ('decisions', dec)):
        (out / f'{name}.json').write_text(json.dumps(rows, ensure_ascii=False))
        print(name, len(rows))


if __name__ == '__main__':
    main(sys.argv[1])
