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
from math import comb
from pathlib import Path

HERE = Path(__file__).parent
RUNS = HERE / "runs"
KEYS = json.loads((HERE / "answer_keys.json").read_text(encoding="utf-8"))

CHANGE = re.compile(r"^### Change (\d+) — (.+)$", re.M)
# one review comment: "1. **Reviewer 1:** text" followed by "   - **Field:** value" lines
ITEM = re.compile(r"^\d+\. \*\*.+?:\*\* .*\n((?:   - .*(?:\n|$))*)", re.M)
FIELD = re.compile(r"^   - \*\*(Status|Where|Suggested changes):\*\* (.+)$", re.M)
MODEL = re.compile(r"^- \*\*Judge model:\*\* (.+)$", re.M)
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
# reviews without the previous revision (draft mode) use these statuses; map them
# onto the revision statuses the answer keys use
DRAFT_STATUS = {"addressed": "fixed", "partially addressed": "partially implemented", "not addressed": "ignored"}
VARIANT_ORDER = ["comments", "nocomments", "prev", "noprev", "prev-nc", "noprev-nc", "fullprev-nc"]
DEFICIENCY_PAIRS = (("prev", "noprev"), ("prev-nc", "noprev-nc"), ("fullprev-nc", "noprev-nc"))  # (with diff, final text only)
COMMENT_VARIANTS = ("comments", "prev", "noprev")  # variants where the judge saw reviewer comments
REVIEW_GLOB = "*/*_review.md"  # *_pdf_review.md (run_pdf) and *_review.md (run_judge)
MAX_ROWS = 0                   # 0 = show all rows; set with --max-rows N
# review sections with problems the model found on its own (not the comment statuses)
FINDING_SECTIONS = ["Writing errors", "Meaning changes", "Flow", "Template and layout", "Other notes"]
STOP = set("the a an of to in and or is are be this that for with on as it its by not from at more could should".split())


def positive(status: str) -> bool:
    """Handled: fixed / partially / made worse, or covered by another comment's change."""
    return status in POSITIVE or status.startswith("covered by")


def is_correct(status: str, accepted: list[str]) -> bool:
    return status in accepted or (status.startswith("covered by") and any(a in POSITIVE for a in accepted))


def check_kind(text: str) -> str:
    return next((name for name, pat in CHECK_KINDS if re.search(pat, text)), "other")


def _words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9 ]", " ", text.lower()).split()


def copied_from_comments(item: str, comments: str) -> bool:
    """Is this finding a reviewer comment repeated back? Any of: a 6-word run taken
    from the comments, a location that quotes a comment (3+ words), or half of its
    content words found in one comment line. Misses looser paraphrases."""
    if not comments:
        return False
    w, flat = _words(item), " ".join(_words(comments))
    if any(" ".join(w[i:i + 6]) in flat for i in range(len(w) - 5)):
        return True
    m = re.search(r"\*\*Where:\*\* (.*?)\. \*\*Issue", item)
    where = re.sub(r"^(page \d+|change \d+[^,]*|sentence[^,]*)(, )?", "", m.group(1)) if m else ""
    where = " ".join(_words(where))
    if len(where.split()) >= 3 and where in flat:
        return True
    content = {x for x in _words(re.sub(r"\*\*(Where|Issue|Suggestion):\*\*", "", item))
               if x not in STOP and len(x) > 2}
    lines = [set(_words(line)) for line in comments.splitlines() if line.strip()]
    return bool(content and lines) and max(len(content & ln) / len(content) for ln in lines) >= 0.5


