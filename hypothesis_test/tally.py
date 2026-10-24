"""Throwaway: count labels, comment statuses and checks per run, and score
comment statuses against an answer key: answer_key.json inside the run folder
(written by run_judge --hypothesis for Re3) or hypothesis_test/answer_keys.json.

Usage:
  .venv/bin/python hypothesis_test/tally.py                 newest finished run folder, full detail
  .venv/bin/python hypothesis_test/tally.py DIR             one folder, full detail
  .venv/bin/python hypothesis_test/tally.py DIR DIR ...     compare folders (e.g. one per model)
  .venv/bin/python hypothesis_test/tally.py --all           compare every finished folder
  add --max-rows N to cut long tables after N rows (default: show all rows)

Reads the *_review.md files written by run_all.sh / run_judge. Relies on the fixed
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
# one review comment: "1. **Reviewer 1:** text" followed by "   - **Field:** value" lines
ITEM = re.compile(r"^\d+\. \*\*.+?:\*\* .*\n((?:   - .*(?:\n|$))*)", re.M)
FIELD = re.compile(r"^   - \*\*(Status|Where|Suggested changes):\*\* (.+)$", re.M)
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
REVIEW_GLOB = "*/*_review.md"  # *_pdf_review.md (run_pdf) and *_review.md (run_judge)
MAX_ROWS = 0                   # 0 = show all rows; set with --max-rows N


def positive(status: str) -> bool:
    """Handled: fixed / partially / made worse, or covered by another comment's change."""
    return status in POSITIVE or status.startswith("covered by")


def is_correct(status: str, accepted: list[str]) -> bool:
    return status in accepted or (status.startswith("covered by") and any(a in POSITIVE for a in accepted))


def check_kind(text: str) -> str:
    return next((name for name, pat in CHECK_KINDS if re.search(pat, text)), "other")


def read_folder(root: Path) -> dict:
    local = root / "answer_key.json"
    keys = {**KEYS, **(json.loads(local.read_text(encoding="utf-8")) if local.exists() else {})}
    link_file = root / "gold_links.json"
    links = json.loads(link_file.read_text(encoding="utf-8")) if link_file.exists() else {}
    rows = {}
    for review in sorted(root.glob(REVIEW_GLOB)):
        text = review.read_text(encoding="utf-8")
        run = review.parent.name  # e.g. audi_comments
        doc, _, variant = run.rpartition("_")
        checks = Counter()
        for a, b in CHECK.findall(text):
            for part in (a or b).split("; "):  # one line can hold several problems
                checks[check_kind(part)] += 1
        m = MODEL.search(text)
        items = []  # per comment, in order C1, C2, ...
        for body in ITEM.findall(text):
            f = dict(FIELD.findall(body))
            where = re.search(r"change (\d+)", f.get("Where", ""))
            items.append({
                "status": f.get("Status", "").strip(),
                "change": int(where.group(1)) if where else None,
                "suggested": [int(x) for x in re.findall(r"\[(\d+)\]", f.get("Suggested changes", ""))],
            })
        rows[run] = {
            "doc": doc,
            "variant": variant,
            "model": m.group(1).strip() if m else "Qwen/Qwen2.5-7B-Instruct (assumed)",
            "labels": {int(n): lab.strip() for n, lab in CHANGE.findall(text)},
            "statuses": [it["status"] for it in items],  # in comment order C1, C2, ...
            "items": items,
            "links": links.get(doc),
            "checks": checks,
            "key": keys.get(doc),
        }
    return rows


def score(rows: dict) -> dict:
    """Comment status accuracy against the answer keys (comments variant only)."""
    total = correct = over = under = 0
    per_doc = {}
    for r in rows.values():
        key = r["key"]
        if r["variant"] != "comments" or not key:
            continue
        d_total = d_correct = 0
        for i, status in enumerate(r["statuses"], start=1):
            accepted = key.get(f"C{i}")
            if not accepted:
                continue
            d_total += 1
            if is_correct(status, accepted):
                d_correct += 1
            elif positive(status) and not any(a in POSITIVE for a in accepted):
                over += 1   # claimed a change that did not happen
            elif not positive(status) and any(a in POSITIVE for a in accepted):
                under += 1  # missed a change that did happen
        per_doc[r["doc"]] = (d_correct, d_total)
        total += d_total
        correct += d_correct
    return {"correct": correct, "total": total, "over": over, "under": under, "per_doc": per_doc,
            **finding(rows)}


