"""Reopen reasoning-on run files whose answers are missing, so that the next run retries those calls (D-066).
Usage: python3 scripts/final_reset_truncated.py qwen35_think gptoss120_think"""
import json, sys
from pathlib import Path
R = Path(__file__).resolve().parents[1] / 'results' / 'runs'
for subj in sys.argv[1:]:
    n = 0
    for f in (R / subj).glob('*/*.json'):
        r = json.loads(f.read_text()); bad = [m for m, a in r['answers'].items() if any(v is None for v in a.values())]
        if bad:
            for m in bad:
                r['answers'].pop(m, None); r['source_calls'].pop(m, None); r['source_chars'].pop(m, None)
                if m in r['methods_done']: r['methods_done'].remove(m)
            f.write_text(json.dumps(r, ensure_ascii=False)); n += 1
    print(subj, 'reopened', n, 'run files')
