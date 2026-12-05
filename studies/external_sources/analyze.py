"""Count flags, reviewed diagnoses and false alarms in the saved pilot."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read_scores(filename):
    with filename.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    scores = {(row["case_id"], row["condition"]): row for row in rows}
    if len(rows) != len(scores):
        raise ValueError(f"Duplicate case and condition in {filename}")
    return scores


def show_results(folder):
    case_bytes = (folder / "cases.json").read_bytes()
    protocol = json.loads((folder / "protocol.json").read_text(encoding="utf-8"))
    if folder == HERE and hashlib.sha256(case_bytes).hexdigest() != protocol["cases_sha256"]:
        raise SystemExit("Cases changed. Use --run with a new run folder or restore the original cases.")
    cases = json.loads(case_bytes)
    conditions = protocol["conditions"]
    expected = {(case["id"], condition) for case in cases for condition in conditions}
    scores = read_scores(folder / "scores.csv")
    reviews = read_scores(folder / "audit_scores.csv")
    count = len(expected)
    if folder != HERE:
        count = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))["requests"]
    if len(scores) != count or not scores.keys() <= expected or reviews.keys() != scores.keys():
        raise ValueError("Missing or unexpected cases in scores or reviews")
    if count < len(expected):
        print(f"Partial run ({count}/{len(expected)} requests). A dash means no observations.")

    layout = "{:<20}{:<16}{:<11}{:<16}{:<11}{}"
    print(layout.format("Sources", "External flags", "Diagnoses", "Internal flags", "Diagnoses", "False alarms"))
    for condition in conditions:
        groups = {"external": [], "internal": [], "clean": []}
        for case in cases:
            key = case["id"], condition
            if key not in scores:
                continue
            score, review = scores[key], reviews[key]
            if score["localized_detection"].lower() != review["raw_localized_flag"].lower():
                raise ValueError(f"Flag mismatch for {key}")
            gold = case["gold"]
            group = gold["type"] if gold["has_error"] else "clean"
            groups[group].append((score, review))

        counts = []
        for group in ("external", "internal"):
            rows = groups[group]
            if not rows:
                counts.extend(["-", "-"])
                continue
            flags = sum(s["localized_detection"].lower() == "true" for s, _ in rows)
            labels = [r["gold_matched_diagnosis"].strip().lower() for _, r in rows]
            if not set(labels) <= {"true", "false", ""}:
                raise ValueError("Review decisions must be True, False or blank")
            diagnoses = sum(label == "true" and s["localized_detection"].lower() == "true"
                            for label, (s, _) in zip(labels, rows))
            counts.append(f"{flags}/{len(rows)}")
            counts.append("pending" if "" in labels else f"{diagnoses}/{len(rows)}")
        alarms = sum(s["verdict"] == "error" for s, _ in groups["clean"])
        counts.append(f"{alarms}/{len(groups['clean'])}" if groups["clean"] else "-")
        print(layout.format(condition, *counts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=HERE, help="Folder containing a fresh run")
    show_results(parser.parse_args().run.resolve())
