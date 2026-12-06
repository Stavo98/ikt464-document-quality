"""Prepare masked Experiment 4 reviews, then join independent ratings to the answers."""

import argparse
import csv
import json
import random
import re
from pathlib import Path

from experiment3 import HERE, digest
from experiment4 import inputs
from score_formats import decision


def read(path):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError(f"Duplicate JSON key in {path}")
        return obj

    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def responses(folder):
    config, cases, prompts = inputs()
    cases = {c["id"]: c for c in cases if c["task"] == "revision"}
    manifest = read(folder / "manifest.json")
    hashes = {f"{cid}/evidence": digest(prompts[cid, "evidence"]) for cid in cases}
    for field in ("models", "generation", "runtime", "sampling_seed"):
        if manifest[field] != config[field]:
            raise ValueError(f"Unexpected {field} settings")
    if manifest["backend"] != digest((HERE / "models.py").read_text(encoding="utf-8")):
        raise ValueError("Generation backend differs from this run")
    if manifest["prompt_hashes"] != hashes:
        raise ValueError("Prompt hashes differ from the experiment inputs")
    generation = config["generation"]
    max_input = generation["context_tokens"] - generation["max_new_tokens"]
    expected = {(cid, seed, m["id"]) for cid in cases for seed in generation["seeds"]
                for m in config["models"]}
    records = []
    for path in sorted(folder.glob("*.json")):
        if path.name == "manifest.json":
            continue
        if not path.name.endswith("-evidence.json"):
            if re.match(r"(borealis|gemma)-", path.name):
                raise ValueError(f"Unexpected response mode in {path}")
            continue
        r = read(path)
        cid, seed, model = key = (r["case_id"], r["seed"], r["model_id"])
        if (key not in expected or r["mode"] != "evidence"
                or path.name != f"{model}-{cid}-{seed}-evidence.json"
                or r["prompt_hash"] != hashes[f"{cid}/evidence"]):
            raise ValueError(f"Unexpected or mismatched response {path}")
        if (not isinstance(r["raw_text"], str) or type(r["truncated"]) is not bool
                or type(r["input_tokens"]) is not int or type(r["output_tokens"]) is not int
                or not 0 <= r["output_tokens"] <= generation["max_new_tokens"]
                or not 0 < r["input_tokens"] <= max_input):
            raise ValueError(f"Invalid text or token metadata in {path}")
        expected.remove(key)
        records.append(r)
    if expected:
        raise ValueError(f"Missing {len(expected)} answers, including {min(expected)}")
    random.Random(20261206).shuffle(records)
    return cases, {f"E{i:03}": r for i, r in enumerate(records, 1)}


def packets(cases, records):
    docs = {d["id"]: d["text"] for d in map(json.loads, (HERE / "documents.jsonl").read_bytes().splitlines())}
    groups = {}
    for cid, c in cases.items():
        a, b = docs[c["document_id"]], c["modified_text"]
        # Keep whitespace visible and include every difference, even in multi-edit cases.
        start = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        end = 0
        while end < min(len(a), len(b)) - start and a[-end - 1] == b[-end - 1]:
            end += 1

        def context(s):
            return s[max(0, start - 160):len(s) - end + 160]

        groups[cid] = dict(case_id=cid, revision_type=c["revision_type"], before=context(a),
                           after=context(b), reference=c["reference_answer"], gold=c["reference_label"],
                           answers={})
    for review_id, r in records.items():
        groups[r["case_id"]]["answers"][review_id] = r["raw_text"]
    return list(groups.values())


def score(cases, records, ratings):
    if not isinstance(ratings, dict) or ratings.keys() != records.keys():
        raise ValueError("Ratings must cover every anonymous ID exactly once")
    rows = []
    for review_id, r in records.items():
        rating = ratings[review_id]
        if (not isinstance(rating, list) or len(rating) != 4
                or any(type(v) is not int or v not in (0, 1) for v in rating[:3])
                or not isinstance(rating[3], str) or not rating[3].strip()):
            raise ValueError(f"{review_id} needs [edit, before, after, reason] with three binary scores")
        edit, before, after, reason = rating
        c = cases[r["case_id"]]
        # Use the same unambiguous label rule as Experiment 3, regardless of layout.
        label = decision(r["raw_text"], "evidence")
        correct = int(label == c["reference_label"])
        rows.append(dict(case_id=c["id"], document=c["document_id"], revision_type=c["revision_type"],
                         model=r["model_id"], seed=r["seed"], review_id=review_id,
                         input_tokens=r["input_tokens"], output_tokens=r["output_tokens"],
                         truncated=int(r["truncated"]), gold=c["reference_label"], prediction=label,
                         label_correct=correct, edit=edit, before=before, after=after,
                         all_four=correct * edit * before * after, reason=reason, raw_text=r["raw_text"]))
    return sorted(rows, key=lambda row: (row["case_id"], row["seed"], row["model"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--prepare", type=Path, help="Write anonymous review packets to a new JSON file")
    action.add_argument("--ratings", type=Path, help="JSON mapping ID to [edit, before, after, reason]")
    parser.add_argument("--output", type=Path, help="New CSV path for scored responses")
    args = parser.parse_args()
    if bool(args.ratings) != bool(args.output):
        parser.error("Use --ratings and --output together")
    cases, records = responses(args.run)
    if args.prepare:
        with args.prepare.open("x", encoding="utf-8") as f:
            json.dump(packets(cases, records), f, ensure_ascii=False, indent=2)
    else:
        rows = score(cases, records, read(args.ratings))
        with args.output.open("x", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    print(f"Verified {len(records)} responses across {len(cases)} cases")


if __name__ == "__main__":
    main()
