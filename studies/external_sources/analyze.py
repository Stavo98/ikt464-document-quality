"""Count flags, reviewed diagnoses and false alarms in the saved pilot."""

import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read_scores(filename, expected):
    with (HERE / filename).open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    scores = {(row["case_id"], row["condition"]): row for row in rows}
    if scores.keys() != expected or len(rows) != len(expected):
        raise ValueError(f"{filename} needs one row per case and condition")
    return scores


def main():
    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
    conditions = json.loads((HERE / "protocol.json").read_text(encoding="utf-8"))["conditions"]
    expected = {(case["id"], condition) for case in cases for condition in conditions}
    scores = read_scores("scores.csv", expected)
    reviews = read_scores("audit_scores.csv", expected)

    layout = "{:<20}{:<16}{:<11}{:<16}{:<11}{}"
    print(layout.format("Sources", "External flags", "Diagnoses", "Internal flags", "Diagnoses", "False alarms"))
    for condition in conditions:
        groups = {"external": [], "internal": [], "clean": []}
        for case in cases:
            key = case["id"], condition
            score, review = scores[key], reviews[key]
            if score["localized_detection"] != review["raw_localized_flag"]:
                raise ValueError(f"Flag mismatch for {key}")
            gold = case["gold"]
            group = gold["type"] if gold["has_error"] else "clean"
            groups[group].append((score, review))

        counts = []
        for group in ("external", "internal"):
            rows = groups[group]
            flags = sum(s["localized_detection"] == "True" for s, _ in rows)
            diagnoses = sum(r["gold_matched_diagnosis"] == "True" for _, r in rows)
            counts.extend([f"{flags}/{len(rows)}", f"{diagnoses}/{len(rows)}"])
        alarms = sum(s["verdict"] == "error" for s, _ in groups["clean"])
        counts.append(f"{alarms}/{len(groups['clean'])}")
        print(layout.format(condition, *counts))


if __name__ == "__main__":
    main()