def read_findings(text: str, comments: str) -> list[dict]:
    out = []
    for sec in FINDING_SECTIONS:
        m = re.search(rf"^## {sec}\n(.*?)(?=^## |\Z)", text, re.S | re.M)
        for item in re.findall(r"^\d+\. (.*)$", m.group(1), re.M) if m else []:
            out.append({"section": sec, "text": item, "copied": copied_from_comments(item, comments)})
    return out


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
            status = f.get("Status", "").strip()
            items.append({
                "status": DRAFT_STATUS.get(status, status),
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
        if any(variant in pair for pair in DEFICIENCY_PAIRS):  # only these tests score findings
            cfile = review.parent / f"{doc}_comments.md"
            rows[run]["findings"] = read_findings(text, cfile.read_text(encoding="utf-8") if cfile.exists() else "")
    return rows


def main_variant(rows: dict) -> str:
    """The comment variant scored by default: "comments" when the folder has it."""
    present = {r["variant"] for r in rows.values()}
    return next((v for v in COMMENT_VARIANTS if v in present), "comments")


def mcnemar_p(b: int, c: int) -> float:
    """Exact two-sided McNemar / sign test on discordant pairs b and c."""
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(comb(n, i) for i in range(0, min(b, c) + 1)) / 2 ** n)


def score(rows: dict, variant: str | None = None) -> dict:
    """Comment status accuracy against the answer keys, for one comment variant
    (default: main_variant)."""
    variant = variant or main_variant(rows)
    total = correct = over = under = 0
    per_doc = {}
    for r in rows.values():
        key = r["key"]
        if r["variant"] != variant or not key:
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
            **finding(rows, variant)}


def finding(rows: dict, variant: str | None = None) -> dict:
    """Did the model find the change that addresses each comment? Only for comments
    with gold links (Re3): addressed requests whose annotated edits are in the diff."""
    variant = variant or main_variant(rows)
    gold_n = found = claimed = claimed_right = suggested_n = suggested_hit = 0
    for r in rows.values():
        if r["variant"] != variant or not r.get("links"):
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


def comments_setup(root: Path) -> str:
    """Which comments the run used; shuffled control runs name their seed."""
    sources = root / "comment_sources.json"
    if sources.exists():
        seed = json.loads(sources.read_text(encoding="utf-8")).get("seed")
        return f"shuffled comments from other papers (control), seed {seed}"
    return "real reviewer comments"


def detail(root: Path, rows: dict) -> str:
    out = [f"# Tally of {root.name}", "", f"Judge model: {next(iter(rows.values()))['model']}", "",
           f"Comments: {comments_setup(root)}", ""]

    out += ["## Change labels per run", ""]
    body = []
    for run, r in rows.items():
        c = Counter(r["labels"].values())
        n = sum(c.values())
        body.append([run, n, c["keep"], c["revert"], c["edit"], n - c["keep"] - c["revert"] - c["edit"],
                     sum(r["checks"].values())])
    out += [table(["run", "changes", "keep", "revert", "edit", "other", "checks"], body), ""]

    present = [v for v in VARIANT_ORDER if any(r["variant"] == v for r in rows.values())]
    out += ["## Labels per variant", ""]
    body = []
    for variant in present:
        c, n = label_share(rows, variant)
        if n:
            body.append([variant, n, pct(c["keep"], n), pct(c["revert"], n), pct(c["edit"], n)])
    out += [table(["variant", "changes", "keep", "revert", "edit"], body) if body
            else "_No change labels (the judge did not see a previous revision)._", ""]

    if "comments" in present and "nocomments" in present:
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

    if "prev" in present and "noprev" in present:
        out += previous_revision_section(rows)
        out += deficiency_section(rows)
    if "prev-nc" in present and "noprev-nc" in present:
        out += deficiency_nocomments_section(rows)
    if "fullprev-nc" in present and "noprev-nc" in present:
        out += deficiency_nocomments_section(rows, ("fullprev-nc", "noprev-nc"))

    s = score(rows)
    scores = {v: score(rows, v) for v in COMMENT_VARIANTS if v in present}
    out += ["## Comment statuses vs answer key", ""]
    body = []
    for run, r in rows.items():
        key = r["key"]
        if r["variant"] not in scores or not key:
            continue
        marks = []
        many = len(r["statuses"]) > 10  # long lists: only show the mistakes
        for i, status in enumerate(r["statuses"], start=1):
            accepted = key.get(f"C{i}")
            right = bool(accepted) and is_correct(status, accepted)
            if many and (right or not accepted):
                continue
            marks.append(f"C{i}: {status}" + ("" if not accepted else (" ✓" if right else f" ✗ (expected {' / '.join(accepted)})")))
        c, t = scores[r["variant"]]["per_doc"].get(r["doc"], (0, 0))
        body.append([run, pct(c, t), "; ".join(marks)])
    out += [table(["run", "correct", "statuses"], body) if body else "_No comment runs._", ""]
    for v, sv in scores.items():
        if sv["total"]:
            label = "Overall" if len(scores) == 1 else f"Overall ({v})"
            out += [f"{label}: {pct(sv['correct'], sv['total'])} correct, {sv['over']} over-claimed "
                    f"(said changed, was not), {sv['under']} under-claimed (said not changed, was).", ""]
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


