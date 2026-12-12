import json, glob, re, statistics as st
from collections import Counter, defaultdict
NONE = {'Nothing about this has come up in the conversation so far','No condition was attached','No time was stated',
        'No one has accepted responsibility for it yet','There was never a condition','It was never changed'}
for tier in ('tierA','tierB'):
    B = {c['id']: c for c in json.load(open(f'data/gold/{tier}.json'))}
    QA = [q for q in json.load(open(f'data/qa/{tier}.json')) if B[q['conversation_id']]['split']=='test']
    nfinal = sum(q['checkpoint']==len(B[q['conversation_id']]['utterances'])-1 for q in QA)
    print(f'\n=== {tier}: test questions {len(QA)}, at final turn {nfinal}, test convs {len({q["conversation_id"] for q in QA})}')
    for m in ('qwen38','muse30','gemma4moe'):
        sc = json.load(open(f'results/scores/{m}_{tier}.json'))['qa']
        runs = {}
        for f in glob.glob(f'results/runs/{m}/{tier}/*.json'):
            r = json.load(open(f))
            if r['conversation_id'] in B and B[r['conversation_id']]['split']=='test': runs[r['conversation_id']] = r
        A = lambda meth, q: runs[q['conversation_id']]['answers'].get(meth, {}).get(q['id'], 'MISSING') if q['conversation_id'] in runs else 'MISSING'
        sub = [q for q in QA if A('reference_summary', q) != 'MISSING']
        acc = lambda meth, qs: sum(A(meth,q)==q['answer'] for q in qs)/len(qs)
        allq = [q for q in QA if A('transcript', q) != 'MISSING']
        notfinal = sum(q['checkpoint']!=len(B[q['conversation_id']]['utterances'])-1 for q in sub)
        miss = {meth: sum(A(meth,q)=='MISSING' for q in sub) for meth in ('transcript','q_only')}
        null = {meth: sum(A(meth,q) is None for q in sub) for meth in ('reference_summary','transcript','q_only')}
        nonegold = sum(q['options'][q['answer']] in NONE for q in sub)
        notyet = sum(q['options'][q['answer']]==list(NONE)[0] or q['options'][q['answer']].startswith('Nothing about') for q in sub)
        def pick_none(meth):
            return sum((q['options'].get(A(meth,q)) in NONE) for q in sub)/len(sub)
        has_none = sum(any(o in NONE for o in q['options'].values()) for q in sub)
        # accuracy split by whether gold is none-style
        g1 = [q for q in sub if q['options'][q['answer']] in NONE]; g0 = [q for q in sub if q['options'][q['answer']] not in NONE]
        print(f'-- {m}: saved-score ref_summary acc={sc["reference_summary"]["acc"]:.4f} n={sc["reference_summary"]["n"]}; transcript(all) acc={sc["transcript"]["acc"]:.4f} n={sc["transcript"]["n"]}; recomputed transcript(all)={acc("transcript",allq):.4f} n={len(allq)}')
        print(f'   SUBSET n={len(sub)} convs={len({q["conversation_id"] for q in sub})} (not-final in subset={notfinal}; missing {miss}; null answers {null})')
        print(f'   acc on subset: ref_summary={acc("reference_summary",sub):.4f} transcript={acc("transcript",sub):.4f} q_only={acc("q_only",sub):.4f} chance(1/n_opt)={sum(1/q["n_options"] for q in sub)/len(sub):.3f}')
        print(f'   gold is none-style: {nonegold}/{len(sub)}={nonegold/len(sub):.3f} (of which "Nothing has come up": {notyet}); questions offering a none-style option: {has_none}/{len(sub)}')
        print(f'   model picks none-style option: ref_summary={pick_none("reference_summary"):.3f} transcript={pick_none("transcript"):.3f} q_only={pick_none("q_only"):.3f}')
        print(f'   ref_summary acc when gold none-style={acc("reference_summary",g1):.3f} (n={len(g1)}), otherwise={acc("reference_summary",g0):.3f} (n={len(g0)}); transcript: {acc("transcript",g1):.3f} / {acc("transcript",g0):.3f}')
        bt = defaultdict(list)
        for q in sub: bt[q['type']].append(q)
        print('   by type (n, ref, transcript, q_only):', {t:(len(v), round(acc('reference_summary',v),2), round(acc('transcript',v),2), round(acc('q_only',v),2)) for t,v in sorted(bt.items())})
        nyp = Counter(q['options'].get(A('reference_summary',q)) for q in sub).most_common(4)
        print('   ref_summary top chosen option texts:', [(k[:45] if k else k, v) for k,v in nyp])
    # summary vs transcript size
    tc = [c for c in B.values() if c['split']=='test']
    final_convs = {q['conversation_id'] for q in QA}
    sl = [len(c['reference_summary'] or '') for c in tc if c['id'] in final_convs]
    tl = [sum(len(u['text']) for u in c['utterances']) for c in tc if c['id'] in final_convs]
    print(f'   summary chars median={st.median(sl)} mean={st.mean(sl):.0f} empty={sum(x==0 for x in sl)}; transcript chars median={st.median(tl)}; ratio median={st.median([a/b for a,b in zip(sl,tl)]):.3f}')
    # does summary mention the commitment text? token overlap of gold consequents with summary
    import sys; sys.path.insert(0,'.')
    from hc2.metrics import toks
    cov=[]
    for c in tc:
        if c['id'] not in final_convs or not c['reference_summary']: continue
        S = toks(c['reference_summary'])
        for r in c['gold']['final_state']:
            T = toks(r['consequent'])
            if T: cov.append(len(T&S)/len(T))
    print(f'   gold records (final state) n={len(cov)}: mean share of consequent content words found in summary={st.mean(cov):.2f}; records with >=50% words in summary={sum(x>=.5 for x in cov)/len(cov):.2f}')
