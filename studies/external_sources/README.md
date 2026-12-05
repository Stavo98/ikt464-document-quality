# Do relevant sources help a model explain revision errors?

Qwen3 8B flagged all eight external errors both with and without relevant
sources. The difference was in the explanations. A second AI reviewer judged
that the model identified the right problem in eight cases with relevant
sources and zero without them.

Run this from the repository root with Python 3. It counts the saved scores
offline and needs no packages or model downloads.

```sh
python studies/external_sources/analyze.py
```

| Sources | External flags | External diagnoses | Internal flags | Internal diagnoses | False alarms |
| --- | ---: | ---: | ---: | ---: | ---: |
| None | 8/8 | 0/8 | 8/8 | 8/8 | 8/8 |
| Background | 7/8 | 1/8 | 8/8 | 8/8 | 5/8 |
| Relevant | 8/8 | 8/8 | 8/8 | 8/8 | 1/8 |

## How the pilot worked

The [24 cases](cases.json) use excerpts from two revisions of a NASA welding
standard. Added sentences introduced eight errors requiring outside evidence,
eight contradictions visible in the text, and eight clean controls. Each case
ran three times with the same review instruction. Only the [source material](source_packets.json)
changed. Both sets of excerpts came from [NASA-STD-5009B (2019)](https://standards.nasa.gov/sites/default/files/standards/NASA/C/0/Historical/nasa-std-5009b.pdf).

The [original protocol](protocol.json) counted a flag when the model reported
an error and quoted the required line. The [automatic scores](scores.csv)
include the model's explanations. The [secondary review](audit_scores.csv)
also required the explanation to identify the planted issue. Any error verdict
on a clean control counted as a false alarm.

The original measure showed no improvement over supplying no sources.
The secondary reviewer saw no condition labels, but its judgments still need
human validation. This small pilot used one model, one document family and
handpicked excerpts. It did not test how well a model finds its own sources.

## Try next

Choose one external error in `cases.json`. Compare its three explanations
in `scores.csv` with the reference reason before looking at the audit.
Record your own decisions in a copy of `audit_scores.csv`, then change the
review filename in `analyze.py` to see how the result changes.
