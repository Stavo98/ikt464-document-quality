# Borealis and Gemma results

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

The comprehension gap nearly disappears on this subset. The revision gap persists. Selecting cases by output success can remove harder examples, so these figures are descriptive. A useful next experiment would repeat the same cases and seeds at 512 and 1,024 output tokens for both models, recording truncation and accuracy separately.

## Server verification on 5 December 2026

The three [server response hashes](SHA256SUMS) matched the November archive byte for byte. The server held one main experiment and two earlier pilots. The November 11 analysis used only the main split of the final run.

| Run | Pilot | Main | NorQuAD | Use |
| --- | ---: | ---: | ---: | --- |
| `3168795afd00881f` | 72 | 0 | 0 | First formatting pilot |
| `5b6c2b0a0bfcd222` | 72 | 0 | 0 | Revised pilot |
| `7d7023ece039722b` | 72 | 1,080 | 360 | Final protocol |

On the original machine, the raw responses are under `studies/borealis/runs/2026-11-11-7d7023ece039722b/server/<run>/responses.jsonl`. The same local run folder contains the saved judge records, report, plots and original ZIP. Git excludes that folder to keep the shared project small.
