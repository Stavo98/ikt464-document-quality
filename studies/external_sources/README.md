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

## Run the pilot again

Check the input hashes and build the 72 requests offline first.

```sh
python studies/external_sources/run.py --check
```

For fresh answers, start Ollama locally. Download Qwen3 8B once, then try
one request before running the full study.

```sh
ollama pull qwen3:8b
python studies/external_sources/run.py --limit 1
python studies/external_sources/run.py
```

The runner uses `http://127.0.0.1:11434` by default. For the original pilot's
port, add `--endpoint http://127.0.0.1:11435`. Each invocation creates its
own ignored folder under `studies/external_sources/runs/`. The limit counts
requests in the original shuffled order, so a small run can omit conditions.
Use the full run for comparisons.

To test a new example, copy a case in `cases.json`, give it a unique ID and
update the text and reference answer. You can also edit `source_packets.json`.
The runner warns when the hashes change and saves a snapshot of your inputs
and their actual hashes with each run. Use `--run` below to analyze that
snapshot. Restore the original inputs before analyzing the published scores.

## Review fresh explanations

Open the new run's `audit_scores.csv`. For each blank
`gold_matched_diagnosis`, compare the explanation with the reference reason.
Enter `True` if it identifies the planted issue, otherwise `False`. Leave the
pre-filled values alone. Only localized flags on cases with planted errors
qualify. The table shows pending decisions until you finish each group.
The template includes condition names, so hide that column before reviewing
if you want to avoid seeing them.

Replace `RUN_ID` with the folder name printed by the runner.

```sh
python studies/external_sources/analyze.py --run studies/external_sources/runs/RUN_ID
```

For a follow-up, ask two students to review separate copies of the same
run, then compare which explanations they disagreed on.
