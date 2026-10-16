"""Throwaway: count labels, comment statuses and checks per run, and score
comment statuses against hypothesis_test/answer_keys.json.

Usage:
  .venv/bin/python hypothesis_test/tally.py                 newest finished run folder, full detail
  .venv/bin/python hypothesis_test/tally.py DIR             one folder, full detail
  .venv/bin/python hypothesis_test/tally.py DIR DIR ...     compare folders (e.g. one per model)
  .venv/bin/python hypothesis_test/tally.py --all           compare every finished folder

Reads the *_pdf_review.md files written by run_all.sh. Relies on the fixed
layout from review_render.py ("### Change N — label", "- **Status:** ...").
Prints Markdown tables and saves them to tally.md (in the folder, or in
hypothesis_test/runs/ when comparing).
"""

import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
RUNS = HERE / "runs"
KEYS = json.loads((HERE / "answer_keys.json").read_text(encoding="utf-8"))

CHANGE = re.compile(r"^### Change (\d+) — (.+)$", re.M)
COMMENT = re.compile(r"^\d+\. \*\*.+?:\*\* .*\n   - \*\*Status:\*\* (.+)$", re.M)
MODEL = re.compile(r"^- \*\*Judge model:\*\* (.+)$", re.M)
# a failed check: "**Check:** ..." (older reports also used a ⚠ marker)
CHECK = re.compile(r"\*\*Check:\*\*\s*(.+)|^- ⚠ (?!\*\*Check)(.+)$", re.M)

# Each check line is a deterministic rule in review_render.py that failed.
CHECK_KINDS = [
    ("no evidence", r"no evidence quote"),
    ("quote not found", r"quote not found"),
    ("quote unchanged", r"also appears in BEFORE"),
    ("bad reference", r"does not exist"),
    ("bad label/verdict", r"label must be|invalid label|invalid verdict|means (keep|revert|edit), not"),
    ("bad status", r"invalid status"),
    ("not reviewed", r"did not review|not reviewed"),
    ("revert mismatch", r"^mentions change"),
    ("invalid JSON", r"valid JSON"),
    ("repaired JSON", r"malformed and had to be repaired"),
]
POSITIVE = ("fixed", "partially implemented", "made worse")


def check_kind(text: str) -> str:
    return next((name for name, pat in CHECK_KINDS if re.search(pat, text)), "other")


def read_folder(root: Path) -> dict:
    rows = {}
    for review in sorted(root.glob("*/*_pdf_review.md")):
        text = review.read_text(encoding="utf-8")
        run = review.parent.name  # e.g. audi_comments
        doc, _, variant = run.rpartition("_")
        checks = Counter()
        for a, b in CHECK.findall(text):
            for part in (a or b).split("; "):  # one line can hold several problems
                checks[check_kind(part)] += 1
        m = MODEL.search(text)
        rows[run] = {
            "doc": doc,
            "variant": variant,
            "model": m.group(1).strip() if m else "Qwen/Qwen2.5-7B-Instruct (assumed)",
            "labels": {int(n): lab.strip() for n, lab in CHANGE.findall(text)},
            "statuses": [s.strip() for s in COMMENT.findall(text)],  # in comment order C1, C2, ...
            "checks": checks,
        }
    return rows


def score(rows: dict) -> dict:
    """Comment status accuracy against the answer keys (comments variant only)."""
    total = correct = over = under = 0
    per_doc = {}
    for r in rows.values():
        key = KEYS.get(r["doc"])
        if r["variant"] != "comments" or not key:
            continue
        d_total = d_correct = 0
        for i, status in enumerate(r["statuses"], start=1):
            accepted = key.get(f"C{i}")
            if not accepted:
                continue
            d_total += 1
            if status in accepted:
                d_correct += 1
            elif status in POSITIVE and not any(a in POSITIVE for a in accepted):
                over += 1   # claimed a change that did not happen
            elif status not in POSITIVE and any(a in POSITIVE for a in accepted):
                under += 1  # missed a change that did happen
        per_doc[r["doc"]] = (d_correct, d_total)
        total += d_total
        correct += d_correct
    return {"correct": correct, "total": total, "over": over, "under": under, "per_doc": per_doc}


def table(headers: list[str], body: list[list]) -> str:
    cells = [headers] + [[str(c) for c in r] for r in body]
    widths = [max(len(r[i]) for r in cells) for i in range(len(headers))]
    fmt = lambda r: "| " + " | ".join(c.ljust(w) for c, w in zip(r, widths)) + " |"
    return "\n".join([fmt(cells[0]), "|" + "|".join("-" * (w + 2) for w in widths) + "|"] + [fmt(r) for r in cells[1:]])


def pct(n: int, total: int) -> str:
    return f"{n}/{total} ({100 * n / total:.0f}%)" if total else "—"


def label_share(rows: dict, variant: str) -> tuple[Counter, int]:
    c = Counter(lab for r in rows.values() if r["variant"] == variant for lab in r["labels"].values())
    return c, sum(c.values())


