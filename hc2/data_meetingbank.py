"""Build Tier A (gold candidates) and Tier B (silver) MeetingBank conversations.

Source: the original MeetingBank release (Zenodo record 7989108), whose MeetingBank.json carries
speaker-diarized turns per agenda item. (The v0.2 pilot used the HuggingFace plain-text version, which
has no speaker turns.) Selection is seeded and rule-based, with no hand-picking:

  pool  = agenda items in the official validation+test splits, 3k-60k characters, >= 3 speakers
  score = commissive-cue density (cues per 1k words, regex list below)
  Tier A: 40 items, Tier B: 360 items, from disjoint meetings. In each tier, 75% of items are sampled
          with probability proportional to (score + 0.5) (oversampling commitment-rich talk) and 25% uniformly
          (keeping commitment-poor items, so that "no commitment" cases are represented).
  Split: by meeting, using sha256(meeting_id + salt): about 25% dev, 75% test.

Usage: python -m hc2.data_meetingbank /p/lustre1/rydzy1/hc2/raw/meetingbank/uploaded data_v2
"""
import hashlib
import json
import random
import re
import sys
from pathlib import Path

SEED = 848
CUES = [
    r"\bI(?:'ll| will| am going to|'m going to| can| would be happy to)\b",
    r"\bwe(?:'ll| will| are going to|'re going to| can| would)\b",
    r"\b(?:staff|the department|the city|my office|our office) (?:will|would|can|is going to)\b",
    r"\b(?:come|bring (?:it|this|that)?|get|report) back\b",
    r"\bfollow(?:[- ]up| up)\b",
    r"\b(?:could|can|would|will) you\b",
    r"\b(?:direct(?:s|ing)?|ask(?:ing)?|request(?:ing)?) (?:staff|the city manager|the department)\b",
    r"\bif (?:you|council|the council|we|this) (?:approve|pass|adopt|vote|agree)",
    r"\b(?:by|before|until|no later than) (?:next |the end of )?(?:monday|tuesday|wednesday|thursday|friday|week|month|january|february|march|april|may|june|july|august|september|october|november|december|\d)",
    r"\b(?:commit(?:ted|ment)?|promise[ds]?|pledge[ds]?)\b",
    r"\b(?:postpone|defer|continue[ds]? (?:this|the item)|table[ds]?)\b",
    r"\b(?:make sure|ensure|look into|take care of)\b",
]
CUE_RE = [re.compile(c, re.I) for c in CUES]


def cue_score(text: str) -> float:
    words = max(1, len(text.split()))
    return 1000.0 * sum(len(r.findall(text)) for r in CUE_RE) / words


def meeting_split(meeting: str, salt: str = 'hc2-v2') -> str:
    h = int(hashlib.sha256((meeting + salt).encode()).hexdigest(), 16)
    return 'dev' if h % 4 == 0 else 'test'


def build_pool(root: Path):
    mb = json.loads((root / 'Metadata' / 'MeetingBank.json').read_text())
    summaries = {}
    for split in ('validation', 'test'):
        for line in (root / 'Metadata' / 'Splits' / f'{split}.json').read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                summaries[r['id']] = (split, r['summary'])
    pool = []
    for mid, m in mb.items():
        for iid, it in (m.get('itemInfo') or {}).items():
            uid = f'{mid}_{iid}'
            if uid not in summaries:
                continue
            turns = [t for t in (it.get('transcripts') or []) if t.get('text', '').strip()]
            text = '\n'.join(t['text'] for t in turns)
            speakers = {t['speaker'] for t in turns}
            if not (3000 <= len(text) <= 60000 and len(speakers) >= 3):
                continue
            pool.append({'uid': uid, 'meeting': mid, 'item': iid, 'source_split': summaries[uid][0],
                         'reference_summary': summaries[uid][1], 'turns': turns,
                         'chars': len(text), 'speakers': len(speakers), 'cue_score': cue_score(text)})
    pool.sort(key=lambda x: x['uid'])
    return pool


def weighted_sample(rng, items, k, weight):
    items = list(items); out = []
    for _ in range(min(k, len(items))):
        w = [weight(x) for x in items]
        i = rng.choices(range(len(items)), weights=w)[0]
        out.append(items.pop(i))
    return out


def select(pool, n, rng, exclude_meetings):
    cand = [p for p in pool if p['meeting'] not in exclude_meetings]
    chosen, used = [], set()
    n_weighted = round(0.75 * n)
    def take(sampler, k):
        nonlocal cand
        while k > 0 and cand:
            batch = sampler(cand, 1)
            x = batch[0]
            cand = [c for c in cand if c['meeting'] != x['meeting']]  # at most one item per meeting
            chosen.append(x); used.add(x['meeting']); k -= 1
    take(lambda c, k: weighted_sample(rng, c, k, lambda x: x['cue_score'] + 0.5), n_weighted)
    for x in chosen:
        x['selection'] = 'cue_weighted'
    start = len(chosen)
    take(lambda c, k: rng.sample(c, k), n - n_weighted)
    for x in chosen[start:]:
        x['selection'] = 'uniform'
    return chosen, used


def to_conversation(p, tier):
    # Diarization splits one speaker's speech into consecutive fragments; merge same-speaker runs.
    utts = []
    for t in p['turns']:
        spk = f"S{t['speaker']}"
        if utts and utts[-1]['speaker'] == spk:
            utts[-1]['text'] += ' ' + t['text'].strip(); utts[-1]['end_time'] = t.get('endTime')
        else:
            utts.append({'turn': len(utts), 'speaker': spk, 'text': t['text'].strip(),
                         'start_time': t.get('startTime'), 'end_time': t.get('endTime')})
    return {'id': f"mb{tier}_{hashlib.sha256(p['uid'].encode()).hexdigest()[:8]}", 'domain': 'meetingbank',
            'tier': tier, 'split': meeting_split(p['meeting']), 'source_uid': p['uid'], 'meeting': p['meeting'],
            'source_split': p['source_split'], 'selection': p['selection'], 'cue_score': round(p['cue_score'], 3),
            'chars': p['chars'], 'n_speakers': p['speakers'], 'reference_summary': p['reference_summary'],
            'utterances': utts}


def main(root, out):
    root, out = Path(root), Path(out)
    rng = random.Random(SEED)
    pool = build_pool(root)
    tier_a, used = select(pool, 40, rng, set())
    tier_b, _ = select(pool, 360, rng, used)
    out.mkdir(parents=True, exist_ok=True)
    for tier, rows in (('A', tier_a), ('B', tier_b)):
        convs = [to_conversation(p, tier) for p in rows]
        (out / f'meetingbank_tier{tier}.json').write_text(json.dumps(convs, ensure_ascii=False, indent=1))
        print(tier, len(convs), 'dev', sum(c['split'] == 'dev' for c in convs),
              'chars median', sorted(c['chars'] for c in convs)[len(convs) // 2],
              'cities', sorted({c['meeting'].split('_')[0] for c in convs}))
    manifest = {'seed': SEED, 'pool_size': len(pool), 'cues': CUES,
                'source': 'MeetingBank Zenodo record 7989108 (CC-BY-NC-SA-4.0), MeetingBank.json itemInfo transcripts',
                'source_sha256': hashlib.sha256((root / 'Metadata' / 'MeetingBank.json').read_bytes()).hexdigest(),
                'rule': __doc__}
    (out / 'meetingbank_manifest.json').write_text(json.dumps(manifest, indent=1))


if __name__ == '__main__':
    main(*sys.argv[1:3])
