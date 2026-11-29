# Commitments Hidden in Conversation

CMSC848N class project. Meeting assistants need to track who has committed to what, under which condition, and
whether it is still open. We test whether explicit commitment labels help a language model that **also reads the
transcript**.

> **Status (Nov 2026).** All v2 experiments, the analysis and the report are done. **All v2 labels are AI-produced**
> (two independent labelers, Claude Opus and Codex, with blind adjudication). They are not yet validated by
> people: the team hand-check in [`HUMAN_REVIEW_TASKS.md`](HUMAN_REVIEW_TASKS.md) is still open.

## Start here

| If you want to… | Read |
| --- | --- |
| Understand the project and results | [`report/report_v2.pdf`](report/report_v2.pdf) (12 pp; LaTeX in `report/report_v2.tex`). The short version is in [`CMSC848N_Midterm_short_latex/`](CMSC848N_Midterm_short_latex/) |
| Help validate the labels | [`HUMAN_REVIEW_TASKS.md`](HUMAN_REVIEW_TASKS.md), then open [`review_v2/handcheck.html`](review_v2/handcheck.html) in a browser |
| Learn the annotation scheme | [`docs/FORMALISM.md`](docs/FORMALISM.md) and [`ANNOTATION_GUIDE_v2.md`](ANNOTATION_GUIDE_v2.md) |
| See what was run, in order, with results | [`WORKLOG.md`](WORKLOG.md) |
| Review the judgment calls we made | [`DECISIONS.md`](DECISIONS.md) (D-001 onwards; OPEN items need a team decision) |
| See the original plan | [`docs/PLAN_v2.md`](docs/PLAN_v2.md) |

## What v2 does

- **Formalism.** Singh-style social commitments `C(debtor, creditor, antecedent, consequent)` with an 11-state
  lifecycle. Each conversation is annotated as an ordered event log, and the gold state at any point in the
  conversation is computed by replaying the log. The same transition table is the validator that checks the
  tracker's proposed updates (`hc2/commitments.py`, standard library only).
- **Benchmark,** with four tiers:

  | Tier | Source | Conversations | Questions | Role |
  | --- | --- | ---: | ---: | --- |
  | A | MeetingBank council items, diarized | 40 | 418 | gold candidates |
  | B | MeetingBank, longer items | 360 | 4,354 | main held-out set |
  | C | Script-generated dialogues, verified | 278 | 7,078 | controlled difficulty levels |
  | D | AMI design meetings | 15 | 233 | transfer |

- **Methods.** Questions only, full transcript, reference and generated summaries, the v0.2 free-form ledger,
  one-shot formal extraction, our incremental tracker with an FSM validator, and **transcript + labels** (from the
  tracker, or from gold as a ceiling). These are compared across three open models (Qwen3.8-27B,
  Gemma-4-26B-A4B, Muse-Glimmer-30B) served with vLLM.

**Main result (Tier B, 3,421 test questions).** Adding tracker labels to the transcript raises accuracy for two
of the three models (Qwen 0.800 → 0.835, Gemma 0.791 → 0.821; both survive Holm correction), but not for Muse.
Gold labels in the same position reach 0.975–0.983, so most of the possible gain is still unrealized. The ablations
show the limit is what the tracker misses (commitments it never records, updates it never applies), not the label
format or the validator mode. Details, slices and caveats are in the report.

## Repository layout (v2)

