# Human review tasks (for the team, at the very end)

These tasks cannot be done by the agent. All v2 labels are produced by AI (Claude Opus + Codex
`gpt-6-sol`, Claude adjudication), and an AI check does not count as a human reviewer.

## T-1 — Hand-check a stratified sample of questions and gold labels  *(status: READY)*

**Open** `review_v2/handcheck.html` in a desktop browser. It works offline: copy the repo or just that file. Enter your
initials, press **Start**, and the page saves as you go. Packet id `0149e09c10` (it is shown in the header).

- **Part 1, blind questions (≈45–60 min):** 80 questions sampled with seed 848, stratified over tiers
  (A MeetingBank 32, B MeetingBank 20, C synthetic 16, D AMI 12) and question types (status, owner, condition,
  condition resolution, deadline, revision), at most 3 per conversation, test split only. Each shows the transcript cut
  at the checkpoint. Pick the answer you would give from the text alone, or "None of these is right". Tick *ambiguous*
  when more than one answer is defensible.
- **Part 2, gold event logs (≈45 min):** 15 complete gold logs (A 8, B 3, C 2, D 2). Mark each operation
  correct / wrong / unsure and list missed commitments. Do Part 2 **after** Part 1.
- **Export** with the button, then run:
  `python3 review_v2/score_reviewed_v2.py <your-export>.json [teammate-export.json]`
  This gives: your agreement with the AI gold (overall / by tier / by type); estimated op precision and the missing-item
  count from Part 2; inter-human κ if two people review; and every model's accuracy on the sample against the AI key
  vs against your answers. Paste the summary into `WORKLOG.md` or send it to the agent to update the report.

Rules: do not open `review_v2/key/`, `data_v2/qa/*.json` (non-blind), `data_v2/gold/`, or `results_v2/` before finishing.
If you have already seen a result, tick "I saw the key/model output before" for that item. Ideally a second teammate does
Part 1 independently, which gives real inter-annotator agreement.

## T-4 — Two additions to the hand-check  *(status: READY; do with T-1)*
- **Hypothetical-question controls (D-043, D-049).** `data_v2/qa_hypo/control_review.json` lists 36 tier B main/control pairs that the build agent marked independent by its own reading (the judge model alone accepted only about half). Check each: does the target commitment really not depend on the premise's condition? A "depends" verdict changes that control's gold answer.
- **Revisions in real meetings (D-050).** While checking the full event logs in T-1, note any plan change (new deadline, new owner, cancellation) that the gold log missed. This tells us whether the near-absence of revision questions in A/B/D comes from the meetings or from the labelers.

## T-5 — Verify every citation by hand  *(status: READY; rubric: "accurate and verified citations", Related Work = 25 pts)*
A sub-agent checked these online (D-018). No person has opened them yet. For each one: open the paper, confirm the title, authors, year and venue, and confirm the paper supports what the report says about it (search the .tex for the key). Entries from 2025–2026 are the most likely to be wrong, so do those first (the table is sorted newest first). Fix `report/references_v2.bib` and recompile both reports.

