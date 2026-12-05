# Borealis vs. Gemma on Bokmål documents

Did Borealis outperform its parent model, Gemma 3, under the same review instructions? Gemma scored higher on both tasks in this sample.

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

An AI judge scored answers for correctness and support in the document, with model identities hidden and answer order reversed for a second judgment. Revision scores used the predicted label against a fixed reference. Failed responses counted as zero. Borealis had 96 such failures in 540 main responses and Gemma had none. The gap therefore reflects output reliability as well as comprehension. The sample was curated and grading lacked human validation.

## How the calculation works

The [saved scores](paired_families.csv) average nine responses per model, family and task. The analysis gives each family equal weight. It resamples paired families 10,000 times within each publisher, keeping the models together. The 97.5% intervals adjust for two comparisons. The [original settings](config.json) record the model revisions, generation parameters and bootstrap seed for run `7d7023ece039722b`. Pilot and benchmark responses are excluded.

## Try next

Group the `difference` column by `source` and `endpoint`. Does the direction of the gap hold for both publishers? Report the number of families in each group alongside its mean.
