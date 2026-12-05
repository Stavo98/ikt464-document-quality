# QA Agent · Student research

Pick one question and run its analysis from the repository root with Python 3.8 or newer. Both scripts read saved scores and print a table. They need no packages, API keys, GPU or network access.

### 1. Which model handled Bokmål documents better?

```sh
python studies/borealis/analyze.py
```

[Borealis vs. Gemma](studies/borealis/README.md) compares comprehension and meaning changes across 30 document families. Start here to study paired comparisons and confidence intervals.

### 2. Do supporting sources help a model identify errors?

```sh
python studies/external_sources/analyze.py
```

[External sources](studies/external_sources/README.md) compares three ways of presenting the same 24 revisions. Start here to see how the scoring rule changes the conclusion.

These scripts reproduce the analysis stage. The original model runs and reviewer calls are outside this checkout. Each study includes a small follow-up exercise. The [older QA pipeline](legacy/README.md) is optional.
