"""Tier D: AMI scenario meetings (CC-BY-4.0) as a held-out, non-municipal transfer domain.

Utterances come from the manual word-level transcripts, grouped into
turns using the corpus speaker segments (consecutive same-speaker segments merged). Speakers are labelled by their scenario role
(PM = project manager, ID = industrial designer, UI = user-interface designer, ME = marketing expert),
which is in the corpus metadata. The human abstractive summary's <actions> sentences are kept as
`human_actions`: an independent human reference for what the meeting committed to.

Selection: seeded random choice of 15 scenario meetings with a non-empty <actions> section and
8k-60k characters of transcript, at most one meeting per scenario series (ES2008a-d count as one series).

Usage: python -m hc2.data_ami /p/lustre1/rydzy1/hc2/raw/ami data_v2/ami_tierD.json
"""
import hashlib
import json
import random
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROLES = {'PM': 'Project Manager', 'ID': 'Industrial Designer', 'UI': 'User Interface Designer', 'ME': 'Marketing Expert'}


def speakers(root):
    meta = ET.parse(root / 'corpusResources' / 'meetings.xml').getroot()
    out = {}
    for m in meta.iter('meeting'):
        if m.get('type') != 'scenario':
            continue
        out[m.get('observation')] = {s.get('nxt_agent'): s.get('role') for s in m.iter('speaker')}
    return out


def actions(root, mid):
    f = root / 'abstractive' / f'{mid}.abssumm.xml'
    if not f.exists():
        return []
    r = ET.parse(f).getroot()
    return [s.text.strip() for a in r.iter('actions') for s in a.iter('sentence') if s.text]


def transcript(root, mid, roles):
    """One utterance per AMI speaker segment (segments/*.segments.xml), ordered by start time.
    Segments keep a speaker's long turn intact even when others backchannel over it. Nothing is dropped,
    since short replies like "yes" or "sure" can be acceptances."""
    utts = []
    for f in sorted((root / 'words').glob(f'{mid}.*.words.xml')):
        agent = f.name.split('.')[1]
        toks = {}
        order = []
        for w in ET.parse(f).getroot():
            wid = w.get('{http://nite.sourceforge.net/}id')
            order.append(wid)
            if w.tag == 'w' and (w.text or '').strip():
                toks[wid] = (w.text.strip(), w.get('punc') == 'true')
        pos = {wid: i for i, wid in enumerate(order)}
        sf = root / 'segments' / f'{mid}.{agent}.segments.xml'
        if not sf.exists():
            continue
        for seg in ET.parse(sf).getroot():
            st = float(seg.get('transcriber_start')); en = float(seg.get('transcriber_end'))
            text = ''
            for ch in seg:
                m = re.findall(r'id\(([^)]+)\)', ch.get('href', ''))
                if not m:
                    continue
                a, b = pos.get(m[0]), pos.get(m[-1])
                if a is None or b is None:
                    continue
                for wid in order[a:b + 1]:
                    if wid in toks:
                        t, punc = toks[wid]; text += t if punc else ' ' + t
            text = re.sub(r'\s+', ' ', text).strip()
            if text:
                utts.append({'speaker': roles.get(agent, agent), 'text': text, 'start_time': st, 'end_time': en})
    utts.sort(key=lambda u: u['start_time'])
    merged = []
    for u in utts:
        if merged and merged[-1]['speaker'] == u['speaker']:
            merged[-1]['text'] += ' ' + u['text']; merged[-1]['end_time'] = u['end_time']
        else:
            merged.append(dict(u))
    for i, u in enumerate(merged):
        u['turn'] = i
    return merged


def main(root, out):
    root = Path(root); rng = random.Random(848)
    spk = speakers(root)
    cands = []
    for mid in sorted(spk):
        acts = actions(root, mid)
        if not acts:
            continue
        utts = transcript(root, mid, spk[mid])
        chars = sum(len(u['text']) for u in utts)
        if 8000 <= chars <= 60000:
            cands.append((mid, utts, acts, chars))
    rng.shuffle(cands)
    chosen, series = [], set()
    for c in cands:
        s = c[0][:-1]
        if s in series:
            continue
        series.add(s); chosen.append(c)
        if len(chosen) == 15:
            break
    convs = []
    for mid, utts, acts, chars in sorted(chosen):
        convs.append({'id': f'amiD_{mid}', 'domain': 'ami', 'tier': 'D', 'source_uid': mid,
                      'split': 'dev' if int(hashlib.sha256(mid.encode()).hexdigest(), 16) % 5 == 0 else 'test',
                      'chars': chars, 'n_speakers': len({u['speaker'] for u in utts}), 'reference_summary': None,
                      'human_actions': acts, 'role_names': ROLES, 'utterances': utts})
    Path(out).write_text(json.dumps(convs, ensure_ascii=False, indent=1))
    print(len(cands), 'candidates;', len(convs), 'chosen;', [(c['source_uid'], c['split'], c['chars'], len(c['utterances'])) for c in convs])


if __name__ == '__main__':
    main(*sys.argv[1:3])
