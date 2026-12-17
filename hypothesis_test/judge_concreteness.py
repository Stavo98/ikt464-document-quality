"""Blinded LLM judge for the concreteness of the problems raised in the full-text test
(TEST=fullprev: whole final text with vs without the changed sentences, no reviewer comments).

Steps (run from the repo root):
  .venv/bin/python hypothesis_test/judge_concreteness.py prepare    collect + blind the problems
  .venv/bin/python hypothesis_test/judge_concreteness.py estimate   token and cost estimate (no API call)
  .venv/bin/python hypothesis_test/judge_concreteness.py run        judge them with the Claude API (resumable)
  .venv/bin/python hypothesis_test/judge_concreteness.py sample     sample for your own labels (validation)
  .venv/bin/python hypothesis_test/judge_concreteness.py analyze    results per model and version (+ agreement)

Everything is written to hypothesis_test/judge/:
  items.jsonl       blinded problems: id, paper, where, issue, suggestion (no model, no version)
  key.csv           id -> model, version, run folder, review section (never sent to the judge)
  labels.jsonl      the judge's labels, one line per problem (appended as it goes)
  usage.csv         tokens and cost per API call
  human_sample.csv  problems for you to label (fill in the empty columns)
  results.md/.csv/.pdf  per model and version; agreement with your labels once they are filled in

Blinding: the judge only sees the paper's final text (as the reviewed models saw it) and the
problems, shuffled with a fixed seed across all models and both versions. Problems whose text
mentions the previous revision or a change number could reveal the version; prepare counts them
and analyze reports the results with and without them.

"Concrete" is computed here, not by the judge: located AND specific_defect (see RUBRIC).
Refusals: a judge's safety classifiers can decline a paper (Opus 5.5's biology classifier declined
biomedical papers, hence Opus 5). A declined call is logged in usage.csv with its category and the
paper stays unlabelled. --fallback lets the API re-run declined requests on a fallback model
instead; every label records the model that answered ("served_by"), and analyze then also reports
the results with the main judge's labels only.

Credentials: `ant auth login` (or set ANTHROPIC_API_KEY). Needs `pip install anthropic`.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))
from tally import FINDING_SECTIONS, RUNS, mcnemar_p, read_folder  # noqa: E402

OUT = Path(__file__).parent / "judge"
# fixed judge model; report it in the appendix. Claude Opus 5 rather than Opus 5.5: Opus 5.5's
# biology safety classifier declined biomedical papers (e.g. 1-12), and one judge for all papers
# is better than a mix of judge and fallback model
MODEL = "claude-opus-5"
EFFORT = "medium"           # set explicitly (Opus 5's default is high)
FALLBACK_BETA = "server-side-fallback-2026-07-01"
PRICE = {"input": 5.00, "cache_write": 6.25, "cache_read": 0.50, "output": 25.00}  # $ per 1M tokens, Opus 5
# (cache write 1.25x and cache read 0.1x of input: the usual ratios; usage.csv shows the exact tokens)
CHUNK = 40                  # problems per API call; the paper text is cached across a paper's calls
SEED = 20261208
VARIANTS = ("fullprev-nc", "noprev-nc")
VERSION_NAME = {"fullprev-nc": "full text + changed sentences", "noprev-nc": "final text only"}
REVEALS = re.compile(r"previous revision|earlier revision|\bBEFORE\b|\bAFTER\b|\bchange \d+|changed sentence", re.I)

RUBRIC = """You judge problems that automated reviewers raised about a scientific paper. You get the
paper's text and a list of problems, each with an id. Judge every problem on its own, using only
the paper text given here. The text was extracted from a PDF: tables, figures and equations are
left out, and extraction can leave artifacts (line-break hyphens such as "Di-alogVED", footnotes
inside sentences, table captions merged into text).

For each problem give:

located: true if the problem points to a specific place a reader can find: a page plus a section
  or sentence, or a quote or near-quote of the text in question. "Document-wide", "throughout",
  "the methods section is dense" or a whole section without saying where in it is false.

specific_defect: true if it names a specific, checkable defect, i.e. something that is wrong or
  missing and that you could confirm or reject by reading the text: a typo or grammar error, a
  wrong, missing or broken reference or citation, an inconsistency between two places, an
  undefined abbreviation or missing unit, a contradiction or logical error, a broken or truncated
  sentence, a formatting error. False for general advice or taste: "could be clearer", "consider
  adding detail", "verbose", "could be more concise", "add a transition", "expand the discussion",
  and for vague doubts such as "may be incorrect" or "verify accuracy" without saying what is wrong.