def previous_revision_section(rows: dict) -> list[str]:
    """prev vs noprev: same documents and comments, with and without the previous revision."""
    out = ["## Previous revision vs final text only", ""]
    body = []
    for v, label in (("prev", "with previous revision"), ("noprev", "final text only")):
        sv = score(rows, v)
        handled = Counter()
        for r in rows.values():
            if r["variant"] != v or not r["key"]:
                continue
            for i, it in enumerate(r["items"], start=1):
                acc = r["key"].get(f"C{i}")
                if acc:
                    grp = "addressed" if any(a in POSITIVE for a in acc) else "not addressed"
                    handled[grp, positive(it["status"])] += 1
        body.append([label, pct(sv["correct"], sv["total"]), sv["over"], sv["under"],
                     pct(handled["addressed", True], handled["addressed", True] + handled["addressed", False]),
                     pct(handled["not addressed", True],
                         handled["not addressed", True] + handled["not addressed", False])])
    out += [table(["variant", "status accuracy", "over-claims", "under-claims",
                   "said handled: addressed", "said handled: not addressed"], body), ""]
    # paired: the same comment judged in both variants
    b = c = n = 0
    for doc in sorted({r["doc"] for r in rows.values()}):
        a, z = rows.get(f"{doc}_prev"), rows.get(f"{doc}_noprev")
        if not (a and z and a["key"]):
            continue
        for i, (sa, sz) in enumerate(zip(a["statuses"], z["statuses"]), start=1):
            acc = a["key"].get(f"C{i}")
            if not acc:
                continue
            n += 1
            ra, rz = is_correct(sa, acc), is_correct(sz, acc)
            b += ra and not rz
            c += rz and not ra
    out += [f"Paired over {n} comments judged in both variants: right only with the previous revision "
            f"**{b}**, right only from the final text **{c}** (McNemar p = {mcnemar_p(b, c):.4f}).", ""]
    return out


def deficiencies(rows: dict, pair: tuple[str, str] = ("prev", "noprev")) -> dict:
    """prev vs noprev, over documents with a valid reply in both variants: the
    deficiencies each variant reports. Unaddressed comments are the only known
    deficiencies (answer key); the findings sections have no answer key, so they are
    only counted, split into copies of a reviewer comment and the model's own."""
    docs = sorted(d for d in {r["doc"] for r in rows.values()}
                  if all((x := rows.get(f"{d}_{v}")) and not x["checks"]["invalid JSON"] for v in pair))
    res = {"docs": docs, "own_per_doc": []}
    for v in pair:
        sec_all, sec_own = Counter(), Counter()
        open_flag = Counter()  # (addressed?, flagged still open?)
        unplaced = 0
        for d in docs:
            r = rows[f"{d}_{v}"]
            for f in r["findings"]:
                sec_all[f["section"]] += 1
                sec_own[f["section"]] += not f["copied"]
            unplaced += r["checks"]["quote not found"]
            for i, it in enumerate(r["items"], start=1):
                acc = (r["key"] or {}).get(f"C{i}")
                if acc:
                    open_flag[any(a in POSITIVE for a in acc), it["status"] == "ignored"] += 1
        res["prev" if v == pair[0] else "noprev"] = {"all": sec_all, "own": sec_own, "unplaced": unplaced,
                  "caught": open_flag[False, True], "unaddressed": open_flag[False, True] + open_flag[False, False],
                  "false_alarm": open_flag[True, True], "addressed": open_flag[True, True] + open_flag[True, False]}
    for d in docs:
        res["own_per_doc"].append((d, *(sum(not f["copied"] for f in rows[f"{d}_{v}"]["findings"])
                                        for v in pair)))
    return res


