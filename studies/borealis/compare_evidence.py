"""Reproduce the Experiment 4 component scores and matched classification comparison."""

import csv
import json
from collections import defaultdict
from statistics import fmean

from analyze import compare
from experiment3 import HERE
from score_formats import decision


def table(name):
    with (HERE / "results" / name).open(encoding="utf-8", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r.get("task", "revision") == "revision"]
    keyed = {(r["case_id"], r["seed"], r["model"]): r for r in rows}
    if len(rows) != 540 or len(keyed) != len(rows):
        raise ValueError(f"Expected 540 distinct responses in {name}")
    return keyed


def main():
    docs = {d["id"]: d for d in map(json.loads, (HERE / "documents.jsonl").read_bytes().splitlines())}
    scores = table("evidence.csv")
    formats = table("response_formats.csv")
    limits = table("token_limit_pairs.csv")
    if scores.keys() != formats.keys() or scores.keys() != limits.keys():
        raise ValueError("Mismatched case, seed or model")
    families = defaultdict(lambda: defaultdict(list))
    for key, row in scores.items():
        old, limit = formats[key], limits[key]
        gold = old["gold"]
        values = {k: int(row[k]) for k in ("edit", "before", "after", "label_correct", "all_four")}
        if (row["gold"] != gold or row["document"] != old["document"]
                or row["prediction"] != decision(row["raw_text"], "evidence")
                or values["label_correct"] != (row["prediction"] == gold)
                or values["all_four"] != all(values[k] for k in ("edit", "before", "after", "label_correct"))):
            raise ValueError(f"Inconsistent scores for {key}")
        values.update(json512=float(limit["score_512"]), json1024=float(limit["score_1024"]),
                      extracted512=old["json_prediction"] == gold, label_only=old["label_prediction"] == gold,
                      explanation=old["explain_prediction"] == gold)
        for metric, value in values.items():
            families[metric][row["document"], row["model"]].append(value)
    print("Correct out of 270      Borealis   Gemma    B - G (pp)    97.5% interval")
    for metric, groups in families.items():
        pairs = [dict(source=d["source"], family_id=d["family_id"],
                      borealis=fmean(groups[cid, "borealis"]), gemma=fmean(groups[cid, "gemma"]))
                 for cid, d in docs.items()]
        b, g, lo, hi = compare(pairs, 10000, 20261111)
        print(f"{metric:22} {b*270:7.0f} {g*270:8.0f} {100*(b-g):+11.2f}     [{100*lo:+.2f}, {100*hi:+.2f}]")
    for model in ("borealis", "gemma"):
        print(model, "n, edit, before, after, label, all four")
        for group in ("changed", "paraphrase", "paragraph_reflow"):
            rows = [r for r in scores.values() if r["model"] == model and
                    ("changed" if r["gold"] == "meaning_changed" else r["revision_type"]) == group]
            print(group, len(rows), *(sum(int(r[k]) for r in rows)
                  for k in ("edit", "before", "after", "label_correct", "all_four")))


if __name__ == "__main__":
    main()
