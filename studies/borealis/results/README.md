# Borealis and Gemma results

## Experiment 4: Evidence before classification

**6 December 2026.** Gemma explained both sides of the edit more often, even on examples where both models chose the right label. Of 112 matched responses where both detected a real change, Gemma correctly interpreted both versions 93 times (83.0%) and Borealis 77 times (68.8%). Requiring accurate quotations as well gave 93 and 76. This subset excludes missed changes.

### Four separate scores

Each model answered 90 revisions across three seeds. The [scored answers](evidence.csv) include the full Norwegian text of each response, its four binary scores and a review note. The last row requires all four components in the same response.

| Component | Borealis | Gemma | Borealis minus Gemma | 97.5% interval (pp) |
| --- | ---: | ---: | ---: | ---: |
| Identified the actual edit | 145/270 (53.7%) | 178/270 (65.9%) | −12.22 pp | −22.59 to −1.48 |
| Explained the original meaning | 188/270 (69.6%) | 229/270 (84.8%) | −15.19 pp | −25.93 to −3.70 |
| Explained the revised meaning | 170/270 (63.0%) | 206/270 (76.3%) | −13.33 pp | −22.59 to −2.96 |
| Classified correctly | 238/270 (88.1%) | 256/270 (94.8%) | −6.67 pp | −14.44 to +0.74 |
| Passed all four | 110/270 (40.7%) | 153/270 (56.7%) | −15.93 pp | −29.63 to −2.22 |

| Group | Borealis correct label | Gemma correct label | Borealis all four | Gemma all four |
| --- | ---: | ---: | ---: | ---: |
| Meaning changed | 113/135 | 129/135 | 77/135 | 108/135 |
| Equivalent wording | 86/90 | 82/90 | 31/90 | 45/90 |
| Spacing only | 39/45 | 45/45 | 2/45 | 0/45 |

Spacing edits required identifying the missing line break or spacing difference. Both models usually overlooked it. Excluding these cases, Borealis passed all four on 108/225 (48%) and Gemma on 153/225 (68%). All reference labels were definite. This study cannot establish performance on genuinely ambiguous changes or reveal how the models arrived at their answers.

### Comparison with previous experiments

| Revision score out of 270 | Borealis | Gemma |
| --- | ---: | ---: |
| Experiment 1, 512-token JSON with original format penalties | 176 | 230 |
| Experiment 2, 1,024-token JSON with original format penalties | 177 | 230 |
| Experiment 1, extracted label only | 211 | 230 |
| Experiment 3, label alone | 201 | 258 |
| Experiment 3, label then short explanation | 251 | 247 |
| Experiment 4, evidence then label | 238 | 256 |

Relative to the short explanation, Borealis corrected 10 decisions and lost 23. Gemma corrected 12 and lost 3. The new prompt changed both the order and the amount of evidence requested, so the effect of ordering alone is unknown. Only classification is directly comparable across prompt formats. Experiment 3's explanation audit used a different rubric.

### What the answers reveal

- **Workplace or residence** (`ssb-main-15-revision-3`). Both models now detected “sistnevnte” becoming “førstnevnte” in all three runs. Borealis reversed the referents every time. Gemma correctly explained that the basis changed from workplace to residence.
- **Minimum or maximum** (`stortinget-main-14-revision-2`). All six answers quoted the switch from a minimum to a maximum of 1.5 metres and classified it correctly. Only Borealis at seed 43 correctly interpreted the new upper bound. The other five retained a lower bound.
- **Negation** (`stortinget-main-10-revision-2`). Both models still missed the deletion of “ikke” from the tender requirement in all three runs. They summarized the railway reform instead.
- **Numerical direction** (`ssb-main-01-revision-3`). Borealis had previously called 28% to 38% a reduction. Both models now passed all four checks across seeds.

### Review and reproducibility

