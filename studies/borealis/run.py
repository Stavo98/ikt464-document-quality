"""Run the main Bokmål comparison. Paid comprehension grading requires --judge."""

import argparse
import csv
import hashlib
import json
import os
import random
import re
from collections import defaultdict
from pathlib import Path
from statistics import fmean

import analyze
import judge
import models
from prompt import build_prompt, parse_candidate_details

HERE = Path(__file__).resolve().parent
PAIR = ("borealis", "gemma")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def inputs(limit):
    def records(name):
        return [json.loads(line) for line in (HERE / name).read_text(encoding="utf-8").splitlines() if line]

    config = read(HERE / "config.json")
    documents = records("documents.jsonl")
    docs = {d["id"]: d for d in documents[:limit]}
    cases = [c for c in records("cases.jsonl") if c["document_id"] in docs]
    if not docs or len({c["id"] for c in cases}) != len(cases):
        raise ValueError("Check document and case IDs")
    for name in [c["id"] for c in cases] + [m["id"] for m in config["models"]]:
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
            raise ValueError(f"Invalid ID: {name}")
    if sorted(m["id"] for m in config["models"]) != list(PAIR):
        raise ValueError("Keep the model IDs borealis and gemma")
    seeds = config["generation"]["seeds"]
    if not seeds or not all(type(s) is int for s in seeds) or len(set(seeds)) != len(seeds):
        raise ValueError("Use distinct integer seeds")
    for doc in docs.values():
        tasks = sorted(c["task"] for c in cases if c["document_id"] == doc["id"])
        if tasks != ["fact", "inference", "revision", "revision", "revision", "unanswerable"]:
            raise ValueError(f"Expected six tasks for {doc['id']}")
    for case in cases:
        build_prompt(case, docs[case["document_id"]])
    return config, docs, cases


def generate(folder, config, docs, cases):
    seeds = config["generation"]["seeds"]
    answers = {}
    for number in sorted({c["round"] for c in cases}):
        jobs = [(c, seed) for c in cases if c["round"] == number for seed in seeds]
        random.Random(config["sampling_seed"] + number).shuffle(jobs)
        order = config["models"]
        for model in reversed(order) if number == 2 else order:
            name = model["id"]
            backend = None
            try:
                for case, seed in jobs:
                    key = (name, case["id"], seed)
                    path = folder / f"{name}-{case['id']}-{seed}.json"
                    if not path.exists():
                        if backend is None:
                            backend = models.load(model, config)
                        prompt = build_prompt(case, docs[case["document_id"]])
                        result = backend.generate(prompt, seed)
                        result.update(parse_candidate_details(result["raw_text"], case["task"]))
                        if result["truncated"]:
                            result["error"] = "output_token_limit"
                        save(path, result)
                        print("Generated", *key, flush=True)
                    answers[key] = read(path)
            finally:
                if backend is not None:
                    backend.close()
    return answers


def grade_pair(folder, config, case, doc, seed, pair, costs):
    grades = [[], []]
    for first in (0, 1):
        path = folder / f"grade-{case['id']}-{seed}-{first}.json"
        if not path.exists():
            args = (config, case, doc, pair[first], pair[1-first])
            reserve = judge.reserve_cost(config, judge.payload_for(*args))
            if sum(costs.values()) + reserve > config["judge"]["max_budget_usd"]:
                raise RuntimeError("Estimated judging budget reached")
            # An interrupted request may still be billed. Keep its reservation.
            pending = path.with_suffix(".pending")
            with pending.open("x", encoding="utf-8") as file:
                json.dump({"_cost": reserve}, file)
            result = judge.grade(*args)
            save(path, result)
            costs[path] = result["_cost"]
            pending.unlink()
            print("Graded", path.stem, flush=True)
        result = read(path)
        for index, letter in ((first, "a"), (1-first, "b")):
            grade = result[letter]
            grades[index].append(grade["correct"] and grade["supported"])
    return [fmean(g) for g in grades]


def score(folder, config, docs, cases, answers, paid):
    groups = defaultdict(list)
    costs = {}
    if paid:
        for path in folder.glob("grade-*.pending"):
            if not path.with_suffix(".json").exists():
                raise RuntimeError(f"Unconfirmed API call. Check billing before removing {path} to retry.")
        costs = {p: read(p)["_cost"] for p in folder.glob("grade-*.json")}
    for case in cases:
        doc = docs[case["document_id"]]
        revision = case["task"] == "revision"
        if not revision and not paid:
            continue
        endpoint = "meaning_changes" if revision else "comprehension"
        for seed in config["generation"]["seeds"]:
            pair = [answers[m, case["id"], seed] for m in PAIR]
            if revision:
                scores = [float(not a["error"] and a["parsed"]["label"] == case["reference_label"])
                          for a in pair]
            else:
                scores = grade_pair(folder, config, case, doc, seed, pair, costs)
                scores = [0.0 if a["error"] else s for a, s in zip(pair, scores)]
            groups[endpoint, doc["family_id"], doc["source"]].append(scores)

    table = folder / ("paired_families.csv" if paid else "revisions.csv")
    with table.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["endpoint", "family_id", "source", *PAIR, "difference", "paired_case_seeds"])
        for key, pairs in sorted(groups.items()):
            b, g = map(fmean, zip(*pairs))
            writer.writerow([*key, b, g, b-g, len(pairs)])
    analyze.report(table, config["analysis"], {d["family_id"] for d in docs.values()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Build prompts offline only")
    parser.add_argument("--limit", type=int, help="Use the first N document families")
    parser.add_argument("--judge", action="store_true", help="Pay for paired OpenAI comprehension grading")
    parser.add_argument("--name", default="main", help="New name for an independent repetition")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", args.name) or (args.limit is not None and args.limit < 1):
        parser.error("Use a simple run name and a positive limit")
    config, docs, cases = inputs(args.limit)
    count = len(cases) * len(config["generation"]["seeds"]) * 2
    print(f"{len(docs)} families, {len(cases)} cases, {count} responses. Paid judging: {args.judge and not args.check}")
    if args.check:
        return
    if args.judge and not os.environ.get("OPENAI_API_KEY"):
        parser.error("Set OPENAI_API_KEY for paid judging or omit --judge")
    identity = hashlib.sha256(json.dumps([config, docs, cases], sort_keys=True).encode())
    for name in ("run.py", "prompt.py", "models.py", "judge.py"):
        identity.update((HERE / name).read_bytes())
    folder = HERE / "runs" / f"{args.name}-{identity.hexdigest()[:12]}"
    folder.mkdir(parents=True, exist_ok=True)
    print("Saving to", folder, flush=True)
    if not (folder / "config.json").exists():
        save(folder / "config.json", config)
        save(folder / "inputs.json", {"documents": docs, "cases": cases})
    answers = generate(folder, config, docs, cases)
    score(folder, config, docs, cases, answers, args.judge)


if __name__ == "__main__":
    main()