def deficiency_section(rows: dict) -> list[str]:
    s = deficiencies(rows)
    p, n = s["prev"], s["noprev"]
    out = ["## Deficiencies found: previous revision vs final text only", "",
           f"Over the {len(s['docs'])} documents with a valid reply in both variants.", "",
           "### Spotting reviewer comments left unfixed", "",
           table(["measure", "with previous revision", "final text only"], [
               ["unfixed comment correctly flagged (higher = better)",
                pct(p["caught"], p["unaddressed"]), pct(n["caught"], n["unaddressed"])],
               ["fixed comment wrongly flagged as unfixed (lower = better)",
                pct(p["false_alarm"], p["addressed"]), pct(n["false_alarm"], n["addressed"])],
           ]), "",
           "### Problems the model raised (not verified)", ""]
    body = []
    for sec in FINDING_SECTIONS:
        body.append([sec, p["all"][sec], p["own"][sec], n["all"][sec], n["own"][sec]])
    tp, tn = sum(p["all"].values()), sum(n["all"].values())
    op, on = sum(p["own"].values()), sum(n["own"].values())
    body.append(["**total**", tp, op, tn, on])
    body.append(["reviewer comments restated as a problem", tp - op, "", tn - on, ""])
    body.append(["comment evidence quotes not found in the paper", p["unplaced"], "", n["unplaced"], ""])
    out += [table(["section", "prev: all", "prev: new", "noprev: all", "noprev: new"], body), ""]
    more = sum(b > a for _, a, b in s["own_per_doc"])
    less = sum(b < a for _, a, b in s["own_per_doc"])
    out += [f"New problems per document: more from the final text in **{more}**, more with the previous "
            f"revision in **{less}**, tie in {len(s['docs']) - more - less} (sign test p = {mcnemar_p(more, less):.4f}).",
            "", "### Definitions", "",
            "- **Unfixed comment correctly flagged:** of the reviewer comments the authors did *not* act on "
            "(according to the Re3-Sci annotators), the share the model marked as not addressed. The problem is "
            "still in the paper and the model noticed. Higher is better.",
            "- **Fixed comment wrongly flagged as unfixed:** of the reviewer comments the authors *did* act on, "
            "the share the model still marked as not addressed. The model reports a problem that was already "
            "solved. Lower is better.",
            "- **New problem raised by the model:** an entry in the review's Writing errors, Meaning changes, "
            "Flow, Template and layout or Other notes section that does not come from a reviewer comment. "
            "There is no answer key for these, so they are counted, not checked for correctness.",
            "- **Reviewer comment restated as a problem:** an entry in those sections that repeats a reviewer "
            "comment (it shares a 6-word phrase with the comments, its location quotes a comment, or half of "
            "its content words come from one comment). Looser paraphrases are not detected and count as new.",
            "- **Comment evidence quotes not found in the paper:** quotes the model gave as evidence for a "
            "reviewer-comment status that do not appear in the paper. The locations of the problems it raised "
            "are not checked.",
            "- With the previous revision the model reviews only the changed sentences; from the final text "
            "only, it reviews the whole paper.", ""]
    return out


