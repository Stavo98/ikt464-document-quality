# Tally of 20261015_181607

Judge model: Qwen/Qwen2.5-7B-Instruct (assumed)

## Change labels per run

| run                 | changes | keep | revert | edit | other | checks |
|---------------------|---------|------|--------|------|-------|--------|
| audi_comments       | 8       | 6    | 2      | 0    | 0     | 3      |
| audi_nocomments     | 8       | 3    | 4      | 1    | 0     | 1      |
| audi_noprev         | 0       | 0    | 0      | 0    | 0     | 0      |
| flaubert_comments   | 52      | 51   | 0      | 1    | 0     | 5      |
| flaubert_nocomments | 52      | 52   | 0      | 0    | 0     | 0      |
| flaubert_noprev     | 0       | 0    | 0      | 0    | 0     | 0      |
| mazda_comments      | 3       | 3    | 0      | 0    | 0     | 0      |
| mazda_nocomments    | 3       | 3    | 0      | 0    | 0     | 0      |
| mazda_noprev        | 0       | 0    | 0      | 0    | 0     | 0      |

## Labels per variant

| variant    | changes | keep        | revert    | edit      |
|------------|---------|-------------|-----------|-----------|
| comments   | 63      | 60/63 (95%) | 2/63 (3%) | 1/63 (2%) |
| nocomments | 63      | 58/63 (92%) | 4/63 (6%) | 1/63 (2%) |

## Changes labelled differently with and without comments

| document | change | comments | nocomments |
|----------|--------|----------|------------|
| audi     | 1      | keep     | revert     |
| audi     | 2      | keep     | revert     |
| audi     | 3      | keep     | edit       |
| flaubert | 23     | edit     | keep       |

## Comment statuses vs answer key

| run               | correct    | statuses                                                                                                                                                                                                                                                                           |
|-------------------|------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| audi_comments     | 1/7 (14%)  | C1: fixed ✓; C2: partially implemented ✗ (expected fixed); C3: ignored ✗ (expected fixed); C4: partially implemented ✗ (expected fixed); C5: partially implemented ✗ (expected ignored); C6: fixed ✗ (expected ignored); C7: fixed ✗ (expected partially implemented); C8: ignored |
| flaubert_comments | 4/4 (100%) | C1: fixed ✓; C2: fixed ✓; C3: fixed ✓; C4: fixed ✓; C5: fixed                                                                                                                                                                                                                      |
| mazda_comments    | 3/6 (50%)  | C1: partially implemented ✗ (expected fixed); C2: partially implemented ✗ (expected fixed); C3: ignored ✗ (expected fixed); C4: ignored ✓; C5: ignored ✓; C6: ignored ✓; C7: ignored                                                                                               |

Overall: 8/17 (47%) correct, 2 over-claimed (said changed, was not), 2 under-claimed (said not changed, was).

## Checks by kind

| run                 | quote not found | quote unchanged | revert mismatch |
|---------------------|-----------------|-----------------|-----------------|
| audi_comments       | 2               | 1               | 0               |
| audi_nocomments     | 0               | 0               | 1               |
| audi_noprev         | 0               | 0               | 0               |
| flaubert_comments   | 4               | 0               | 1               |
| flaubert_nocomments | 0               | 0               | 0               |
| flaubert_noprev     | 0               | 0               | 0               |
| mazda_comments      | 0               | 0               | 0               |
| mazda_nocomments    | 0               | 0               | 0               |
| mazda_noprev        | 0               | 0               | 0               |

