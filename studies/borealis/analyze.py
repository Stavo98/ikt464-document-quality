"""Compare paired document scores from the completed Bokmål study."""

import csv
import json
import random
from collections import defaultdict
from pathlib import Path
from statistics import fmean, quantiles

HERE = Path(__file__).resolve().parent


def compare(rows, samples, seed):
    # Keep each document's two model scores together when resampling.
    by_source = defaultdict(list)
    for row in sorted(rows, key=lambda r: (r["source"], r["family_id"])):
        by_source[row["source"]].append(float(row["borealis"]) - float(row["gemma"]))

    rng = random.Random(seed)
    draws = [
        sum(sum(rng.choice(group) for _ in group) for group in by_source.values()) / len(rows)
        for _ in range(samples)
    ]
    # A central 97.5% interval leaves 1/80 of the draws in each tail.
    cuts = quantiles(draws, n=80, method="inclusive")
    borealis = fmean(float(r["borealis"]) for r in rows)
    gemma = fmean(float(r["gemma"]) for r in rows)
    return borealis, gemma, cuts[0], cuts[-1]


def report(table, settings, families):
    with table.open(encoding="utf-8", newline="") as file:
        scores = list(csv.DictReader(file))

    print("Outcome           Borealis   Gemma    Difference    97.5% interval (percentage points)")
    for i, outcome in enumerate(("comprehension", "meaning_changes")):
        rows = [r for r in scores if r["endpoint"] == outcome]
        if table.name == "revisions.csv" and outcome == "comprehension":
            continue
        if len(rows) != len(families) or {r["family_id"] for r in rows} != families:
            raise ValueError(f"Expected one {outcome} score pair for each document family")
        if len(families) != settings["expected_main_documents"]:
            b, g = (fmean(float(r[m]) for r in rows) for m in ("borealis", "gemma"))
            print(f"{outcome:<17} {b:7.2%} {g:8.2%} {100*(b-g):9.2f} pp    subset only")
            continue
        b, g, low, high = compare(rows, settings["bootstrap_samples"], settings["bootstrap_seed"] + i)
        print(f"{outcome:<17} {b:7.2%} {g:8.2%} {100*(b-g):9.2f} pp    [{100*low:.2f}, {100*high:.2f}]")


if __name__ == "__main__":
    settings = json.loads((HERE / "config.json").read_text(encoding="utf-8"))["analysis"]
    with (HERE / "sources.csv").open(encoding="utf-8", newline="") as file:
        families = {row["family_id"] for row in csv.DictReader(file)}
    report(HERE / "paired_families.csv", settings, families)