def deficiency_nocomments_section(rows: dict, pair: tuple[str, str] = ("prev-nc", "noprev-nc")) -> list[str]:
    """Deficiency test: no reviewer comments, so every problem listed is the model's own.
    pair ("fullprev-nc", "noprev-nc"): full-text test, both variants see the whole final text."""
    full = pair[0] == "fullprev-nc"
    with_col = "full text + changed sentences" if full else "with previous revision"
    s = deficiencies(rows, pair)
    p, n, k = s["prev"], s["noprev"], len(s["docs"])
    out = [("## Full-text test without reviewer comments: with vs without the changed sentences" if full else
            "## Deficiencies found without reviewer comments: previous revision vs final text only"), "",
           f"Over the {k} documents with a valid reply in both variants. Neither variant saw reviewer comments, "
           "so every problem listed is raised by the model itself.", ""]
    body = [[sec, p["all"][sec], n["all"][sec]] for sec in FINDING_SECTIONS]
    tp, tn = sum(p["all"].values()), sum(n["all"].values())
    body.append(["**total**", tp, tn])
    body.append(["per document (mean)", f"{tp / max(1, k):.1f}", f"{tn / max(1, k):.1f}"])
    body.append(["documents with no problem listed", sum(a == 0 for _, a, _ in s["own_per_doc"]),
                 sum(b == 0 for _, _, b in s["own_per_doc"])])
    out += [table(["problems raised by the model", with_col, "final text only"], body), ""]
    more = sum(b > a for _, a, b in s["own_per_doc"])
    less = sum(b < a for _, a, b in s["own_per_doc"])
    out += [f"Per document: more problems from the final text only in **{more}**, more {with_col} "
            f"in **{less}**, tie in {k - more - less} (sign test p = {mcnemar_p(more, less):.4f}).", "",
            "### Definitions", "",
            "- **Problem raised by the model:** an entry in the review's Writing errors, Meaning changes, Flow, "
            "Template and layout or Other notes section. There is no answer key for these, so they are counted, "
            "not checked for correctness.",
            ("- Both variants review the whole final text with the same task; one also gets the sentences "
             "that changed since the previous revision (before and after)." if full else
             "- With the previous revision the model reviews only the changed sentences; from the final text "
             "only, it reviews the whole paper."), ""]
    return out


def compare(folders: list[tuple[Path, dict]]) -> str:
    out = ["# Model comparison", ""]
    body = []
    for root, rows in folders:
        present = [v for v in COMMENT_VARIANTS if any(r["variant"] == v for r in rows.values())] or ["comments"]
        for variant in present:
            s = score(rows, variant)
            kc, kn = label_share(rows, "comments")
            nc, nn = label_share(rows, "nocomments")
            body.append([
            next(iter(rows.values()))["model"].split("/")[-1],
            variant,
            pct(s["correct"], s["total"]),
            pct(s["found"], s["gold_n"]),
            s["over"],
            s["under"],
            pct(kc["keep"], kn),
            pct(nc["keep"], nn),
            sum(sum(r["checks"].values()) for r in rows.values()),
            root.name,
            ])
    out += [table(["judge model", "variant", "status accuracy", "found change", "over-claims", "under-claims",
                   "keep (comments)", "keep (no comments)", "checks", "folder"], body), ""]
    out += ["- **variant**: comments = real comments with the diff; prev / noprev = with / without the "
            "previous revision (previous-revision test).",
            "- **status accuracy**: comment statuses that match the answer key.",
            "- **found change**: addressed comments where the model also pointed to a correct change (Re3 only).",
            "- **over-claims**: said fixed/partially/made worse when nothing changed.",
            "- **under-claims**: said ignored when the comment was in fact handled.",
            "- **keep (comments)** vs **keep (no comments)**: share of changes accepted with and without "
            "reviewer comments - the hypothesis.",
            "- **checks**: failed deterministic checks across all runs in the folder.", ""]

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
