# Commitments Hidden in Conversation

CMSC 848N final project (Fall 2026). A benchmark for conditional, revisable commitments in multi-party dialogue:
who agreed to do what, under which condition, and whether the task is still open. Every question is generated from
an explicit commitment record, so a model can be given the commitment state and we can measure what remains.

All labels of real meetings are AI-made (Claude Opus 5.5 and GPT-6-sol, merged by a third pass). They are checked
by a four-model panel and by a small human check by the three team members.

## Layout

| Path | Contents |
| --- | --- |
| `hc2/` | Code: data preparation, labeling, question generation, the conditions (`methods.py`), scoring, analysis, tables |
| `data/` | Conversations (`meetingbank_tier*.json`, `ami_tierD.json`, `synthetic/`), labels (`gold/`), questions (`qa/`), subsets (`final_subsets.json`) |
| `results/` | Saved model answers (`runs/<model>/<set>/`), scores, and `final/summary.json` with every number in the report |
| `annotations/` | Raw answers of the four-model panel (`panel/`) and of the record audit (`record_audit/`) |
| `review/human_packet/` | The human labeling forms, their keys, and both rounds of human answers |
| `scripts/` | Serving and run scripts; `scripts/analysis/` has three small analyses quoted in the report |
| `docs/ANNOTATION_GUIDE_v2.4.md` | The annotation guide, also used as prompt text |
| `logs/frozen_prompts.json` | Hashes of the frozen prompts |
| `legacy_pilot/pilot.py` | Tracker prompt of the October pilot, used by one condition; the full pilot is on branch `main` |
| `tests/` | Unit tests |

Sets: A and B are MeetingBank (small, large), C is synthetic, D is AMI, E and F are the fresh MeetingBank test sets.

## Setup

Python 3.10 or later. The analysis needs no third-party packages; figures need `matplotlib`, tests need `pytest`.
`requirements-observed.txt` and `environment.json` record the versions used for the runs.

```bash
python3 -m venv .venv && . .venv/bin/activate && pip install matplotlib pytest
python3 -m pytest -q tests
```

## Reproduce the reported numbers (no GPU, no API key)

```bash
python3 -m hc2.final_analysis      # results/final/summary.json
python3 -m hc2.final_tables        # LaTeX tables in report/final/tables/
python3 -m hc2.figures             # main table and figures in report/
python3 scripts/analysis/official_summary_subset.py
python3 scripts/analysis/changed_plan_errors.py
python3 scripts/analysis/human_agreement.py
```

## Rerun the experiments

These need model access. Open-weight models are served with vLLM (`scripts/serve.sbatch`, Slurm) or llama.cpp
(`scripts/tuo_*.sh`, Flux); set `HC2_ROOT` (scratch directory), `HC2_ENDPOINTS` (where endpoint files are written),
and `LLAMA_SERVER` (path to `llama-server`) for your system. The frontier models run through their command-line clients.

```bash
sbatch scripts/serve.sbatch qwen38 Qwen/Qwen3.8-27B 1 4 65536 --max-num-seqs 128 --reasoning-parser qwen3
scripts/run_subject.sh qwen38                     # all conditions on sets A-D, then scoring
python3 -m hc2.run --subject qwen38 --bundle data/gold/tierB.json --qa data/qa/tierB.json --split test --methods oracle_para
scripts/final_frontier.sh gpt6sol 10              # frontier reader on the panel-checked subset
scripts/final_fresh.sh gpt6sol 10 tierE           # fresh sets
python3 -m hc2.panel --round 1 --tiers tierB,tierA,tierD,tierE   # annotation panel (round 2: discussion)
```

Rebuilding the labels (`hc2.annotate`, `hc2.adjudicate`, `hc2.build_gold`) writes the raw labeler outputs to
`annotations/`; they are not stored here, and `data/gold/` holds the merged labels.

## Data and licenses

MeetingBank (Hu et al., 2023) and the AMI corpus (Carletta et al., 2006) are used under their original licenses.
The synthetic dialogues are written by Claude Opus 5.5 from programmatically sampled timelines. Code: see `LICENSE`.

An AI coding agent (Claude Code) wrote most of the code and ran the labeling and experiments under plans the team approved.
