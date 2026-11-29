# Annotation guide v2 — commitment event logs

Version: v2.5 (after mining 1,090 labeler disagreements on 415 conversations; rules 22–31). Changes per round are listed at the end and in `DECISIONS.md`.
Formal semantics: `docs/FORMALISM.md`. This file is also the instruction text given to the AI labelers.

## What you produce

For a conversation shown as numbered utterances `[t] SPEAKER: text`, produce:

1. `participants`: for each speaker ID that the conversation identifies by name or role, the name/role and a short exact quote showing it. Never use outside knowledge.
2. `ops`: an **ordered event log** of commitment operations. Each op is anchored to the utterance `turn` where it happens and carries `evidence`: one or more **short exact quotes copied from that utterance** (5–25 words; copy the characters exactly, including transcription errors).

The commitment state at any point is computed by replaying the ops up to that point, so **an op must be placed at the utterance where the event happens**, not where it is later summarized.

## The commitment tuple

`C(debtor, creditor, antecedent, consequent)` with `deadline` and `strength`:

- **debtor**: who is bound. Use the speaker ID (`S3`) when the debtor is a speaker; otherwise a short role or institution phrase from the conversation ("city staff", "the chair", "the city manager", "the Navy"). Use the speaker ID even when the speaker is named.
- **creditor**: to whom the debtor is bound: a speaker ID, "council", "the public", "the applicant", etc. Use null if no specific creditor is evident.
- **antecedent**: the condition that must hold before the debtor is unconditionally bound ("if council approves tonight", "once the dataset arrives"). null = unconditional.
- **consequent**: the action, stated concretely and briefly (≤ 15 words), keeping meaningful qualifiers ("bring the elected-official furlough item back to council").
- **deadline**: the stated time for the consequent, kept close to the wording ("September 8", "next week", "in about six months"). null if none. Do not convert durations of a contract or lease into deadlines.
- **strength**: `firm` for an undertaking ("I will", "staff will", "we'll"); `tentative` for hedged plans or intentions ("we're shooting for March", "hopefully we can", "I'd like to try to").

## Operations

| op | use when | required fields |
|---|---|---|
| `COMMIT` | someone undertakes to do something (unconditionally, conditionally, or tentatively) | id, debtor, creditor, antecedent, consequent, deadline, strength |
| `REQUEST` | someone asks, directs, moves, or authorizes another party to do something, and that party has not (yet) taken it on | id, debtor (the party asked), creditor (the asker), consequent, antecedent, deadline |
| `OFFER` | someone offers to do something if the other party wants it ("I can send that to you if you'd like") | as COMMIT |
| `ACCEPT` | the asked party takes on a REQUEST ("Yes, we'll do that"), or the offeree accepts an OFFER | id |
| `DECLINE` | a REQUEST or OFFER is refused | id |
| `DETACH` | the antecedent of a conditional commitment is shown to hold (e.g., the motion it depended on carries) | id |
| `EXPIRE` | the antecedent is shown to fail (motion fails, condition will not happen) | id |
| `DISCHARGE` | the consequent is reported **done** in the conversation | id |
| `CANCEL` | the debtor withdraws ("we're no longer going to…") | id |
| `RELEASE` | the creditor lets the debtor off ("you don't need to do that anymore") | id |
| `VIOLATE` | it is reported that an active commitment was missed | id |
| `DELEGATE` | someone asks a new party to take over an existing commitment; give a **new id**, `replaces` = old id, `debtor` = new party. The old commitment stays until the new party ACCEPTs. | id, replaces, debtor |
| `REVISE` | a field of an existing live record changes (new deadline, new condition, changed scope); `field` ∈ debtor/creditor/antecedent/consequent/deadline/strength and `value` = new value | id, field, value |

Legal transitions (others are rejected by the validator):
REQUEST/OFFER → ACCEPT | DECLINE | CANCEL (| EXPIRE for OFFER); COMMIT → (conditional) DETACH | EXPIRE | DISCHARGE | CANCEL | RELEASE | REVISE; (active) DISCHARGE | CANCEL | RELEASE | VIOLATE | REVISE | DELEGATE.
Terminal records (discharged, cancelled, released, expired, violated, declined, delegated) take no more ops.

Ids are `c1, c2, …` in order of creation, unique within the conversation. Revisions reuse the id.

## Decision rules

