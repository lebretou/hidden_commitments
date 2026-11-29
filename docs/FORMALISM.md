# Formalism v2: event-sourced social commitments

This is the mathematical core of the v2 project. It turns the proposal's *person / agreed action /
conditions / time* tracker into a structure with a precise semantics, so that (i) gold labels are
checkable, (ii) gold state at any point of a conversation is computed rather than hand-written,
(iii) questions are generated from that state, and (iv) a symbolic validator can reject illegal
updates proposed by an LLM tracker.

## 1. Commitments

Following Singh (1999) and Yolum & Singh (2002), a **commitment** is a directed, conditional relation

    C(x, y, p, q)

*debtor x is committed to creditor y that, if antecedent p holds, consequent q will be brought about.*

In v2, a commitment record is the tuple

    c = ⟨id, x, y, p, q, τ, σ⟩

| field | meaning | example |
|---|---|---|
| `debtor` x | who is bound (speaker ID/name, role, or institution) | `"Patrick (staff)"` |
| `creditor` y | to whom (person, body, public), or `null` if unspecified | `"council"` |
| `antecedent` p | condition under which x becomes unconditionally bound; `null` = ⊤ | `"council approves tonight"` |
| `consequent` q | the action/outcome x brings about | `"make $1.5M available to developers"` |
| `deadline` τ | time qualifier on q, verbatim-ish, or `null` | `"by September 8"` |
| `strength` σ | `firm` or `tentative` (hedged intention: "we're shooting for March") | `tentative` |

Each record also carries an **evidence** list (exact source quotations with character offsets) and a
**history** of superseded field values.

## 2. Lifecycle (finite-state machine)

States S:

| state | Singh analogue | meaning |
|---|---|---|
| `requested` | (directive) | y asked x to do q; x has **not** accepted. Not binding on x. |
| `offered` | C(x,y,accept_y,q) | x offered q to y, binding only once y accepts. |
| `conditional` | conditional | x bound to q **if** p; p not yet known to hold. |
| `active` | detached | x unconditionally bound to q (p held, or p = ⊤). |
| `discharged` | satisfied | q reported done. |
| `cancelled` | cancelled | x withdrew. |
| `released` | released | y released x. |
| `expired` | expired | p became false or impossible; x no longer bound. |
| `violated` | violated | deadline passed / reported missed while active. |
| `declined` | — | request or offer refused. |
| `delegated` | delegated | responsibility transferred to another debtor through an accepted delegation. |

Terminal states: T = {discharged, cancelled, released, expired, violated, declined, delegated}.
"Live" states: L = {requested, offered, conditional, active}.

### Operations (the annotation alphabet)

Each operation is anchored to an utterance (turn index) and exact quote(s) from that utterance.

| op | arguments | precondition (state of `id`) | effect |
|---|---|---|---|
| `COMMIT` | id, x, y, p, q, τ, σ | id new | `conditional` if p ≠ null else `active` |
| `REQUEST` | id, x, y, p, q, τ | id new | `requested` |
| `OFFER` | id, x, y, p, q, τ | id new | `offered` |
| `ACCEPT` | id | `requested` or `offered` | `conditional` if p ≠ null else `active`; if `replaces` is set (delegation), the replaced commitment becomes `delegated` |
| `DECLINE` | id | `requested` or `offered` | `declined` |
| `DETACH` | id | `conditional` | `active` (antecedent satisfied) |
| `EXPIRE` | id | `conditional` or `offered` | `expired` (antecedent failed) |
| `DISCHARGE` | id | `active` or `conditional` | `discharged` |
| `CANCEL` | id | any live state | `cancelled` |
| `RELEASE` | id | `conditional` or `active` | `released` |
| `VIOLATE` | id | `active` | `violated` |
| `DELEGATE` | id (new), replaces (old), x' | old ∈ {`conditional`, `active`}, id new | new record copying old's y, p, q, τ, with debtor x', state `requested`, `replaces` = old. Old is **unchanged until the new debtor ACCEPTs**. |
| `REVISE` | id, field ∈ {debtor, creditor, antecedent, consequent, deadline, strength}, value | any live state | field updated, old value appended to history. Setting p := null in `conditional` moves to `active`. |

Any (op, state) pair not listed is **illegal**. This table is the symbolic validator.

### Semantics

A conversation is a sequence of utterances u₀…u_{n−1}. A gold annotation is a finite event log
E = ⟨e₁, …, e_m⟩ with non-decreasing anchors. The commitment state after prefix u₀..u_t is

    State(t) = replay({ e ∈ E : anchor(e) ≤ t })

where `replay` folds the transition function δ over the log, starting from the empty store.
δ is deterministic and partial (illegal steps are rejected), so State(t) is uniquely determined by E.
Two annotations agree on a prefix iff their replayed states match after commitment alignment (§4).