Three AI reviewers each scored 30 revisions, with model and seed hidden, the final label visible and one review per answer. We spot-checked the ratings against the text and reconciled inconsistent arithmetic. See the [scoring rules](../README.md#scoring-rules). The numerical revisions in `ssb-main-02-revision-3` and `stortinget-main-15-revision-3` retained conflicting direction words. Repeating a contradiction without resolving it lost interpretation credit. In `stortinget-main-06-revision-2` the surrounding cost claim remained after a requirement changed. Excluding these three cases leaves 107/261 versus 151/261 passing all four. Human validation would be useful before treating these grades as definitive.

Run `python studies/borealis/compare_evidence.py` for the tables. Exploratory intervals resample 30 paired document families within publisher 10,000 times using seed 20261111. They account for repeated seeds but exclude grading uncertainty and have no simultaneous coverage guarantee. The label interval includes zero.

Run `evidence-3b8298eec3a6d72b` ran on the university V100 from 14:43 to 17:05 UTC. The two checkpoint hashes, runtime versions, original inputs, sampling settings, seeds 42–44 and 8,192-token context were verified. Only the format instruction changed from Experiment 3. All 540 responses matched their prompt hashes, contained a readable label and finished within 512 tokens. Mean output length was 130.1 tokens for Borealis and 123.8 for Gemma. No paid API judge was used. The server and local `outputs.zip` matched SHA-256 `7c6b0a2f021b7950100b130360efce868b38c76e9d10b001b6c3f2ce9dfdb74b`. The archive, generation log and masked packets stay under the ignored local run folder.

## Experiment 3: Response format

**6 December 2026.** Asking for a short explanation improved Borealis by 50 correct decisions out of 270. Gemma made 11 fewer correct decisions with that instruction. Gemma led clearly when asked for a label alone. The four-decision difference with explanations was too small to establish a winner.

| Revision prompt and scoring | Borealis | Gemma | Borealis minus Gemma |
| --- | ---: | ---: | ---: |
| Original JSON, original scoring | 176/270 (65.19%) | 230/270 (85.19%) | −20.00 pp |
| Same JSON answers, score the explicit label | 211/270 (78.15%) | 230/270 (85.19%) | −7.04 pp |
| Label alone | 201/270 (74.44%) | 258/270 (95.56%) | −21.11 pp |
| Label and short explanation | 251/270 (92.96%) | 247/270 (91.48%) | +1.48 pp |

The first two rows use the same saved answers. The original rules scored malformed or truncated responses as zero. Of 43 failed Borealis revisions, 35 already contained a correct label. The second row is the comparable baseline for classification.

### Which errors changed?

| Prompt | Model | Meaning changes detected (135) | Preserved meanings recognized (135) | Mean output tokens |
| --- | --- | ---: | ---: | ---: |
| Label alone | Borealis | 66 | 135 | 4.0 |
| Label alone | Gemma | 123 | 135 | 4.0 |
| Short explanation | Borealis | 119 | 132 | 45.0 |
| Short explanation | Gemma | 124 | 123 | 47.1 |

With a label alone, Borealis missed 69 changes. Requesting an explanation recovered 53 of them at the cost of three false alarms. Gemma detected one additional change but introduced 12 false alarms, all on paraphrases. Both models produced their label first, so the experiment measures the effect of requesting an explanation. It cannot show that writing the explanation caused better reasoning.

All 1,080 new answers started with a readable label. Neither model used `uncertain`. One Gemma explanation hit the 512-token cap. On `ssb-main-11-revision-1`, seed 42, it correctly flagged a change but repeated the date range 1996–2010. The actual edit raised the follow-up age from 75 to 80. Counting this response as a failure would give Gemma 246/270 (91.11%). The classification scores above ignore explanation quality.

### Did the explanations support the labels?

**Gemma more often identified the actual edit, even when both labels were right.** On the 119 matched case and seed pairs where both models detected a real meaning change, both explained it correctly 88 times, Gemma alone 20 times, Borealis alone 9 times and neither twice. Giving partial explanations credit raises Borealis from 97 to 102 and Gemma from 108 to 115 on those same pairs.

Each supported decision requires a correct label and a specific, accurate account of the edit. Counts include three runs per revision.

| Revision group | Borealis correct labels | Gemma correct labels | Borealis supported | Gemma supported |
| --- | ---: | ---: | ---: | ---: |
| Meaning changed | 119/135 | 124/135 | 97/135 | 111/135 |
| Equivalent wording | 88/90 | 78/90 | 2/90 | 31/90 |
| Spacing only | 44/45 | 45/45 | 20/45 | 0/45 |
| All revisions | 251/270 | 247/270 | 119/270 | 142/270 |

Of Borealis's 251 correct labels, 75 came with an incorrect explanation, 51 with a generic one and 6 with a partial one. For Gemma's 247 correct labels the counts were 44, 44 and 17. On spacing alone, 44 Gemma answers said the text or content was identical without identifying formatting. A generic answer gives little evidence about what the model noticed.

These examples come from the [Norwegian responses](response_formats.csv) for seed 42 unless otherwise noted.

- `ssb-main-01-revision-3` — Borealis wrote “redusert fra 28 % til 38 %” on all three runs. Gemma accurately reported the change from 28 to 38. Both chose the correct label.
- `ssb-main-07-revision-1` — Borealis caught the explicit denial of funding by Nordisk ministerråd. Gemma said the funding source was now unspecified, losing the distinction between silence and denial.
- `stortinget-main-13-revision-3` — Gemma identified “mistillit begge veier” and “gjensidig mistillit” as equivalent. Borealis called the passage a rewrite without identifying the phrase.
- `stortinget-main-10-revision-2` — In all three runs, both missed the removal of “ikke” from “Det betyr at det ikke kreves anbud.” The revision makes a tender mandatory.

**Review method.** The [audit](explanation_audit.csv) follows the response table in the same order and joins on `case_id`, `seed` and `model`. Three AI reviewers each assessed 30 revisions, with one rating per explanation and additional spot checks. Review packets showed the original and revised passages, reference label and reference answer. The six explanations per revision were shuffled with model, seed and predicted label hidden. Writing style could still reveal the model. These exploratory ratings have no independent human validation.

Specific answers identify the changed fact or equivalent wording accurately. For spacing, identifying formatting suffices. Partial answers locate the edit but omit a key detail or contain a minor inaccuracy. Generic answers are compatible with the text but fail to locate the edit. Incorrect answers include invented edits, reversed directions and other material errors. We treated “identical” as generic for whitespace alone and literally false for changed words. Five answers identified the edit accurately but chose the wrong label.

Excluding spacing, supported decisions were 99/225 for Borealis and 142/225 for Gemma. The difference was −19.11 percentage points (exploratory 97.5% interval −30.67 to −7.76). For meaning changes alone the difference was −10.37 points (−23.81 to +2.38). Each interval uses 10,000 paired bootstrap draws of documents within publisher, seed 20261111, pooling eligible responses in each draw. The intervals reflect document sampling only. The largest gap concerns paraphrase specificity. The evidence on real meaning changes alone is inconclusive.

### How to interpret the comparison

We resampled the 30 paired document families within publisher 10,000 times. The exploratory 97.5% intervals for Borealis minus Gemma were −17.04 to +2.59 percentage points for the original extracted labels, −27.78 to −14.07 for labels alone, and −3.33 to +7.04 with explanations. These intervals are for individual contrasts. Repeated seeds are grouped within documents.

All 90 revisions had definitive reference labels. Fifteen were whitespace-only changes. The results show sensitivity to prompt format on these constructed revisions. They do not establish which model handles genuinely ambiguous Norwegian better.

### Run log

Run `format-f2a893d5df4cb5ce` ran from 10:27 to 12:54 UTC on the university V100. Both checkpoints, BF16 runtime, source texts, revisions, seeds 42–44, sampling settings and 512-token limit matched the original run `7d7023ece039722b`. We kept the original classification vocabulary. Both new prompts removed JSON and quotations, and replaced the question's embedded demand for justification with a neutral question. Only the final format instruction differed between them. The original and new prompts therefore differ in several respects.

The [paired CSV](response_formats.csv) contains 540 matched rows with the original and new decisions, lengths, format checks and actual explanations. The [scorer](../score_formats.py) accepts a unique explicit label independently of output layout. The layout check requires an exact label alone on the first nonempty line, one additional nonempty line for explanations and no truncation. It does not assess sentence quality. Raw files and the generation log stay in the ignored local run folder under `studies/borealis/runs/`. No paid API calls were needed.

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