| ✓ | key | used in | year | authors | title | venue | link |
|---|---|---|---|---|---|---|---|
| [ ] | `kawada2026residual` | both | 2026 | Kawada, Sebastien | Residual Drift Dominates Contradiction in Multi-Turn Constraint Reasoning | ICLR 2026 Workshop on Reasoning and Planning for LLMs | arXiv:2605.23940 |
| [ ] | `ma2026ncpbench` | 12-page only | 2026 | Ma, Yingpeng and Yan, Jianhao and Shi, Bei and Kam, Ka Hou and Wang, R… | Can LLM Agents Stick to the Script? A Benchmark for Long-Horizon Consistency in Interactive Narratives | International Conference on Machine Learning (ICML) | arXiv:2608.08160 |
| [ ] | `yang2026groupmembench` | 12-page only | 2026 | Yang, Jingbo and Lai, Kwei-Herng and Wang, Xiaowen and Chang, Shiyu an… | GroupMemBench: Benchmarking LLM Agent Memory in Multi-Party Conversations |  | arXiv:2605.14498 |
| [ ] | `rezazadeh2025collaborative` | 12-page only | 2025 | Rezazadeh, Alireza and Li, Zichao and Lou, Ange and Zhao, Yuying and W… | Collaborative Memory: Multi-User Memory Sharing in LLM Agents with Dynamic Access Control |  | arXiv:2505.18279 |
| [ ] | `wu2025longmemeval` | both | 2025 | Wu, Di and Wang, Hongwei and Yu, Wenhao and Zhang, Yuwei and Chang, Ka… | LongMemEval: Benchmarking Chat Assistants on Long-Term Interactive Memory | International Conference on Learning Representations (ICLR) | arXiv:2410.10813 |
| [ ] | `khebour2024common` | both | 2024 | Khebour, Ibrahim Khalil and Lai, Kenneth and Bradford, Mariah and Zhu,… | Common Ground Tracking in Multimodal Dialogue | Proceedings of the 2024 Joint International Conference on Computationa | https://aclanthology.org/2024.lrec-main.318/ |
| [ ] | `li2024fnctod` | 12-page only | 2024 | Li, Zekun and Chen, Zhiyu Zoey and Ross, Mike and Huber, Patrick and M… | Large Language Models as Zero-shot Dialogue State Tracker through Function Calling | Proceedings of the 62nd Annual Meeting of the Association for Computat | https://doi.org/10.18653/v1/2024.acl-long.471 |
| [ ] | `maharana2024locomo` | both | 2024 | Maharana, Adyasha and Lee, Dong-Ho and Tulyakov, Sergey and Bansal, Mo… | Evaluating Very Long-Term Conversational Memory of LLM Agents | Proceedings of the 62nd Annual Meeting of the Association for Computat | https://doi.org/10.18653/v1/2024.acl-long.747 |
| [ ] | `heck2023chatgpt` | both | 2023 | Heck, Michael and Lubis, Nurul and Ruppik, Benjamin and Vukovic, Renat… | ChatGPT for Zero-shot Dialogue State Tracking: A Solution or an Opportunity? | Proceedings of the 61st Annual Meeting of the Association for Computat | https://doi.org/10.18653/v1/2023.acl-short.81 |
| [ ] | `hu2023meetingbank` | both | 2023 | Hu, Yebowen and Ganter, Timothy and Deilamsalehy, Hanieh and Dernoncou… | MeetingBank: A Benchmark Dataset for Meeting Summarization | Proceedings of the 61st Annual Meeting of the Association for Computat | https://doi.org/10.18653/v1/2023.acl-long.906 |
| [ ] | `liu2023meeting` | both | 2023 | Liu, Jiaqing and Deng, Chong and Zhang, Qinglin and Chen, Qian and Wan… | Meeting Action Item Detection with Regularized Context Modeling | IEEE International Conference on Acoustics, Speech and Signal Processi | arXiv:2303.16763 |
| [ ] | `sclar2023minding` | both | 2023 | Sclar, Melanie and Kumar, Sachin and West, Peter and Suhr, Alane and C… | Minding Language Models' (Lack of) Theory of Mind: A Plug-and-Play Multi-Character Belief Tracker | Proceedings of the 61st Annual Meeting of the Association for Computat | https://doi.org/10.18653/v1/2023.acl-long.780 |
| [ ] | `zhong2021qmsum` | 12-page only | 2021 | Zhong, Ming and Yin, Da and Yu, Tao and Zaidi, Ahmad and Mutuma, Mutet… | QMSum: A New Benchmark for Query-based Multi-domain Meeting Summarization | Proceedings of NAACL-HLT 2021 | https://doi.org/10.18653/v1/2021.naacl-main.472 |
| [ ] | `azarbonyad2019domain` | 12-page only | 2019 | Azarbonyad, Hosein and Sim, Robert and White, Ryen W. | Domain Adaptation for Commitment Detection in Email | Proceedings of the Twelfth ACM International Conference on Web Search  | https://doi.org/10.1145/3289600.3290984 |
| [ ] | `bunt2012iso` | both | 2012 | Bunt, Harry and Alexandersson, Jan and Choe, Jae-Woong and Fang, Alex … | ISO 24617-2: A Semantically-Based Standard for Dialogue Annotation | Proceedings of the Eighth International Conference on Language Resourc | https://aclanthology.org/L12-1296/ |
| [ ] | `lampert2010detecting` | both | 2010 | Lampert, Andrew and Dale, Robert and Paris, C\'ecile | Detecting Emails Containing Requests for Action | Human Language Technologies: The 2010 Annual Conference of the North A | https://aclanthology.org/N10-1142/ |
| [ ] | `chopra2009alignment` | 12-page only | 2009 | Chopra, Amit K. and Singh, Munindar P. | Multiagent Commitment Alignment | Proceedings of the 8th International Conference on Autonomous Agents a | https://doi.org/10.1145/1558109.1558143 |
| [ ] | `purver2007detecting` | both | 2007 | Purver, Matthew and Dowding, John and Niekrasz, John and Ehlen, Patric… | Detecting and Summarizing Action Items in Multi-Party Dialogue | Proceedings of the 8th SIGdial Workshop on Discourse and Dialogue | https://aclanthology.org/2007.sigdial-1.4/ |
| [ ] | `carletta2006ami` | both | 2006 | Carletta, Jean and Ashby, Simone and Bourban, Sebastien and Flynn, Mik… | The AMI Meeting Corpus: A Pre-Announcement | Machine Learning for Multimodal Interaction (MLMI 2005) | https://doi.org/10.1007/11677482_3 |
| [ ] | `prakken2006formal` | 12-page only | 2006 | Prakken, Henry | Formal Systems for Persuasion Dialogue | The Knowledge Engineering Review | https://doi.org/10.1017/S0269888906000865 |
| [ ] | `gruenstein2005meeting` | 12-page only | 2005 | Gruenstein, Alexander and Niekrasz, John and Purver, Matthew | Meeting Structure Annotation: Data and Tools | Proceedings of the 6th SIGdial Workshop on Discourse and Dialogue | https://aclanthology.org/2005.sigdial-1.13/ |
| [ ] | `yolum2002flexible` | 12-page only | 2002 | Yolum, P\inar and Singh, Munindar P. | Flexible Protocol Specification and Execution: Applying Event Calculus Planning Using Commitments | Proceedings of the First International Joint Conference on Autonomous  | https://doi.org/10.1145/544862.544867 |
| [ ] | `singh1999ontology` | both | 1999 | Singh, Munindar P. | An Ontology for Commitments in Multiagent Systems: Toward a Unification of Normative Concepts | Artificial Intelligence and Law | https://doi.org/10.1023/A:1008319631231 |
| [ ] | `benjamini1995controlling` | both | 1995 | Benjamini, Yoav and Hochberg, Yosef | Controlling the false discovery rate: a practical and powerful approach to multiple testing | Journal of the Royal Statistical Society: Series B (Methodological) |  |
| [ ] | `walton1995commitment` | both | 1995 | Walton, Douglas N. and Krabbe, Erik C. W. | Commitment in Dialogue: Basic Concepts of Interpersonal Reasoning | State University of New York Press |  |
| [ ] | `holm1979simple` | both | 1979 | Holm, Sture | A simple sequentially rejective multiple test procedure | Scandinavian Journal of Statistics |  |
| [ ] | `hamblin1970fallacies` | both | 1970 | Hamblin, C. L. | Fallacies | Methuen |  |

## T-2 — Review `DECISIONS.md`
Mark each OPEN decision as accepted or rejected. Rejected decisions will be re-run or removed from the report.

## T-3 — Report fields only you can fill
Team member contributions, and the final milestone dates (yellow TEAM notes and the red "TEAM: confirm" marker in `report/report_v2.tex`; the original midterm source is kept as `report/neurips_2026_v1_midterm_original.tex`).