def finding(rows: dict) -> dict:
    """Did the model find the change that addresses each comment? Only for comments
    with gold links (Re3): addressed requests whose annotated edits are in the diff."""
    gold_n = found = claimed = claimed_right = suggested_n = suggested_hit = 0
    for r in rows.values():
        if r["variant"] != "comments" or not r.get("links"):
            continue
        for i, it in enumerate(r["items"], start=1):
            gold = set(r["links"].get(f"C{i}") or [])
            handled = positive(it["status"])
            if handled and it["change"] is not None:
                claimed += 1
                claimed_right += it["change"] in gold
            if not gold:
                continue
            gold_n += 1
            found += handled and it["change"] in gold
            if it["suggested"]:
                suggested_n += 1
                suggested_hit += bool(gold & set(it["suggested"]))
    return {"gold_n": gold_n, "found": found, "claimed": claimed, "claimed_right": claimed_right,
            "suggested_n": suggested_n, "suggested_hit": suggested_hit}


def table(headers: list[str], body: list[list]) -> str:
    extra = len(body) - MAX_ROWS
    if MAX_ROWS and extra > 0:
        body = body[:MAX_ROWS] + [[f"… {extra} more rows"] + [""] * (len(headers) - 1)]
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
        key = r["key"]
        if r["variant"] != "comments" or not key:
            continue
        marks = []
        many = len(r["statuses"]) > 10  # long lists: only show the mistakes
        for i, status in enumerate(r["statuses"], start=1):
            accepted = key.get(f"C{i}")
            right = bool(accepted) and is_correct(status, accepted)
            if many and (right or not accepted):
                continue
            marks.append(f"C{i}: {status}" + ("" if not accepted else (" ✓" if right else f" ✗ (expected {' / '.join(accepted)})")))
        c, t = s["per_doc"].get(r["doc"], (0, 0))
        body.append([run, pct(c, t), "; ".join(marks)])
    out += [table(["run", "correct", "statuses"], body) if body else "_No comment runs._", ""]
    if s["total"]:
        out += [f"Overall: {pct(s['correct'], s['total'])} correct, {s['over']} over-claimed "
                f"(said changed, was not), {s['under']} under-claimed (said not changed, was).", ""]
    if s["gold_n"]:
        out += ["## Finding the change that addresses each comment", "",
                table(["measure", "result"], [
                    ["found: marked handled AND pointed to a correct change", pct(s["found"], s["gold_n"])],
                    ["right change among the suggested changes", pct(s["suggested_hit"], s["suggested_n"])],
                    ["changes the model cited that are correct", pct(s["claimed_right"], s["claimed"])],
                ]), "",
                "Counted over addressed review requests whose annotated edits appear in the diff "
                "(gold_links.json).", ""]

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
            pct(s["found"], s["gold_n"]),
            s["over"],
            s["under"],
            pct(kc["keep"], kn),
            pct(nc["keep"], nn),
            sum(sum(r["checks"].values()) for r in rows.values()),
            root.name,
        ])
    out += [table(["judge model", "status accuracy", "found change", "over-claims", "under-claims",
                   "keep (comments)", "keep (no comments)", "checks", "folder"], body), ""]
    out += ["- **status accuracy**: comment statuses that match answer_keys.json (comments variant).",
            "- **found change**: addressed comments where the model also pointed to a correct change (Re3 only).",
            "- **over-claims**: said fixed/partially/made worse when nothing changed.",
            "- **under-claims**: said ignored when the comment was in fact handled.",
            "- **keep (comments)** vs **keep (no comments)**: share of changes accepted with and without "
            "reviewer comments - the hypothesis.",
            "- **checks**: failed deterministic checks across all runs (claims the diff does not support).", ""]

    docs = sorted({r["doc"] for _, rows in folders for r in rows.values() if r["key"]})
    if docs:
        out += ["## Status accuracy per document", ""]
        body = []
        for root, rows in folders:
            per = score(rows)["per_doc"]
            body.append([next(iter(rows.values()))["model"].split("/")[-1]] + [pct(*per[d]) if d in per else "—" for d in docs])
        out += [table(["judge model"] + docs, body), ""]
    return "\n".join(out)


def finished_folders() -> list[Path]:
    return sorted(p for p in RUNS.iterdir() if p.is_dir() and any(p.glob(REVIEW_GLOB)))



def main() -> None:
    global MAX_ROWS
    args = sys.argv[1:]
    if "--max-rows" in args:
        i = args.index("--max-rows")
        MAX_ROWS = int(args[i + 1])
        del args[i:i + 2]
    if args == ["--all"]:
        dirs = finished_folders()
    elif args:
        dirs = [Path(a) for a in args]
    else:
        dirs = finished_folders()[-1:]
    folders = [(d, rows) for d in dirs if (rows := read_folder(d))]
    if not folders:
        sys.exit("no finished *_review.md files found")

    if len(folders) == 1:
        report, dest = detail(*folders[0]), folders[0][0] / "tally.md"
    else:
        report, dest = compare(folders), RUNS / "tally.md"
    print(report)
    dest.write_text(report + "\n", encoding="utf-8")
    print(f"\nsaved {dest}")


if __name__ == "__main__":
    main()
