# Borealis and Gemma results

## Doubling the output limit

**6 December 2026.** Giving both models 1,024 output tokens recovered seven correct Borealis answers. Gemma still led on both tasks. The extra space improved comprehension more than revision classification.

| Task | Model | 512 tokens | 1,024 tokens | Change (percentage points) |
| --- | --- | ---: | ---: | ---: |
| Comprehension | Borealis | 73.15% | 75.19% | +2.04 |
| Comprehension | Gemma | 89.07% | 89.07% | 0.00 |
| Meaning change | Borealis | 65.19% | 65.56% | +0.37 |
| Meaning change | Gemma | 85.19% | 85.19% | 0.00 |

At 1,024 tokens, Gemma led by 13.89 points on comprehension (adjusted 97.5% interval 5.00 to 22.41) and 19.63 points on meaning change (8.52 to 30.00). Both intervals favor Gemma. Only the revision interval clears the study's strict threshold of more than five points throughout.

### What changed in the answers

Of the 83 Borealis answers cut off at 512 tokens, 75 still hit the higher limit, one finished with invalid JSON and seven became scorable. All seven were correct, including six comprehension answers and one revision. Total unscorable outputs fell from 96 to 89 of 540. Borealis used 150,811 output tokens across the main run, up 37% from 110,046.

Every other Borealis answer and all 540 Gemma answers were identical across runs. The judge received identical paired answers in both orders for 218 of 270 comprehension comparisons. On those 218, one Borealis score fell by half a point and two Gemma changes canceled out. That explains why six recovered comprehension answers yielded a net gain of 5.5 out of 270. Grading variation contributes to the observed change.

On the separate NorQuAD benchmark, Borealis token F1 rose from 33.09% to 35.61%. Gemma stayed at 38.03%. Exact match stayed at 2.78% for Borealis and 0% for Gemma.

### Run log and verification

The [matched answers table](token_limit_pairs.csv) logs scores, errors, lengths and exact text agreement for all 1,080 main responses. The [summary](token_limit_summary.csv) reports changes as 1,024 minus 512. The gap is Borealis minus Gemma. The exploratory 97.5% intervals for change use 10,000 paired bootstrap draws of the same 30 document families within publisher. They are individual intervals, without a simultaneous guarantee across the six rows.

Run `4feb0a0deb09ead3` used the original prompts, input documents, checkpoint revisions, runtime versions, seeds, 8,192-token context and scoring rules from `7d7023ece039722b`. Only the candidate output limit changed. All 1,512 response keys and prompt hashes matched, including 72 pilot and 360 benchmark responses. The pilot passed all 20 judge controls. All 648 main judgments completed. Independent scoring reproduced all 1,080 main scores and passed 39 report checks in each run.

The new run's estimated API cost was $5.33 including pilot and controls, with no pending charges. GPU costs are excluded. The full log and raw records stay locally under `studies/borealis/runs/replication-1024/`. The server and local copies of `research/borealis-gemma-nb/runs/4feb0a0deb09ead3/responses.jsonl` shared SHA-256 `b37a66bc2293ef20db33a2c081a8d9f162b4fefb63a36d5016fbe93452d6a430`.

## Original 512-token study

**The results go against the hypothesis that Borealis would outperform Gemma.** Gemma led on both tasks for both publishers. The adjusted intervals favor Gemma by more than the prespecified five percentage points on each task.

| Main outcome | Borealis | Gemma | Borealis minus Gemma | Adjusted 97.5% interval |
| --- | ---: | ---: | ---: | ---: |
| Comprehension | 73.15% | 89.07% | −15.93 pp | −25.00 to −6.85 pp |
| Meaning change | 65.19% | 85.19% | −20.00 pp | −30.74 to −8.52 pp |

The [paired scores](main_scores.csv) contain one row per case and seed, with both models side by side. Scores range from zero to one. Comprehension averages two judgments with answer order reversed, so a disagreement can produce 0.5. Revision labels are scored directly. An empty error field means the answer was scorable.

All 1,080 main answers matched their prompts and expected case, seed and model combinations. Rescoring the raw outputs with saved judgments reproduced every individual score and all 60 [family averages](../paired_families.csv). Run `python studies/borealis/analyze.py` from the repository root to reproduce the intervals. The analysis resamples 30 document families within publisher, keeping the two model scores paired.

## Why the output limit matters

Borealis lost 96 of 540 answers to the scoring rules. Of these, 83 reached the 512-token limit and 13 had invalid JSON. Gemma had no such failures. These answers count as zero in the primary analysis.

As a follow-up check, restrict both models to the **same** case and seed pairs where both answers were scorable.

| Task | Pairs retained | Borealis | Gemma |
| --- | ---: | ---: | ---: |
| Comprehension | 217 of 270 | 91.01% | 91.47% |
| Meaning change | 227 of 270 | 77.53% | 85.46% |

The comprehension gap nearly disappears on this subset. The revision gap persists. Selecting cases by output success can remove harder examples, so these figures are descriptive. The follow-up above keeps every case in the denominator.

## Server verification on 5 December 2026

The three [server response hashes](SHA256SUMS) matched the November archive byte for byte. The server held one main experiment and two earlier pilots. The November 11 analysis used only the main split of the final run.

| Run | Pilot | Main | NorQuAD | Use |
| --- | ---: | ---: | ---: | --- |
| `3168795afd00881f` | 72 | 0 | 0 | First formatting pilot |
| `5b6c2b0a0bfcd222` | 72 | 0 | 0 | Revised pilot |
| `7d7023ece039722b` | 72 | 1,080 | 360 | Final protocol |

On the original machine, the raw responses are under `studies/borealis/runs/2026-11-11-7d7023ece039722b/server/<run>/responses.jsonl`. The same local run folder contains the saved judge records, report, plots and original ZIP. Git excludes that folder to keep the shared project small.