| Path | Contents |
| --- | --- |
| `hc2/` | Pipeline: data ingest, annotation and adjudication, gold building, QA generation, methods, runs, scoring, figures |
| `scripts_v2/` | Slurm and vLLM serving, orchestration loops, offline replay |
| `tests/` | Unit tests for the commitment model and the hypothetical-premise QA |
| `data_v2/` | Source subsets (MeetingBank, AMI, synthetic), gold bundles (`gold/`), frozen question files (`qa/`; `*.blind.json` have no answers) |
| `annotations_v2/` | Raw labels from each labeler (`claude/`, `codex/`) and the adjudicated result (`adjudicated/`) |
| `results_v2/` | Per-conversation model outputs (`runs*/`), scores (`scores*/`), summaries, label quality, error analysis |
| `report/` | Report source, tables and figures (`report_v2.tex`, `midterm_short.tex`) |
| `review_v2/` | Team hand-check page, its builder, the scorer, and the answer key (`key/`; please don't open it before you finish) |
| `logs_v2/` | Logs from the ablation runs |
| `docs/` | Formalism, plan, annotation-guide versions, and the v0.2 experiment notes |

## Reproducing

Python 3.10+ is enough for everything below. Scoring uses only the standard library, and figures need matplotlib.

```sh
python3 -m unittest discover -s tests -v          # v2 unit tests
python3 -m hc2.score --run results_v2/runs/qwen38/tierB --qa data_v2/qa/tierB.json \
    --bundle data_v2/gold/tierB.json --out /tmp/qwen38_tierB.json    # re-score from saved outputs
python3 -m hc2.figures                             # rebuild report tables and figures from results_v2/scores
```

Re-scoring needs no GPU or model access. It reproduces `results_v2/scores/` exactly, apart from the optional
`--judge` extraction metric. Re-running the models needs GPUs (`scripts_v2/serve.sbatch` and
`scripts_v2/run_subject.sh`, written for the LLNL LC cluster, so paths need adjusting elsewhere).
`scripts_v2/replay_offline.sh` replays all model calls bit for bit, but it needs the call cache `results_v2/calls/`
(2.2 GB, not in git; ask the v2 author).

After the team hand-check: `python3 review_v2/score_reviewed_v2.py`, then re-score and update the report if
anything changes (see `HUMAN_REVIEW_TASKS.md`).

## Attribution and licensing

The project code uses the MIT license in `LICENSE`. That license does not replace the separate terms of the
included data:

- **MeetingBank-derived data** (Tiers A and B, and the v0.2 pilot) comes from
  [huuuyeah/meetingbank](https://huggingface.co/datasets/huuuyeah/meetingbank) under CC-BY-NC-SA-4.0. Retain
  attribution and the noncommercial/share-alike requirements.
- **AMI-derived data** (Tier D) comes from the [AMI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/corpus/) under
  CC-BY-4.0.
- **Synthetic dialogues** (Tier C) are script-generated and identified separately. No private conversations are
  included.

Source identifiers and hashes are preserved in the manifests and provenance files. AI assistance: Codex built the
v0.2 pilot. In v2, Claude (Claude Code) and Codex wrote code, produced the annotations and drafted the documents,
as logged in `WORKLOG.md` and `DECISIONS.md`. Independent human annotation has not yet been completed.

---

## Legacy: v0.2 pilot (midterm, Oct 2026)

The original pilot is kept unchanged as a baseline. Its files are at the repository root (`pilot.py`,
`dataset_draft.json`, `analysis.json`, and others) and in `results/`, `review/`, `provenance/` and
`legacy_report/`. `PROJECT_STATUS.txt` describes that stage. v2 reuses `pilot.py` as its legacy-ledger method.

The pilot tested whether a structured record of owners, actions, conditions, revisions and evidence preserves
commitments better than an ordinary summary. Answer keys and synthetic conversations are AI-drafted. The pilot
does not establish an advantage for the tracker.

### Checks

```sh
python3 -m unittest -v test_pilot.py
python3 verify_saved_run.py
python3 analyze_results.py
```

`verify_saved_run.py` reconstructs all 22 completed examples from cached model calls in a temporary folder and
fails if a model call would be needed. `analyze_results.py` regenerates `analysis.json` from the draft labels and
saved outputs. To run new inference, open `CMSC848N_Commitment_Pilot.ipynb` in Colab with an A100.

### Files

| Path | Purpose |
| --- | --- |
| `pilot.py` | Tracker, baselines, evidence checks, caching, and scoring |
| `load_model.py`, `colab_run.py` | Pinned Qwen3.8-27B Colab inference |
| `CMSC848N_Commitment_Pilot.ipynb`, `build_notebook.py` | Self-contained notebook and its builder |
| `build_dataset.py` | Rebuild the draft dataset from archived sources; overwrites draft files |
| `dataset_draft.json`, `experiment_inputs.json`, `dataset_manifest.json` | Conversations with draft answers, model inputs without keys, sampling and attribution |
| `results/` | Model outputs, tracker states, and inference cache |
| `analysis.json`, `error_audit_draft.json` | Preliminary scores and inspected failure cases |
| `provenance/` | Sampled source records, executed notebook and runtime, original export checksums |
| `review/`, `review_agreement.py`, `score_reviewed.py` | Offline review form, agreement, and rescoring |
| `legacy_report/` | Earlier standalone report generator |
| `docs/EXPERIMENT.md`, `ANNOTATION_GUIDE.md` | Pilot design and annotation guide |

### Pilot results

Twelve public meeting excerpts and ten synthetic conversations, with three questions each. Six conversations are
development examples, and the main pilot has eight real and eight synthetic conversations.

| Information given to the model | Real pilot | Synthetic pilot |
| --- | ---: | ---: |
| Full transcript | 24/24 | 24/24 |
| Generated summary | 22/24 | 24/24 |
| Structured tracker | 21/24 | 24/24 |
| Supplied reference summary | 15/24 | Not available |
| Questions only | 17/24 | 10/24 |

These are question-answering scores against draft keys. The high questions-only score revealed weaknesses in the
probes, which v2 addresses. The run used Qwen/Qwen3.8-27B in NF4 4-bit on a Colab A100 40 GB (176 unique calls;
versions in `requirements-observed.txt` and `environment.json`).

For the pilot's review process (`review/review.html`, `review_agreement.py`, `score_reviewed.py`), see
`review/START-HERE.txt`.