1. **Authorization, motions, and agenda recommendations are REQUESTs, not commitments.** "Recommendation to authorize the city manager to execute all documents" → `REQUEST(debtor="the city manager", creditor="council")`. A passing vote does **not** turn it into an ACCEPT. Only an explicit uptake by the debtor ("Staff will execute those right away") is an ACCEPT.
2. **Votes are antecedents.** If a commitment depends on approval ("if you approve this tonight, we would make the funds available"), record COMMIT with that antecedent, then DETACH at the utterance where the motion carries (or EXPIRE if it fails).
3. **Approval and condition satisfaction are not completion.** DISCHARGE only when the action itself is reported as done.
4. **Procedural undertakings count** when they create a concrete future action: "we'll come back to public comment after we fix the audio", "the chair will sign the bill", "I'll get you that number by Friday", "staff will bring this back on September 8".
5. **Do not record** suggestions without uptake ("we could…"), opinions, thanks, explanations of what a policy does, historical facts, or things already completed before the conversation unless they are reported as completing a commitment made in it.
6. **Ongoing obligations** created by legislation being described are out of scope; commitments by people or bodies in the room to act are in scope.
7. **Speaker IDs come from diarization and may be imperfect.** Use local evidence (self-introductions, being called on by name) for `participants`. If attribution is unclear, still use the most plausible speaker ID and add a `note`.
8. **One record per distinct undertaking.** Do not split a single promise into several records, and do not merge two different tasks.
9. **No hindsight.** Each op is placed at the earliest utterance that supports it.
10. Use `note` (optional, short) for ambiguity worth flagging to a human reviewer.
11. **Out of scope: asking the body to decide the item itself.** "I ask for your approval", "recommendation to adopt the resolution", or a motion to approve is the decision being made in the meeting, not a task for anyone. Do not record it. (A recommendation that *directs or authorizes a named actor to do something*, like "authorize the city manager to execute…", is a REQUEST to that actor.)
12. **Out of scope: in-the-moment turn-taking.** "Could you give us an overview?", "Madam Clerk, please read the item", "call the roll", "you have the floor" are fulfilled right away and create no future obligation. Record a request only if it asks for something beyond the current exchange (a report, a follow-up, a future return).
13. **Out of scope: descriptions of ongoing work.** "Our program provides direct care to residents" describes activity and is not a new undertaking. "We will expand the program to the west side next year" is a COMMIT.
14. **Out of scope: votes and in-meeting procedure.** "I'll be voting yes on this", "we'll reconvene as the committee", "we're adjourned", "let's take a recess" happen inside the meeting and are not tracked. **In scope:** procedural undertakings that point beyond the current exchange, e.g. "the chair will sign the bill" (COMMIT by the chair) or "we'll come back to public comment once the audio is fixed". Seattle's boilerplate "Madam Clerk, please affix my signature" is in-the-moment turn-taking (rule 12): do not record it.
15. **Out of scope: obligations inside documents being read or described.** Terms of a contract, settlement, or ordinance ("the city shall notify the union…", "the city will refrain from…") are not commitments made in the conversation, even when a speaker reads them aloud. Record only what the people or bodies present undertake or request in the conversation.
16. **"I" vs "we" debtors.** If a speaker undertakes something personally ("I'll get you that number"), the debtor is their speaker ID. If a staff member speaks for an institution ("staff will come back…", "we'll bring this back", "the department will…"), the debtor is that institution as named in the conversation ("city staff", "the Office of Economic Development"). Use "city staff" when the institution is not named more precisely.
17. **Granularity.** Each distinct thing asked for or promised is its own record, including asks to add a specific item to a report ("please include the Artesia entrances in that report" = a separate REQUEST). A single utterance listing several data items to include ("the report should include occupancy tax, vacancy rates, and permit counts") gives one REQUEST per item. Restating or paraphrasing the same ask is not a new record.
18. **Staff presentations of what will happen if the item passes** ("if approved tonight, staff will select the consultant and set up registration over the next four months") are conditional COMMITs by the presenting institution, with the approval as antecedent. Each listed next step is its own record, and the motion carrying DETACHes each of them.
19. **Role-labelled transcripts** (e.g., speakers `PM`, `ID`, `UI`, `ME` in design meetings): use those labels as speaker IDs, exactly like `S3`.
20. **Offers: acceptance is not an antecedent.** In "I could do X for you if you want", the "if you want" is what makes it an OFFER. Do not put it in `antecedent` (use null). The creditor's ACCEPT then makes the commitment active. Use `antecedent` only for a further condition ("I could do X if the budget comes through, if you'd like").
21. **Indirect references.** Later updates often refer back to a task indirectly ("that thing for Thursday", "the one I mentioned"). Resolve them from context (speaker, deadline, topic) to the right id. If it is truly ambiguous, choose the most plausible id and explain in `note`.

