# QA Agent

The original project uses `src/`, `dataset/` and `hypothesis_test/`. The two course experiments are self-contained under `studies/`. Run commands from the repository root.

| Study | Check inputs offline | Run with models |
| --- | --- | --- |
| [Borealis vs. Gemma](studies/borealis/README.md) | `python studies/borealis/run.py --check` | `python studies/borealis/run.py` |
| [External sources](studies/external_sources/README.md) | `python studies/external_sources/run.py --check` | `python studies/external_sources/run.py` |

Start with the offline checks. Each study's README covers setup and a small trial. Borealis uses two 12B checkpoints and offers optional paid grading. External sources uses local Ollama and a review sheet.

To inspect the saved results without downloading anything, run the corresponding `analyze.py` instead of `run.py`. Fresh outputs stay in each study's ignored `runs/` folder.
