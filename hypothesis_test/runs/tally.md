# Model comparison

| judge model                   | status accuracy | over-claims | under-claims | keep (comments) | keep (no comments) | checks | folder          |
|-------------------------------|-----------------|-------------|--------------|-----------------|--------------------|--------|-----------------|
| Qwen2.5-7B-Instruct (assumed) | 1/7 (14%)       | 2           | 1            | 6/8 (75%)       | 3/8 (38%)          | 4      | 20261015_173914 |
| Qwen2.5-7B-Instruct (assumed) | 8/17 (47%)      | 2           | 2            | 60/63 (95%)     | 58/63 (92%)        | 9      | 20261015_181607 |

- **status accuracy**: comment statuses that match answer_keys.json (comments variant).
- **over-claims**: said fixed/partially/made worse when nothing changed.
- **under-claims**: said ignored when the comment was in fact handled.
- **keep (comments)** vs **keep (no comments)**: share of changes accepted with and without reviewer comments - the hypothesis.
- **checks**: failed deterministic checks across all runs (claims the diff does not support).

## Status accuracy per document

| judge model                   | audi      | flaubert   | mazda     |
|-------------------------------|-----------|------------|-----------|
| Qwen2.5-7B-Instruct (assumed) | 1/7 (14%) | —          | —         |
| Qwen2.5-7B-Instruct (assumed) | 1/7 (14%) | 4/4 (100%) | 3/6 (50%) |