**Properties used in testing.**
(P1) Every legal log replays to a store in which each record's state is in S.
(P2) Terminal states absorb: no legal op leaves T, except that a `delegated` record is never revived.
(P3) Replay is prefix-monotone in its event set: State(t) depends only on events anchored ≤ t.

## 3. Annotation rules (how speech maps to operations)

1. **Promise / undertaking** ("I'll send it Friday", "staff will bring this back on September 8") → `COMMIT`.
   Hedged intentions ("we're shooting for March") → `COMMIT` with σ = `tentative`.
2. **Conditional promise** ("if you approve this tonight, we would make the funds available") → `COMMIT` with p.
3. **Request / direction / authorization / motion** ("authorize the city manager to execute…", "could you…") → `REQUEST`.
   It is **not** a commitment by x. Only an explicit uptake by x (or an unambiguous institutional acceptance) → `ACCEPT`.
4. **Offer** ("I can take that if you want") → `OFFER`; the creditor's uptake → `ACCEPT`.
5. **Antecedent outcome**: when p is shown to hold ("motion carries 8–0") → `DETACH`; shown false → `EXPIRE`.
6. **Completion** reported in the conversation → `DISCHARGE`. Approval or condition satisfaction is never completion.
7. **Revision** of deadline, owner, condition, or scope → `REVISE` (same id; history kept).
8. **Reassignment**: "Ben, could you take over?" → `DELEGATE`; Ben's "Yes" → `ACCEPT` (the old record becomes `delegated`).
9. **Withdrawal** by the debtor → `CANCEL`; waived by the creditor → `RELEASE`.
10. **Out of scope**: suggestions without uptake ("we could…"), opinions, thanks, historical facts,
    descriptions of what a law does, and procedural boilerplate with no task.
11. Votes are recorded on the **antecedent** of what depends on them, not as personal promises.
12. Speaker attribution: use diarized speaker IDs (`S3`) plus a name or role only if the conversation states it
    ("Jennifer Short, Chief Operating Officer"). Never invent names.

## 4. Evaluation quantities

Let G = gold State(t) and P = predicted state at checkpoint t.

* **Alignment.** Bipartite matching between G and P maximizing the sum of match scores. A pair is
  matchable if consequents describe the same action (semantic judge, §5) and the debtor is
  compatible. Hungarian algorithm; unmatched records are FN or FP.
* **Commitment P/R/F1** over matched pairs (live + terminal records).
* **Field accuracy** on matched pairs: debtor, creditor, antecedent (presence + meaning),
  deadline, and **state** (exact lifecycle state).
* **Hallucination rate**: share of predicted records with no gold match whose evidence does not entail them.
* **Revision accuracy**: for gold records with non-empty history, whether the prediction holds the
  current value and retains the superseded value.
* **QA accuracy** on auto-generated questions (§6), with a questions-only control.

## 5. Judging

Exact or deterministic comparisons are used where possible (state, op type, deadline normalization,
speaker ID). Free-text equivalence (consequent, antecedent) and evidence entailment use an open-model
judge, Qwen3.5-122B-A10B, validated against adjudicated pairs.

## 6. Question generation from state

For a checkpoint t and each record c ∈ State(t), templates instantiate questions whose answer is a
function of c. The distractors come from **the same conversation** (other debtors, other antecedents,
other deadlines, and other states the same record went through), plus an "is not established" option.
Answer positions are balanced by construction.

| type | answer derived from |
|---|---|
| `owner` | current debtor (after accepted delegation), or "no one has accepted" for `requested` |
| `status` | lifecycle state, verbalized |
| `condition` | p, or "unconditional" |
| `condition_counterfactual` | for `conditional`: is x still bound if p fails? (no) |
| `deadline` | current τ |
| `revision` | superseded τ / debtor from history |
| `detection` | requested/offered/declined records → "not committed"; live commitments → "committed (conditionally/unconditionally)" |

Questions are asked **at the checkpoint**: transcript-based methods receive only u₀..u_t, and
trackers receive their own state at t.

## References

- M. P. Singh. An ontology for commitments in multiagent systems. *Artificial Intelligence and Law* 7(1), 1999.
- P. Yolum, M. P. Singh. Flexible protocol specification and execution: applying event calculus planning using commitments. AAMAS 2002.
- A. K. Chopra, M. P. Singh. Multiagent commitment alignment. AAMAS 2009.
- M. Sclar et al. Minding language models' (lack of) theory of mind: a plug-and-play multi-character belief tracker. ACL 2023.
- S. Kawada (Kaons). Residual drift dominates contradiction in multi-turn constraint reasoning (introduces DRIFT-Bench). ICLR 2026 Workshop on Reasoning and Planning for LLMs; arXiv 2605.23940.
