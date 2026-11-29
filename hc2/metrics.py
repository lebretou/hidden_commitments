"""Alignment and agreement/accuracy metrics between two commitment states (gold vs predicted, or A vs B).

Similarity is pluggable: `lexical_sim` (deterministic, used for calibration and as a fallback) or a
judge-backed similarity (hc2.judge). Alignment = maximum-weight bipartite matching (Hungarian;
O(n^3) pure-Python implementation below), keeping pairs whose similarity is >= threshold.
"""
from __future__ import annotations

import random
import re
from collections import Counter

STOP = set('a an the to of for and or on in at by with from be is are will would that this it its into as '
           'their his her our your we i you they he she them us council city staff item'.split())


def toks(s):
    return {w for w in re.findall(r'[a-z0-9]+', (s or '').lower()) if w not in STOP and len(w) > 1}


def jaccard(a, b):
    A, B = toks(a), toks(b)
    return len(A & B) / len(A | B) if A | B else 1.0


def norm_party(p):
    if p is None:
        return None
    m = re.match(r'^\s*(S\d+)\b', p)
    return m.group(1) if m else ' '.join(sorted(toks(p))) or p.lower().strip()


def lexical_sim(g: dict, p: dict) -> float:
    """Consequent similarity, gated by debtor compatibility (same speaker/role, or either side unknown)."""
    s = jaccard(g.get('consequent'), p.get('consequent'))
    dg, dp = norm_party(g.get('debtor')), norm_party(p.get('debtor'))
    if dg and dp and dg != dp and jaccard(g.get('debtor'), p.get('debtor')) < 0.5:
        s *= 0.5
    return s


def hungarian(cost):
    """Min-cost assignment for a rectangular matrix (rows <= cols after padding). Returns [(r, c)]."""
    n = max(len(cost), len(cost[0]) if cost else 0)
    if n == 0:
        return []
    C = [[(cost[i][j] if i < len(cost) and j < len(cost[0]) else 0.0) for j in range(n)] for i in range(n)]
    INF = float('inf'); u = [0.0] * (n + 1); v = [0.0] * (n + 1); p = [0] * (n + 1); way = [0] * (n + 1)
    for i in range(1, n + 1):
        p[0] = i; j0 = 0; minv = [INF] * (n + 1); used = [False] * (n + 1)
        while True:
            used[j0] = True; i0 = p[j0]; delta = INF; j1 = 0
            for j in range(1, n + 1):
                if not used[j]:
                    cur = C[i0 - 1][j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j] = cur; way[j] = j0
                    if minv[j] < delta:
                        delta = minv[j]; j1 = j
            for j in range(n + 1):
                if used[j]:
                    u[p[j]] += delta; v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]; p[j0] = p[j1]; j0 = j1
            if j0 == 0:
                break
    return [(p[j] - 1, j - 1) for j in range(1, n + 1) if p[j] and p[j] - 1 < len(cost) and j - 1 < len(cost[0])]


def align(gold: list, pred: list, sim=lexical_sim, threshold: float = 0.3):
    if not gold or not pred:
        return []
    S = [[sim(g, p) for p in pred] for g in gold]
    pairs = hungarian([[-s for s in row] for row in S])
    return [(i, j, S[i][j]) for i, j in pairs if S[i][j] >= threshold]


def same_text(a, b, thr=0.5):
    if not a and not b:
        return True
    if not a or not b:
        return False
    return jaccard(a, b) >= thr


def compare_states(gold: list, pred: list, sim=lexical_sim, threshold=0.3, field_eq=None) -> dict:
    """gold/pred: lists of record dicts (state_as_json). Returns counts for micro-averaging."""
    field_eq = field_eq or {}
    pairs = align(gold, pred, sim, threshold)
    out = Counter(gold=len(gold), pred=len(pred), matched=len(pairs))
    for i, j, _ in pairs:
        g, p = gold[i], pred[j]
        out['state_eq'] += g['state'] == p['state']
        out['debtor_eq'] += (norm_party(g.get('debtor')) == norm_party(p.get('debtor'))) or same_text(g.get('debtor'), p.get('debtor'))
        out['creditor_eq'] += (norm_party(g.get('creditor')) == norm_party(p.get('creditor'))) or same_text(g.get('creditor'), p.get('creditor'))
        out['antecedent_presence_eq'] += bool(g.get('antecedent')) == bool(p.get('antecedent'))
        eq = field_eq.get('antecedent', same_text)
        out['antecedent_eq'] += eq(g.get('antecedent'), p.get('antecedent'))
        eq = field_eq.get('deadline', same_text)
        out['deadline_eq'] += eq(g.get('deadline'), p.get('deadline'))
        if g.get('history'):
            out['revised_gold'] += 1
            out['revised_eq'] += bool(p.get('history')) and eq(g.get('deadline'), p.get('deadline'))
    return dict(out)


def summarize(counts: list) -> dict:
    tot = Counter()
    for c in counts:
        tot.update(c)
    m, g, p = tot['matched'], tot['gold'], tot['pred']
    prec = m / p if p else 0.0; rec = m / g if g else 0.0
    res = {'gold': g, 'pred': p, 'matched': m, 'precision': prec, 'recall': rec,
           'f1': 2 * prec * rec / (prec + rec) if prec + rec else 0.0}
    for k in ('state', 'debtor', 'creditor', 'antecedent_presence', 'antecedent', 'deadline'):
        res[f'{k}_acc'] = tot[f'{k}_eq'] / m if m else None
    res['revision_acc'] = tot['revised_eq'] / tot['revised_gold'] if tot['revised_gold'] else None
    return res


def cohen_kappa(a: list, b: list) -> float | None:
    if not a:
        return None
    n = len(a); po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / n / n
    return (po - pe) / (1 - pe) if pe < 1 else 1.0


def cluster_bootstrap(groups: dict, stat, n=2000, seed=848):
    """groups: cluster_id -> list of items; stat(list_of_items) -> float. Returns (point, lo, hi)."""
    rng = random.Random(seed); keys = list(groups)
    point = stat([x for k in keys for x in groups[k]])
    vals = []
    for _ in range(n):
        sample = [x for k in (rng.choice(keys) for _ in keys) for x in groups[k]]
        vals.append(stat(sample))
    vals.sort()
    return point, vals[int(0.025 * n)], vals[int(0.975 * n) - 1]


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value from discordant counts b, c."""
    from math import comb
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = sum(comb(n, i) for i in range(0, k + 1)) / 2 ** n
    return min(1.0, 2 * p)
