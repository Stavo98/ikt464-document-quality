"""Score Experiment 3 from local responses, or summarize the published paired CSV."""

import argparse
import csv
import json
import re
from collections import defaultdict
from pathlib import Path
from statistics import fmean

from analyze import compare
from experiment3 import FORMATS, HERE, digest, inputs

RESULT = HERE / "results" / "response_formats.csv"
BASELINE = HERE / "runs/2026-11-11-7d7023ece039722b/server/7d7023ece039722b/responses.jsonl"
LABEL = r"\b(?:meaning_changed|meaning_preserved|uncertain)\b"


def decision(text, mode):
    """Keep the decision separate from compliance with the requested layout."""
    if mode == "json":
        labels = re.findall(r'"label"\s*:\s*"(' + LABEL + r')"', text)
        return labels[0] if len(labels) == 1 else ""
    labels = set(re.findall(LABEL, text))
    return next(iter(labels)) if len(labels) == 1 else ""


def layout(record):
    lines = [s.strip() for s in record["raw_text"].splitlines() if s.strip()]
    expected = 1 if record["mode"] == "label" else 2
    return (not record["truncated"] and len(lines) == expected
            and bool(re.fullmatch(LABEL, lines[0])))


def build_table(folder, baseline):
    config, cases, prompts = inputs()
    cases = {c["id"]: c for c in cases if c["task"] == "revision"}
    manifest = json.loads((folder / "manifest.json").read_bytes())
    for name in ("models", "generation", "runtime", "sampling_seed"):
        if manifest[name] != config[name]:
            raise ValueError(f"Unexpected {name} settings")
    if manifest["backend"] != digest((HERE / "models.py").read_text(encoding="utf-8")):
        raise ValueError("Generation backend differs from the run")
    # The new backend stores settings once in the manifest, the original in every row.
    settings = {k: v for k, v in manifest["generation"].items() if k not in ("seeds", "context_tokens")}
    settings.update(typical_p=1.0, epsilon_cutoff=0.0, eta_cutoff=0.0,
                    no_repeat_ngram_size=0, num_beams=1)
    original = {}
    for line in baseline.read_bytes().splitlines():
        r = json.loads(line)
        if r["split"] == "main" and r["task"] == "revision":
            key = r["case_id"], r["seed"], r["model_id"]
            if key in original:
                raise ValueError(f"Duplicate original response {key}")
            original[key] = r
    expected = {(cid, s, m["id"]) for cid in cases for s in config["generation"]["seeds"]
                for m in config["models"]}
    if original.keys() != expected:
        raise ValueError("Original responses do not cover the expected case, seed and model pairs")
    rows = []
    for cid, seed, model in sorted(expected):
        old = original[cid, seed, model]
        case = cases[cid]
        gold = case["reference_label"]
        row = dict(case_id=cid, document=case["document_id"], revision_type=case["revision_type"],
                   seed=seed, model=model, gold=gold, json_prediction=decision(old["raw_text"], "json"),
                   json_tokens=old["output_tokens"], json_error=old["error"] or "",
                   json_score=int(not old["error"] and old["parsed"]["label"] == gold))
        for mode in FORMATS:
            path = folder / f"{model}-{cid}-{seed}-{mode}.json"
            r = json.loads(path.read_bytes())
            key = r["case_id"], r["seed"], r["model_id"], r["mode"]
            if (key != (cid, seed, model, mode) or r["prompt_hash"] != digest(prompts[cid, mode])
                    or settings != old["generation_kwargs"]
                    or r["input_tokens"] + settings["max_new_tokens"] > manifest["generation"]["context_tokens"]):
                raise ValueError(f"Mismatched job {path}")
            row[mode + "_prediction"] = decision(r["raw_text"], mode)
            row[mode + "_tokens"] = r["output_tokens"]
            row[mode + "_truncated"] = int(r["truncated"])
            row[mode + "_layout"] = int(layout(r))
            if mode == "explain":
                row["explanation"] = r["raw_text"].strip().partition("\n")[2].strip()
        rows.append(row)
    return rows


def summarize(rows):
    if len(rows) != 540 or len({(r["case_id"], r["model"], r["seed"]) for r in rows}) != 540:
        raise ValueError("Expected 540 matched observations")
    families = defaultdict(lambda: defaultdict(list))
    for model in ("borealis", "gemma"):
        group = [r for r in rows if r["model"] == model]
        print(model, "original end-to-end", sum(int(r["json_score"]) for r in group), "/", len(group))
        for mode in ("json", "label", "explain"):
            labels = [r[mode + "_prediction"] for r in group]
            correct = [label == r["gold"] for r, label in zip(group, labels)]
            for r, score in zip(group, correct):
                families[r["document"]][model, mode].append(score)
            print(mode, sum(correct), "/", len(group), "correct,", labels.count(""), "missing/conflicting,",
                  labels.count("uncertain"), "uncertain,",
                  round(fmean(int(r[mode + "_tokens"]) for r in group), 1), "mean tokens")
            if mode != "json":
                print("  layout matches", sum(int(r[mode + "_layout"]) for r in group),
                      "truncations", sum(int(r[mode + "_truncated"]) for r in group))
    docs = {d["id"]: d for d in map(json.loads, (HERE / "documents.jsonl").read_bytes().splitlines())}
    if families.keys() != docs.keys():
        raise ValueError("Unexpected document coverage")
    for mode in ("json", "label", "explain"):
        pairs = [dict(source=docs[d]["source"], family_id=docs[d]["family_id"],
                      borealis=fmean(scores["borealis", mode]), gemma=fmean(scores["gemma", mode]))
                 for d, scores in families.items()]
        b, g, lo, hi = compare(pairs, 10000, 20261111)
        print(f"{mode} Borealis - Gemma: {100*(b-g):+.2f} pp [{100*lo:+.2f}, {100*hi:+.2f}]")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, help="Folder of new JSON responses to score")
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--csv", type=Path, default=RESULT)
    args = parser.parse_args()
    if args.run:
        table = build_table(args.run, args.baseline)
        with args.csv.open("x", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(table[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(table)
    with args.csv.open(encoding="utf-8", newline="") as f:
        summarize(list(csv.DictReader(f)))