22. **Antecedent vs. consequent vs. deadline.** Use `antecedent` only for an event outside the debtor's control that may not happen (a vote, funding, another party's action). Not antecedents: clauses that limit which items the action covers ("the offices that haven't submitted", "any improvements that come out of X"), which go in `consequent`; the debtor's own earlier step or natural ordering ("once we select a respondent", "when we award the contract"); and expected scheduled steps ("when we come back", "at design review"), which go in `deadline`. A standing undertaking ("whenever X happens, I'll Y") is active, with the trigger written into the consequent.
23. **Minimal replies and implied uptake.** A bare backchannel ("yeah", "mm-hmm", "okay") after a request is not an ACCEPT unless it directly answers a check ("is that okay?", "can you do that?"). Uptake that presupposes doing the task ("when we come back with that report…", echoing the assigned task) is an ACCEPT at that utterance. In role-labelled meetings, a task assignment followed by the assignee's acknowledgement is REQUEST + ACCEPT.
24. **"I can…" — COMMIT or OFFER.** "I can / I'd be happy to / we can do X" said in reply to an ask or a stated need is a COMMIT (tentative if hedged). It is an OFFER only when the speaker makes it depend on the other party wanting it ("if you'd like", "do you want me to"). Vague willingness with no concrete action ("happy to help in any way", "open to discussing") is not recorded.
25. **Hedged asks.** "I'd recommend that staff…", "it would be helpful to see…", "can staff look into / consider / explore X", "I'd ask that…" are REQUESTs when they name a concrete deliverable or action and an identifiable addressee. Pure hopes or "we should…" with no addressee are not recorded (rule 5).
26. **Public comment.** Demands, questions, and urgings by members of the public are not recorded unless an official or the body takes them up (answers with an undertaking, directs staff, or declines). A public commenter's first-person undertaking ("we will hold a community meeting") is a COMMIT.
27. **Agenda recommendations with no named actor.** "Recommendation to execute/enter into <agreement>" is a REQUEST to "the city manager" if the city manager is mentioned anywhere in the item, otherwise to "city staff", with creditor "council", one per agreement. Recommendations that ask the body to decide (adopt, approve, receive and file) are not recorded (rule 11).
28. **Resolution clauses that direct a named actor.** A clause in a resolution or bill being adopted that requests or directs a named actor (the executive, the city manager, staff) to do a specific future task is a REQUEST to that actor, with creditor "council", at the utterance where it is read or moved. Rule 15 still excludes substantive terms that bind third parties or describe how a policy works.
29. **Not commitments.** Vague intentions without a deliverable ("I'll keep looking into this", "we look forward to working with X"); conduct pledges by applicants or candidates ("I will work hard"); features of a project being presented ("the project will include a services coordinator"); impersonal forecasts ("it's projected to open in 2023"); and what an absent third party will do, unless the speaker speaks for that party or reports that party's explicit commitment ("we got a commitment from the administration that…", which is a COMMIT by that party).
30. **Unstated outcomes.** DETACH or EXPIRE only when the outcome is stated in the transcript. If a vote's result is never stated, leave the record conditional and add a note.
31. **Garbled or cut-off speech.** Do not reconstruct a commitment from garbled text. Record a cut-off uptake ("So we will.") only when its action is clear from the preceding utterance.

## Output format

Return JSON: `{"participants": [{"speaker": "S2", "name_or_role": "Councilmember Strauss", "evidence": "Thank you, councilmember Strauss"}], "ops": [ ... ]}`.
In each op, **every field must be present**. Use null for fields that do not apply, and keep `evidence` a list of strings.
An empty `ops` list is a valid answer when there are no commitments, requests, or offers.

## Change log

- v2.0: initial version, derived from the v0.1 guide (speech-act distinctions, update rules) and the formalism.
- v2.1 (smoke round, 2 dev conversations): added rules 11–13. Codex was labelling requests to approve the item, turn-taking asks, and program descriptions; Claude was not.
- v2.5 (label-improvement round 3, D-033): rules 22–31, from 1,090 Claude–Codex disagreements on 415 conversations (sample of 240 classified; 36% not decided by v2.4).
- v2.4 (synthetic round-trip check): added rules 20–21. Codex encoded 'if you want' in offers as an antecedent, and indirect references need explicit resolution guidance.
- v2.3 (calibration round 2: lexical F1 0.65, state κ 0.90, debtor 0.94; most remaining disagreement is recall): clarified rule 17 (one REQUEST per listed item), added rule 18 (staff next steps conditional on approval) and rule 19 (role-labelled speakers). Calibration closed.
- v2.2 (calibration round 1, 15 dev conversations; lexical F1 0.62 between labelers, state κ 0.86 on matched records): added rules 14–17 for votes and in-meeting procedure, obligations inside documents read aloud, I-vs-we debtors, and granularity of added asks.