def detail(root: Path, rows: dict) -> str:
    out = [f"# Tally of {root.name}", "", f"Judge model: {next(iter(rows.values()))['model']}", ""]

    out += ["## Change labels per run", ""]
    body = []
    for run, r in rows.items():
        c = Counter(r["labels"].values())
        n = sum(c.values())
        body.append([run, n, c["keep"], c["revert"], c["edit"], n - c["keep"] - c["revert"] - c["edit"],
                     sum(r["checks"].values())])
    out += [table(["run", "changes", "keep", "revert", "edit", "other", "checks"], body), ""]

    out += ["## Labels per variant", ""]
    body = []
    for variant in ("comments", "nocomments"):
        c, n = label_share(rows, variant)
        if n:
            body.append([variant, n, pct(c["keep"], n), pct(c["revert"], n), pct(c["edit"], n)])
    out += [table(["variant", "changes", "keep", "revert", "edit"], body), ""]

    out += ["## Changes labelled differently with and without comments", ""]
    body = []
    for doc in sorted({r["doc"] for r in rows.values()}):
        a, b = rows.get(f"{doc}_comments"), rows.get(f"{doc}_nocomments")
        if a and b:
            for n in sorted(set(a["labels"]) | set(b["labels"])):
                la, lb = a["labels"].get(n, "—"), b["labels"].get(n, "—")
                if la != lb:
                    body.append([doc, n, la, lb])
    out += [table(["document", "change", "comments", "nocomments"], body) if body else "_None._", ""]

    s = score(rows)
    out += ["## Comment statuses vs answer key", ""]
    body = []
    for run, r in rows.items():
        key = KEYS.get(r["doc"])
        if r["variant"] != "comments" or not key:
            continue
        marks = []
        for i, status in enumerate(r["statuses"], start=1):
            accepted = key.get(f"C{i}")
            marks.append(f"C{i}: {status}" + ("" if not accepted else (" ✓" if status in accepted else f" ✗ (expected {' / '.join(accepted)})")))
        c, t = s["per_doc"].get(r["doc"], (0, 0))
        body.append([run, pct(c, t), "; ".join(marks)])
    out += [table(["run", "correct", "statuses"], body) if body else "_No comment runs._", ""]
    if s["total"]:
        out += [f"Overall: {pct(s['correct'], s['total'])} correct, {s['over']} over-claimed "
                f"(said changed, was not), {s['under']} under-claimed (said not changed, was).", ""]

    kinds = [k for k, _ in CHECK_KINDS] + ["other"]
    used = [k for k in kinds if any(r["checks"][k] for r in rows.values())]
    out += ["## Checks by kind", ""]
    out += [table(["run"] + used, [[run] + [r["checks"][k] for k in used] for run, r in rows.items()]), ""] if used \
        else ["_No checks fired._", ""]
    return "\n".join(out)


def compare(folders: list[tuple[Path, dict]]) -> str:
    out = ["# Model comparison", ""]
    body = []
    for root, rows in folders:
        s = score(rows)
        kc, kn = label_share(rows, "comments")
        nc, nn = label_share(rows, "nocomments")
        body.append([
            next(iter(rows.values()))["model"].split("/")[-1],
            pct(s["correct"], s["total"]),
            s["over"],
            s["under"],
            pct(kc["keep"], kn),
            pct(nc["keep"], nn),
            sum(sum(r["checks"].values()) for r in rows.values()),
            root.name,
        ])
    out += [table(["judge model", "status accuracy", "over-claims", "under-claims",
                   "keep (comments)", "keep (no comments)", "checks", "folder"], body), ""]
    out += ["- **status accuracy**: comment statuses that match answer_keys.json (comments variant).",
            "- **over-claims**: said fixed/partially/made worse when nothing changed.",
            "- **under-claims**: said ignored when the comment was in fact handled.",
            "- **keep (comments)** vs **keep (no comments)**: share of changes accepted with and without "
            "reviewer comments - the hypothesis.",
            "- **checks**: failed deterministic checks across all runs (claims the diff does not support).", ""]

    docs = sorted({r["doc"] for _, rows in folders for r in rows.values() if r["doc"] in KEYS})
    if docs:
        out += ["## Status accuracy per document", ""]
        body = []
        for root, rows in folders:
            per = score(rows)["per_doc"]
            body.append([next(iter(rows.values()))["model"].split("/")[-1]] + [pct(*per[d]) if d in per else "—" for d in docs])
        out += [table(["judge model"] + docs, body), ""]
    return "\n".join(out)


def finished_folders() -> list[Path]:
    return sorted(p for p in RUNS.iterdir() if p.is_dir() and any(p.glob("*/*_pdf_review.md")))


args = sys.argv[1:]
if args == ["--all"]:
    dirs = finished_folders()
elif args:
    dirs = [Path(a) for a in args]
else:
    dirs = finished_folders()[-1:]
folders = [(d, rows) for d in dirs if (rows := read_folder(d))]
if not folders:
    sys.exit("no finished *_pdf_review.md files found")

if len(folders) == 1:
    report, dest = detail(*folders[0]), folders[0][0] / "tally.md"
else:
    report, dest = compare(folders), RUNS / "tally.md"
print(report)
dest.write_text(report + "\n", encoding="utf-8")
print(f"\nsaved {dest}")
