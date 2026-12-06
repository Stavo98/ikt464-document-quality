# Borealis vs. Gemma on Bokmål documents

Did Borealis outperform its parent model, Gemma 3, under the same review instructions? Gemma scored higher on both tasks in the original JSON study. In [Experiment 3](results/README.md#experiment-3-response-format), the accuracy gap on revisions depended on how we asked the models to answer.

The [512 vs. 1,024 token comparison](results/README.md#doubling-the-output-limit) shows how much of the gap remained when both models had more space to answer.

## Experiment 4

Read the [results and examples](results/README.md#experiment-4-evidence-before-classification) or run `python studies/borealis/compare_evidence.py` from the repository root to summarize the [540 scored answers](results/evidence.csv) offline.

The [four-line prompt](experiment4.py) uses the Experiment 3 runner and puts the classification last. Only the format instruction changes. The 90 existing revisions all have definite labels. They test sensitivity to small edits and paraphrases, with no new ambiguity set.

Use the environment below. Generation resumes from the printed folder. Replace `RUN_FOLDER` with that path.

```sh
python studies/borealis/experiment4.py --check
python studies/borealis/experiment4.py
python studies/borealis/score_evidence.py RUN_FOLDER --prepare RUN_FOLDER/packets.json
```

### Scoring rules

Review the shuffled answers against the supplied passages and reference, without seeing model or seed. Give each of the first three components 0 or 1 independently, even if the final label is wrong. Use context across lines to resolve references, but score an incorrect quotation separately from a correct interpretation. Ignore harmless punctuation and layout variations. Missing, materially false or contradictory content scores zero on the affected component. Keep usable components of truncated answers.

1. **Edit.** Identify the actual old and new wording with short, accurate quotes or exact changed values in context. A one-sided insertion or deletion must identify the affected clause. For whitespace, name the spacing, paragraph or line-break change.
2. **Before.** State the original proposition accurately, including the relevant subject, number, scope or negation. A quotation alone in the edit field earns no interpretation credit.
3. **After.** State the revised proposition accurately. Explicitly saying that a correctly explained proposition still holds is sufficient for a paraphrase. A generic “same meaning” without an anchored proposition earns no interpretation credit. For whitespace, accept a correct summary of the same affected content on both sides.
4. **Classification.** Match the explicit decision to the reference label automatically. An absent or conflicting decision earns zero.

Save a JSON object mapping each anonymous answer ID to `[edit, before, after, "brief reason"]`. Score the reviewed answers with the command below. Report the four rates separately and the fraction passing all four. Split out spacing-only edits because they have no changed proposition to interpret. No API key is needed.

```sh
python studies/borealis/score_evidence.py RUN_FOLDER --ratings RUN_FOLDER/ratings.json --output RUN_FOLDER/scored.csv
```

## Experiment 3

Run `python studies/borealis/score_formats.py` to summarize the [published decisions and explanations](results/response_formats.csv) offline. Each row matches the original JSON answer to a label alone and a label with a short explanation.

To rerun just these two new revision formats, use the same environment and checkpoint access described below. No API judge is involved.

```sh
python studies/borealis/experiment3.py --check
python studies/borealis/experiment3.py
```

The runner resumes from its printed folder. To score fresh responses, replace `RUN_FOLDER` with that path and `ORIGINAL_JSONL` with the original 512-token response log. Choose a new output filename to preserve the published table.

```sh
python studies/borealis/score_formats.py --run RUN_FOLDER --baseline ORIGINAL_JSONL --csv RUN_FOLDER/scored.csv
```

## Run the comparison

From the repository root, check the 30 documents and 180 tasks offline. This only needs Python.

```sh
python studies/borealis/run.py --check
```

For fresh answers, use a Python 3.12 environment with CUDA. The original run used a 32 GB V100. Allow about 50 GB of disk space for both BF16 checkpoints. You need access to [Gemma 3](https://huggingface.co/google/gemma-3-12b-it) and [Borealis](https://huggingface.co/NbAiLab/borealis-12b) on Hugging Face. Sign in with `hf auth login` after installing the study dependencies, or set `HF_TOKEN` in the environment.

```sh
python -m pip install -r studies/borealis/requirements.txt
python studies/borealis/run.py --limit 1
python studies/borealis/run.py
```

The trial uses one document, both models and three seeds (36 responses). It still downloads both checkpoints. The full run generates 1,080 responses and scores revisions locally in `revisions.csv`. Repeat a command to resume it. Use `--name repeat2` for an independent run.

### Optional paid comprehension grading

Set `OPENAI_API_KEY` in the environment and run the following to reuse the generated answers and score both outcomes. This sends the source, references and anonymous answers to OpenAI for 540 paid judgments in a full run. Use the same `--limit` or `--name` if you used one earlier.

```sh
python studies/borealis/run.py --judge
```

Check the judge model and estimated rates in [config.json](config.json) before running. The script pauses at an estimated $30 per run. Actual charges depend on your provider. If a request is interrupted, verify its billing status before clearing its `.pending` file. Completed grades are reused. The combined table is `paired_families.csv` in the printed run folder.

### Change the experiment

Edit [prompt.py](prompt.py) for instructions, [config.json](config.json) for sampling or hardware, and [cases.jsonl](cases.jsonl) for questions, constructed revisions and reference answers. [documents.jsonl](documents.jsonl) holds the source excerpts. Keep six tasks per document. Changes to inputs or runner code select a new run folder automatically.

This rerun covers the two main outcomes. The original pilot, judge calibration, extra revision audit, NorQuAD benchmark and remote orchestration are excluded. New results have fewer validation checks than the original study.

## Inspect the saved comparison

See the [verified server results](results/README.md) for the run inventory, paired scores and an analysis of failed responses.

```sh
python studies/borealis/analyze.py
```

| Task | Borealis 12B | Gemma 3 12B IT | Borealis minus Gemma | Adjusted 97.5% interval |
| --- | ---: | ---: | ---: | ---: |
| Comprehension | 73.15% | 89.07% | −15.93 pp | −25.00 to −6.85 pp |
| Meaning changes | 65.19% | 85.19% | −20.00 pp | −30.74 to −8.52 pp |

Differences are in percentage points (pp). Negative values favor Gemma.

## What was measured

The [30 document families](sources.csv) cover 15 Statistics Norway topics and 15 parliamentary proposals. Each supplied three questions and three constructed revisions. Both models answered each item with three random seeds under the same 512-token limit.

The excerpts use [Statistics Norway text under CC BY 4.0](https://www.ssb.no/diverse/lisens) and [Stortinget text under NLOD 2.0](https://data.stortinget.no/om-datatjenesten/bruksvilkar/). We extracted prose, normalized whitespace and omitted navigation and tables. The altered versions are research examples created for this study.

An AI judge scored answers for correctness and support in the document, with model identities hidden and answer order reversed for a second judgment. Revision scores used the predicted label against a fixed reference. Failed responses counted as zero. Borealis had 96 such failures in 540 main responses and Gemma had none. The gap therefore reflects output reliability as well as comprehension. The sample was curated and grading lacked human validation.

## How the calculation works

The [saved scores](paired_families.csv) average nine responses per model, family and task. The analysis gives each family equal weight. It resamples paired families 10,000 times within each publisher, keeping the models together. The 97.5% intervals adjust for two comparisons. The [original settings](config.json) record the model revisions, generation parameters and bootstrap seed for run `7d7023ece039722b`. Pilot and benchmark responses are excluded.

## Try next

Group the `difference` column by `source` and `endpoint`. Does the direction of the gap hold for both publishers? Report the number of families in each group alongside its mean.
