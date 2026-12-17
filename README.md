# H3 and H4 experiments

## [H3 · Reference documents](studies/external_sources/README.md)

Qwen3-8B reviewed 24 revisions of a NASA welding standard. It flagged all eight errors that required outside evidence, with or without the relevant reference pages. An AI judge rated 8 of 8 explanations correct with those pages and 0 of 8 without them.

## [H4 · Norwegian document review](studies/borealis/README.md)

We compared Borealis 12B and Gemma 3 12B IT on 30 Norwegian Bokmål documents. In the original 512-token experiment, Gemma scored higher on comprehension (89% vs. 73%) and detecting changes in meaning (85% vs. 65%). [Follow-up experiments](studies/borealis/results/README.md) tested longer answers and different prompt formats.

## Check the results offline

Run these commands from the repository root with Python 3. They use the saved scores and require no model downloads or API keys.

```sh
python studies/external_sources/analyze.py
python studies/borealis/analyze.py
```

To generate new answers, follow the setup guide linked under each hypothesis. H3 uses Ollama. H4 requires two model checkpoints and a CUDA GPU. Both studies support `run.py --check` for offline input validation and save new runs in their own `runs/` directories.
