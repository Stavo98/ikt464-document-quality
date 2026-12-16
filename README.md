# AI Document Quality: LLM review of scientific paper revisions

A local LLM reviews a revision of a scientific paper and reports what is wrong with it. The
reviewer is tested on the 42 annotated papers of [Re3-Sci](dataset/Re3-Sci_v1) with two
hypotheses:

1. **Reviewer comments.** Giving the model the reviewers' comments makes it accept more of the
   revision's changes. Measured against the human annotations, with comments from a different
   paper as a control.
2. **Access to the previous revision.** A model that sees what changed since the previous
   revision raises more concrete problems than the same model given only the current revision.
   Both variants get the whole current text and the same task; one also gets the changed
   sentences (before and after). The concreteness of the problems is rated by a blinded Claude
   judge, validated against 80 hand labels.

## Models

All runs use greedy decoding (deterministic) with thinking turned off.

| Group | Models (Hugging Face id) |
| --- | --- |
| 8B models | `ibm-granite/granite-4.1-8b`, `mistralai/Ministral-3-8B-Instruct-2512-BF16`, `Qwen/Qwen3-8B` |
| Qwen3 by size | `Qwen/Qwen3-4B-Instruct-2507`, `Qwen/Qwen3-8B`, `Qwen/Qwen3-14B`, `Qwen/Qwen3-30B-A3B-Instruct-2507` |

The concreteness judge is `claude-opus-5` (effort medium) through the Claude API.

## Setup

```bash
python -m venv .venv
.venv/bin/pip install -r requirements_rocm.txt   # AMD GPU (ROCm 7.14)
.venv/bin/pip install -r requirements.txt        # otherwise (CPU, or CUDA on Linux)
```

The runs were made with `requirements_rocm.txt` on an AMD MI210. With 32 GB of RAM, run one model at a time; `STREAM=1` loads
the weights straight onto the GPU, which is needed for 14B models.

## Running the tests

Run from the repo root. Each run writes one folder under `hypothesis_test/runs/`; to resume an
interrupted run, start it again with `OUT=` set to that folder.

```bash
# 1. Reviewer comments: with vs without
MODEL=Qwen/Qwen3-8B hypothesis_test/run_judge_tmux.sh start
#    control: comments from a different paper (seeds 0, 42, 84)
MODEL=Qwen/Qwen3-8B SHUFFLE=1 SEED=0 hypothesis_test/run_judge_tmux.sh start

# 2. Previous revision: final text + changed sentences vs final text only
MODEL=Qwen/Qwen3-8B TEST=fullprev hypothesis_test/run_judge_tmux.sh start
MODEL=Qwen/Qwen3-14B TEST=fullprev STREAM=1 hypothesis_test/run_judge_tmux.sh start

hypothesis_test/run_judge_tmux.sh status       # or attach (detach with Ctrl-b, d)
```

Other settings are described at the top of
[run_judge_tmux.sh](hypothesis_test/run_judge_tmux.sh).

### Figures

```bash
.venv/bin/python hypothesis_test/tally.py --all     # tables for every finished run
.venv/bin/python hypothesis_test/plot_report.py     # report figures + number CSVs
```

`plot_report.py` writes to `hypothesis_test/report_figures/`, using the newest complete run per
model and test:

| Figure | Shows |
| --- | --- |
| `comments_8b_A`, `comments_sizes_A` | increase in accepted changes with real and shuffled comments |
| `comments_8b_B`, `comments_sizes_B` | share of reviewer comments the model says were handled |
| `comments_8b_keep`, `comments_sizes_keep` | share of accepted changes without, with real and with shuffled comments |
| `fullprev_8b_A`, `fullprev_sizes_A` | problems raised per paper, with vs without the changed sentences |

The numbers behind them, with p-values, are in `comments_numbers.csv` and `fullprev_numbers.csv`.

## Concreteness judge

[judge_concreteness.py](hypothesis_test/judge_concreteness.py) rates every problem raised in the
previous-revision runs (2,413 problems from 6 models and both variants).

- **Blinding:** the judge sees the paper's final text, exactly as the models saw it, and the
  problems with neutral ids, shuffled across models and variants. Which model and variant raised
  each problem is only in `key.csv`, which is never sent. Problems that mention a change could
  reveal the variant, so results are also reported without them.
- **Rubric:** `located` (points to a findable place), `specific_defect` (names a checkable error,
  not advice), `defect_type` and `true_in_text` (`yes`/`no`/`cannot_tell`). A problem is
  **concrete** if it is located and names a specific defect. The full rubric is `RUBRIC` in the
  script.
- **Validation:** 80 random problems were labelled by hand without seeing the judge's labels.
  Problems marked "throughout" counted as located when they named a findable example.

```bash
ant auth login                          # or: export ANTHROPIC_API_KEY=... in this shell only
S=hypothesis_test/judge_concreteness.py
.venv/bin/python $S prepare             # collect and blind the problems (fixed seed)
.venv/bin/python $S estimate            # token and cost estimate, no API call
.venv/bin/python $S run --max-cost 25   # label them; resumable, stops at the cost limit
.venv/bin/python $S sample --n 80       # hand-label sample: fill in judge/human_sample.csv
.venv/bin/python $S analyze             # judge/results.md and results.csv
```

Don't rerun `prepare` once labelling has started: it reassigns the ids, so existing labels would
no longer match. The full run took 97 API calls and cost $14.57. Results are in
[results.md](hypothesis_test/judge/results.md).
