# Earlier QA pipeline

The original Python modules and batch scripts live here together. Run their commands from this directory so that `src`, `hypothesis_test` and relative paths resolve as before. Neither course analysis uses this code or its dependencies.

The original Re3-Sci corpus, PDFs and review comments are available in Git history. To restore them locally in PowerShell, run the following from `legacy/` with a full clone and an empty dataset destination.

```powershell
git -C .. archive --format=zip --output=legacy/inputs.zip 0ddd434c4ed7b4a70592a00c177c22d6e746d4cd -- dataset
Expand-Archive -LiteralPath inputs.zip -DestinationPath .
python -m src.inspect_data --dataset re3 --n 1
```

Generated samples and reviews stay under `data/`. The original tracked outputs are also available in commit `0ddd434`.