defect_type: one of typo_grammar, reference_citation, inconsistency, missing_definition_or_unit,
  logic_or_content, broken_text, formatting_layout, extraction_artifact, style_advice, vague, other.
  Use extraction_artifact when the problem is real in this text but caused by the PDF extraction
  or the missing tables, figures or equations, not by the authors.

true_in_text: "yes" if the defect is really present in the text as given (for extraction
  artifacts too), "no" if the text does not have it (wrong quote, the thing is defined, the
  sentence is fine), "cannot_tell" if it cannot be checked from this text (e.g. it concerns a
  table or figure that is left out) or the problem is pure advice with nothing to check.

reason: one short sentence explaining the labels.

Be consistent: judge the problem as written, not what the reviewer might have meant. Do not reward
length or confident wording. Return one entry per id, with exactly the ids given."""

SCHEMA = {
    "type": "object",
    "properties": {
        "labels": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "located": {"type": "boolean"},
                    "specific_defect": {"type": "boolean"},
                    "defect_type": {"type": "string", "enum": [
                        "typo_grammar", "reference_citation", "inconsistency", "missing_definition_or_unit",
                        "logic_or_content", "broken_text", "formatting_layout", "extraction_artifact",
                        "style_advice", "vague", "other"]},
                    "true_in_text": {"type": "string", "enum": ["yes", "no", "cannot_tell"]},
                    "reason": {"type": "string"},
                },
                "required": ["id", "located", "specific_defect", "defect_type", "true_in_text", "reason"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["labels"],
    "additionalProperties": False,
}

ITEM_RE = re.compile(r"\*\*Where:\*\*\s*(.*?)\.\s*\*\*Issue:\*\*\s*(.*?)(?:\s*\*\*Suggestion:\*\*\s*(.*))?$", re.S)


# ---------------------------------------------------------------- prepare

def fullprev_folders() -> dict[str, Path]:
    """Newest complete full-text run per model (folder suffix = model name)."""
    found: dict[str, Path] = {}
    for d in sorted(RUNS.glob("*_re3_fullprev-vs-noprev_nocomments_*")):
        if d.is_dir() and len(list(d.glob("*/*_review.md"))) >= 84:
            found[d.name.split("_re3_fullprev-vs-noprev_nocomments_", 1)[1]] = d  # sorted: newest wins
    return found


def paper_texts() -> dict[str, str]:
    """Final text of each paper exactly as the reviewed models got it (DRAFT block of the prompt)."""
    from src.load_pdf import with_page_markers
    from src.load_re3 import load_pairs
    out = {}
    for p in load_pairs():
        pages = (p.raw or {}).get("after_pages")
        out[p.doc_id] = with_page_markers(pages) if pages else p.after
    return out


def prepare(_args) -> None:
    folders = fullprev_folders()
    if not folders:
        sys.exit("no complete *_re3_fullprev-vs-noprev_nocomments_* runs found")
    items, key = [], []
    for model, folder in folders.items():
        rows = read_folder(folder)
        for run, r in rows.items():
            if r["variant"] not in VARIANTS or r["checks"]["invalid JSON"]:
                continue
            for f in r["findings"]:
                m = ITEM_RE.match(f["text"].strip())
                where, issue, suggestion = (m.group(1), m.group(2), m.group(3) or "") if m else ("", f["text"], "")
                items.append({"doc": r["doc"], "where": where.strip(), "issue": issue.strip(),
                              "suggestion": suggestion.strip()})
                key.append({"model": model, "version": r["variant"], "folder": folder.name,
                            "section": f["section"]})
    order = list(range(len(items)))
    random.Random(SEED).shuffle(order)
    OUT.mkdir(exist_ok=True)
    with open(OUT / "items.jsonl", "w", encoding="utf-8") as fi, \
            open(OUT / "key.csv", "w", newline="", encoding="utf-8") as fk:
        w = csv.DictWriter(fk, fieldnames=["id", "doc", "model", "version", "folder", "section", "may_reveal"])
        w.writeheader()
        for n, i in enumerate(order, start=1):
            it, k = items[i], key[i]
            pid = f"P{n:04d}"
            fi.write(json.dumps({"id": pid, **it}, ensure_ascii=False) + "\n")
            reveal = bool(REVEALS.search(f"{it['where']} {it['issue']} {it['suggestion']}"))
            w.writerow({"id": pid, "doc": it["doc"], **k, "may_reveal": int(reveal)})
    counts = Counter((k["model"], k["version"]) for k in key)
    print(f"wrote {OUT / 'items.jsonl'}: {len(items)} problems from {len(folders)} models, "
          f"{len({i['doc'] for i in items})} papers")
    for (m, v), c in sorted(counts.items()):
        print(f"  {m:36} {v:12} {c}")
    reveal = sum(bool(REVEALS.search(f"{i['where']} {i['issue']} {i['suggestion']}")) for i in items)
    print(f"problems whose text may reveal the version (mentions a change or the previous revision): {reveal}")


# ---------------------------------------------------------------- run

def load_items() -> list[dict]:
    path = OUT / "items.jsonl"
    if not path.exists():
        sys.exit("run 'prepare' first")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def done_ids() -> set[str]:
    path = OUT / "labels.jsonl"
    if not path.exists():
        return set()
    return {json.loads(line)["id"] for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}


def batches(items: list[dict]) -> list[tuple[str, list[dict]]]:
    by_doc = defaultdict(list)
    for it in items:
        by_doc[it["doc"]].append(it)
    return [(doc, its[i:i + CHUNK]) for doc, its in sorted(by_doc.items()) for i in range(0, len(its), CHUNK)]


def item_block(chunk: list[dict]) -> str:
    lines = []
    for it in chunk:
        lines.append(f"[{it['id']}] Where: {it['where'] or '(not given)'}\nIssue: {it['issue']}"
                     + (f"\nSuggestion: {it['suggestion']}" if it["suggestion"] else ""))
    return "PROBLEMS TO JUDGE:\n\n" + "\n\n".join(lines) + f"\n\nReturn labels for exactly these {len(chunk)} ids."


def cost(u) -> float:
    return (u.input_tokens * PRICE["input"] + (u.cache_creation_input_tokens or 0) * PRICE["cache_write"]
            + (u.cache_read_input_tokens or 0) * PRICE["cache_read"] + u.output_tokens * PRICE["output"]) / 1e6


def run(args) -> None:
    import anthropic

    client = anthropic.Anthropic()
    items, texts, done = load_items(), paper_texts(), done_ids()
    todo = [(doc, [it for it in chunk if it["id"] not in done]) for doc, chunk in batches(items)]
    todo = [(doc, chunk) for doc, chunk in todo if chunk]
    if args.limit:
        todo = todo[:args.limit]
    print(f"{len(done)} already labelled; {sum(len(c) for _, c in todo)} problems in {len(todo)} calls to go")
    new_usage = not (OUT / "usage.csv").exists()
    spent = 0.0
    with open(OUT / "labels.jsonl", "a", encoding="utf-8") as fl, \
            open(OUT / "usage.csv", "a", newline="", encoding="utf-8") as fu:
        uw = csv.writer(fu)
        if new_usage:
            uw.writerow(["time", "doc", "problems", "input", "cache_write", "cache_read", "output", "cost_usd",
                         "stop_reason", "message_id", "served_by", "fallback", "refusal_category"])
        for n, (doc, chunk) in enumerate(todo, start=1):
            if args.max_cost and spent >= args.max_cost:
                print(f"stopping: spent ${spent:.2f} >= --max-cost {args.max_cost}")
                break
            try:
                # streamed: the SDK refuses non-streaming requests with a max_tokens this large
                # (they may exceed its 10-minute timeout); get_final_message() gives the same Message
                # server-side fallback: if the judge declines (its safety classifiers can trigger on
                # biomedical papers), the API re-runs the same request on a fallback model chosen per
                # refusal category; the model that answered is saved with every label
                kw = {"betas": [FALLBACK_BETA], "fallbacks": "default"} if args.fallback else {}
                with client.beta.messages.stream(
                    **kw,
                    model=MODEL,
                    max_tokens=32000,
                    system=RUBRIC,
                    messages=[{"role": "user", "content": [
                        # the paper text is the same for every call of this paper: cached prefix
                        {"type": "text", "text": f"PAPER {doc} (final text):\n\n{texts[doc]}",
                         "cache_control": {"type": "ephemeral"}},
                        {"type": "text", "text": item_block(chunk)},
                    ]}],
                    output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
                ) as stream:
                    resp = stream.get_final_message()
            except anthropic.RateLimitError:
                print("rate limited after retries; waiting 60 s, rerun continues where it stopped")
                time.sleep(60)
                continue
            except anthropic.APIStatusError as e:
                print(f"{doc}: API error {e.status_code}: {e.message} (request {e.request_id}); skipped")
                continue
            c = cost(resp.usage)
            spent += c
            fell_back = any(getattr(e, "type", "") == "fallback_message" for e in (resp.usage.iterations or []))
            details = getattr(resp, "stop_details", None)
            category = getattr(details, "category", None) if details else None
            if not category:  # the judge's own refusal before a fallback answered
                category = next((getattr(getattr(b, "trigger", None), "category", None) for b in resp.content
                                 if b.type == "fallback"), None)
            uw.writerow([time.strftime("%F %T"), doc, len(chunk), resp.usage.input_tokens,
                         resp.usage.cache_creation_input_tokens or 0, resp.usage.cache_read_input_tokens or 0,
                         # a streamed message has no _request_id; its message id identifies the call
                         resp.usage.output_tokens, f"{c:.4f}", resp.stop_reason, resp.id,
                         resp.model, int(fell_back), category or ""])
            fu.flush()
            if resp.stop_reason != "end_turn":
                why = f" (category {category})" if category else ""
                print(f"{doc}: stop_reason {resp.stop_reason}{why}; not saved, will be retried on the next run")
                continue
            # with a fallback the content holds a fallback block first: the answer is the last text block
            text = [b.text for b in resp.content if b.type == "text"][-1]
            labels = {lab["id"]: lab for lab in json.loads(text)["labels"]}
            wanted = {it["id"] for it in chunk}
            for pid in sorted(wanted & labels.keys()):
                fl.write(json.dumps({**labels[pid], "judge": MODEL, "served_by": resp.model, "fallback": fell_back,
                                     "effort": EFFORT}, ensure_ascii=False) + "\n")
            fl.flush()
            missing = wanted - labels.keys()
            print(f"[{n}/{len(todo)}] {doc}: {len(wanted & labels.keys())} labelled"
                  + (f" by fallback {resp.model}" if fell_back else "")
                  + (f", {len(missing)} missing (retried next run)" if missing else "") + f"  ${c:.3f} (total ${spent:.2f})")
    print(f"spent ${spent:.2f} in this run; {len(done_ids())} of {len(items)} problems labelled")


# ---------------------------------------------------------------- estimate

def estimate(_args) -> None:
    items, texts = load_items(), paper_texts()
    chars_per_token = 3.5  # rough for English scientific text; the API's count_tokens gives exact numbers
    calls = batches(items)
    first = {}
    paper_in = cache_read = item_in = 0.0
    for doc, chunk in calls:
        t = (len(RUBRIC) + len(texts[doc])) / chars_per_token
        if doc in first:
            cache_read += t
        else:
            paper_in += t
            first[doc] = True
        item_in += len(item_block(chunk)) / chars_per_token
    out_labels = len(items) * 90           # ~90 tokens of JSON per label
    thinking = len(calls) * 3000           # adaptive thinking at medium effort: rough allowance per call
    c = (paper_in * PRICE["cache_write"] + cache_read * PRICE["cache_read"] + item_in * PRICE["input"]
         + (out_labels + thinking) * PRICE["output"]) / 1e6
    print(f"{len(items)} problems, {len(first)} papers, {len(calls)} calls (≤{CHUNK} problems each), judge {MODEL}")
    print(f"input: {paper_in / 1e3:.0f}k tokens paper text written to cache, {cache_read / 1e3:.0f}k read from cache, "
          f"{item_in / 1e3:.0f}k problem text")
    print(f"output: ~{out_labels / 1e3:.0f}k tokens of labels + ~{thinking / 1e3:.0f}k thinking (rough)")
    print(f"estimated cost: ${c:.2f}  (a 2x margin for thinking and retries: ${2 * c:.2f})")


# ---------------------------------------------------------------- human sample

def sample(args) -> None:
    items = load_items()
    rng = random.Random(SEED + 1)
    pick = sorted(rng.sample(items, min(args.n, len(items))), key=lambda it: (it["doc"], it["id"]))
    path = OUT / "human_sample.csv"
    if path.exists() and not args.overwrite:
        sys.exit(f"{path} exists (your labels?); use --overwrite to replace it")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "doc", "where", "issue", "suggestion",
                    "located (y/n)", "specific_defect (y/n)", "true_in_text (yes/no/cannot_tell)", "note"])
        for it in pick:
            w.writerow([it["id"], it["doc"], it["where"], it["issue"], it["suggestion"], "", "", "", ""])
    print(f"wrote {path}: {len(pick)} problems. Label them with the rubric in this script (RUBRIC), using "
          f"the paper's final text, without looking at labels.jsonl.")


# ---------------------------------------------------------------- analyze

def kappa(pairs: list[tuple[str, str]]) -> float | None:
    if not pairs:
        return None
    n = len(pairs)
    po = sum(a == b for a, b in pairs) / n
    ca, cb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / n ** 2
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def yn(x: str) -> str | None:
    x = (x or "").strip().lower()
    return {"y": "yes", "yes": "yes", "true": "yes", "n": "no", "no": "no", "false": "no"}.get(x)


def write_pdf(lines: list[str], path: Path) -> None:
    """The Markdown of results.md as a PDF (A4 portrait), drawn with matplotlib: headings,
    paragraphs, bullet points and tables, with table headers repeated after a page break.
    A table wider than the page gets a smaller font, just enough to fit."""
    import textwrap
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages
    from matplotlib.lines import Line2D

    W, H, M = 8.27, 11.69, 0.6          # A4 portrait and margin, inches
    FS = 8                              # body font size, points
    LH, CW = FS * 1.55 / 72, FS * 0.58 / 72   # line height and average character width, inches
    INK, RULE = "#1a1a1a", "#9a9a9a"

    blocks, i = [], 0
    while i < len(lines):
        s = lines[i]
        if s.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip().replace("**", "") for c in lines[i].strip().strip("|").split("|")]
                if not all(set(c) <= set("-: ") for c in cells):
                    rows.append(cells)
                i += 1
            blocks.append(("table", rows))
            continue
        if s.startswith("#"):
            blocks.append(("h", len(s) - len(s.lstrip("#")), s.lstrip("#").strip()))
        elif s.strip():
            blocks.append(("p", s.replace("**", "")))
        i += 1

    with PdfPages(path) as pdf:
        st = {"fig": None, "y": H}

        def page():
            if st["fig"] is not None:
                pdf.savefig(st["fig"])
                plt.close(st["fig"])
            st["fig"], st["y"] = plt.figure(figsize=(W, H)), M

        def room(h):
            if st["y"] + h > H - M:
                page()

        def text(x, s, size=FS, weight="normal", ha="left"):
            st["fig"].text(x / W, 1 - st["y"] / H, s, fontsize=size, fontweight=weight, ha=ha, va="top",
                           color=INK)

        def rule(x0, x1, colour=RULE):
            yy = 1 - st["y"] / H
            st["fig"].add_artist(Line2D([x0 / W, x1 / W], [yy, yy], color=colour, linewidth=0.6))

        page()
        for k, b in enumerate(blocks):
            if b[0] == "h":
                size = 14 if b[1] == 1 else 11
                nxt = blocks[k + 1] if k + 1 < len(blocks) else None
                table_h = (len(nxt[1]) + 2) * LH + 0.2 if nxt and nxt[0] == "table" else 0
                # keep a heading with its whole table when the table fits on one page
                room(size / 72 * 1.8 + (table_h if table_h < H - 2 * M - 0.5 else 6 * LH))
                st["y"] += 0.1 if st["y"] > M else 0
                for ln in textwrap.wrap(b[2], int((W - 2 * M) / (size * 0.66 / 72))):   # bold is wider
                    text(M, ln, size, "bold")
                    st["y"] += size / 72 * 1.35
                st["y"] += size / 72 * 0.45
            elif b[0] == "p":
                bullet = b[1].startswith("- ")
                body = b[1][2:] if bullet else b[1]
                wrapped = textwrap.wrap(body, int((W - 2 * M - (0.2 if bullet else 0)) / CW)) or [""]
                room(len(wrapped) * LH)
                for j, ln in enumerate(wrapped):
                    if bullet and j == 0:
                        text(M, "•")
                    text(M + (0.2 if bullet else 0), ln)
                    st["y"] += LH
                st["y"] += LH * (0.2 if bullet else 0.6)
            else:
                head, body = b[1][0], b[1][1:]
                head = [textwrap.wrap(h, 10) or [""] for h in head]
                ncol = len(head)
                numeric = [all(re.fullmatch(r"[\d.,%<>= -]*", r[c]) for r in body) for c in range(ncol)]
                widths = [max(max((len(r[c]) for r in body), default=0), max(len(h) for h in head[c])) * CW + 0.14
                          for c in range(ncol)]
                scale = min(1.0, (W - 2 * M) / sum(widths))   # font, line height and widths shrink together
                widths = [w * scale for w in widths]
                tfs, tlh, pad = FS * scale, LH * scale, 0.07 * scale
                xs = [M + sum(widths[:c]) for c in range(ncol)]
                right = M + sum(widths)
                hh = max(len(h) for h in head) * tlh

                def header():
                    for c in range(ncol):
                        for j, ln in enumerate(head[c]):
                            st["y"] += j * tlh
                            text(xs[c] + widths[c] - pad if numeric[c] else xs[c], ln, tfs, "bold",
                                 "right" if numeric[c] else "left")
                            st["y"] -= j * tlh
                    st["y"] += hh + 0.04
                    rule(M, right, INK)
                    st["y"] += 0.05

                room(hh + 3 * tlh)
                header()
                for r in body:
                    if st["y"] + tlh > H - M:
                        page()
                        header()
                    for c in range(ncol):
                        text(xs[c] + widths[c] - pad if numeric[c] else xs[c], r[c], tfs, "normal",
                             "right" if numeric[c] else "left")
                    st["y"] += tlh
                rule(M, right)
                st["y"] += LH
        pdf.savefig(st["fig"])
        plt.close(st["fig"])


def analyze(args) -> None:
    labels = {}
    for line in (OUT / "labels.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            lab = json.loads(line)
            labels[lab["id"]] = lab
    with open(OUT / "key.csv", encoding="utf-8") as fh:
        key = {r["id"]: r for r in csv.DictReader(fh)}
    missing = len(key) - len(key.keys() & labels.keys())
    out = ["# Concreteness of the problems raised (full-text test, blinded LLM judge)", "",
           f"Judge: {MODEL}, effort {EFFORT}. {len(labels)} of {len(key)} problems labelled"
           + (f" ({missing} missing)." if missing else "."), "",
           "Concrete = located and names a specific, checkable defect. "
           "Concrete and true = also present in the text as given. Per paper: papers with a valid reply in both "
           "versions; p = sign test over those papers.", ""]
    rows_csv = []
    served = Counter(lab.get("served_by", lab["judge"]) for lab in labels.values())
    out += ["Labels per judging model: " + ", ".join(f"{m} {n}" for m, n in served.most_common())
            + ".", ""]
    for subset, keep in (("all problems", lambda k, lab: True),
                         ("without problems that may reveal the version", lambda k, lab: k["may_reveal"] == "0"),
                         # by the model that answered: a fallback can be the judge model itself
                         (f"only problems judged by {MODEL}", lambda k, lab: lab.get("served_by", lab["judge"]) == MODEL)):
        if subset.startswith("only") and len(served) < 2:
            continue  # no fallback labels: same as all problems
        out += [f"## {subset.capitalize()}", "",
                "| model | version | papers | problems | concrete | concrete per paper | concrete & true per paper "
                "| extraction artifacts | p (concrete per paper) |", "|---|---|---|---|---|---|---|---|---|"]
        per = defaultdict(lambda: defaultdict(lambda: Counter()))  # model -> version -> doc -> counts
        for pid, k in key.items():
            if pid not in labels or not keep(k, labels[pid]):
                continue
            lab = labels[pid]
            c = per[k["model"]][k["version"]].setdefault(k["doc"], Counter())
            c["problems"] += 1
            conc = lab["located"] and lab["specific_defect"]
            c["concrete"] += conc
            c["concrete_true"] += conc and lab["true_in_text"] == "yes"
            c["artifact"] += lab["defect_type"] == "extraction_artifact"
        # papers with a valid reply in both versions: from the run folders, not from the labels
        valid = {}
        for model, folder in fullprev_folders().items():
            rows = read_folder(folder)
            valid[model] = sorted(d for d in {r["doc"] for r in rows.values()}
                                  if all((x := rows.get(f"{d}_{v}")) and not x["checks"]["invalid JSON"]
                                         for v in VARIANTS))
        for model in sorted(per):
            docs = valid.get(model, [])
            get = lambda v, d, f: per[model][v].get(d, Counter())[f]  # noqa: E731 - papers with no problem count 0
            a = [get("fullprev-nc", d, "concrete") for d in docs]
            b = [get("noprev-nc", d, "concrete") for d in docs]
            p = mcnemar_p(sum(y > x for x, y in zip(a, b)), sum(x > y for x, y in zip(a, b)))
            for v in VARIANTS:
                tot = Counter()
                for d in docs:
                    tot.update(per[model][v].get(d, Counter()))
                k_ = len(docs) or 1
                share = tot["concrete"] / tot["problems"] if tot["problems"] else 0
                out.append(f"| {model} | {VERSION_NAME[v]} | {len(docs)} | {tot['problems']} | {share:.0%} "
                           f"| {tot['concrete'] / k_:.2f} | {tot['concrete_true'] / k_:.2f} | {tot['artifact']} "
                           f"| {('< 0.001' if p < 0.001 else f'{p:.3f}') if v == 'fullprev-nc' else ''} |")
                rows_csv.append({"subset": subset, "model": model, "version": v, "papers": len(docs),
                                 "problems": tot["problems"], "concrete": tot["concrete"],
                                 "concrete_true": tot["concrete_true"], "extraction_artifacts": tot["artifact"],
                                 "concrete_share": round(share, 4),
                                 "concrete_per_paper": round(tot["concrete"] / k_, 4),
                                 "concrete_true_per_paper": round(tot["concrete_true"] / k_, 4),
                                 "p_sign_concrete": round(p, 4)})
        out.append("")
    human = OUT / "human_sample.csv"
    if human.exists():
        with open(human, encoding="utf-8") as fh:
            hrows = [r for r in csv.DictReader(fh) if yn(r["located (y/n)"]) and yn(r["specific_defect (y/n)"])]
        if hrows:
            out += ["## Agreement with the human labels", "",
                    f"{len(hrows)} problems labelled by hand (blind to the judge's labels). Cohen's kappa:", ""]
            for name, h, j in (
                ("located", lambda r: yn(r["located (y/n)"]), lambda lab: "yes" if lab["located"] else "no"),
                ("specific defect", lambda r: yn(r["specific_defect (y/n)"]),
                 lambda lab: "yes" if lab["specific_defect"] else "no"),
                ("concrete", lambda r: "yes" if yn(r["located (y/n)"]) == yn(r["specific_defect (y/n)"]) == "yes"
                 else "no", lambda lab: "yes" if lab["located"] and lab["specific_defect"] else "no"),
                ("true in text", lambda r: (r["true_in_text (yes/no/cannot_tell)"] or "").strip().lower() or None,
                 lambda lab: lab["true_in_text"])):
                pairs = [(h(r), j(labels[r["id"]])) for r in hrows if r["id"] in labels and h(r)]
                kp = kappa(pairs)
                agree = sum(a == b for a, b in pairs) / len(pairs) if pairs else 0
                out.append(f"- **{name}:** kappa {kp:.2f}, raw agreement {agree:.0%} (n = {len(pairs)})"
                           if kp is not None else f"- **{name}:** no labels")
            out.append("")
    (OUT / "results.md").write_text("\n".join(out), encoding="utf-8")
    write_pdf(out, OUT / "results.pdf")
    with open(OUT / "results.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows_csv[0]))
        w.writeheader()
        w.writerows(rows_csv)
    print("\n".join(out))
    print("wrote", OUT / "results.md", OUT / "results.pdf", "and", OUT / "results.csv")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prepare").set_defaults(fn=prepare)
    sub.add_parser("estimate").set_defaults(fn=estimate)
    r = sub.add_parser("run")
    r.add_argument("--limit", type=int, default=0, help="only this many API calls (try a few first)")
    r.add_argument("--max-cost", type=float, default=0, help="stop once this many dollars are spent in this run")
    r.add_argument("--fallback", action="store_true",
                   help="let the API re-run a declined request on a fallback model (off: one judge for all; "
                        "a declined paper stays unlabelled and is retried on the next run)")
    r.set_defaults(fn=run)
    s = sub.add_parser("sample")
    s.add_argument("--n", type=int, default=80, help="problems to label by hand")
    s.add_argument("--overwrite", action="store_true")
    s.set_defaults(fn=sample)
    sub.add_parser("analyze").set_defaults(fn=analyze)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
