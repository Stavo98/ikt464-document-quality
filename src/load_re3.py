"""Load Re3-Sci document-level v1→v2 pairs from the local dataset tree."""

from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from .config import RE3_DIR
from .map_labels import map_quality
from .schema import RevisionPair

# Bibliography / floats add a lot of tokens and little revision signal.
SKIP_NTYPES = {
    "ref",
    "fig",
    "formula",
    "label",
    "table-wrap",
    "supplementary-material",
}


def text_from_itg(path: Path) -> str:
    data = json.loads(path.read_text(encoding="utf-8"))
    parts: list[str] = []
    for node in data.get("nodes") or []:
        if node.get("ntype") in SKIP_NTYPES:
            continue
        content = (node.get("content") or "").strip()
        if content:
            parts.append(content)
    return "\n\n".join(parts)


def _majority_intents(edits_csv: Path) -> dict[str, str]:
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    with edits_csv.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            gold = (row.get("gold") or "").strip()
            if not gold:
                continue
            intent = gold.split(",", 1)[-1].strip().lower()
            if intent:
                counts[row["doc_name"]][intent] += 1
    return {doc: counter.most_common(1)[0][0] for doc, counter in counts.items()}


def _doc_dirs(root: Path) -> list[Path]:
    return sorted(p for p in root.iterdir() if p.is_dir() and (p / "v1.json").exists() and (p / "v2.json").exists())


def iter_pairs(split: str = "re3", root: Path | None = None):
    base = Path(root) if root is not None else RE3_DIR
    docs = base / "docs"
    if not docs.is_dir():
        raise FileNotFoundError(f"Re3 docs folder not found: {docs}")

    intents_path = base / "data_human" / "revision" / "edits_s.csv"
    intents = _majority_intents(intents_path) if intents_path.exists() else {}

    for folder in _doc_dirs(docs):
        before = text_from_itg(folder / "v1.json")
        after = text_from_itg(folder / "v2.json")
        if not before.strip() or not after.strip():
            continue
        intent = intents.get(folder.name)
        yield RevisionPair(
            doc_id=folder.name,
            revision_depth=1,
            before=before,
            after=after,
            iterater_intent=intent,
            quality_label=map_quality(intent),
            split=split,
            raw={"v1": str(folder / "v1.json"), "v2": str(folder / "v2.json")},
        )


def load_pairs(split: str = "re3", root: Path | None = None) -> list[RevisionPair]:
    return list(iter_pairs(split=split, root=root))


# ---------------------------------------------------------------- review requests
# Re3-Sci annotates which review sentences ask for a change ("requests") and which
# edits in v2 realise each one. That gives a human answer key for the question
# "was this reviewer comment handled?".

ADDRESSED = ["fixed", "partially implemented"]  # statuses counted correct when edits exist
NOT_ADDRESSED = ["ignored"]


def review_requests(root: Path | None = None) -> dict[str, list[dict]]:
    """doc_name -> requests in file order, each {reviewer, text, label, addressed}."""
    base = Path(root) if root is not None else RE3_DIR
    path = base / "data_human" / "review" / "review_edits.csv"
    out: dict[str, list[dict]] = defaultdict(list)
    numbers: dict[str, dict[str, int]] = defaultdict(dict)  # doc -> review id -> 1, 2, ...
    with path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            # node ids: "110-ARR_v1_review1_3@1" (ARR) or "1-12_v1_report345_4@1" (F1000)
            m = re.search(r"_((?:review|report)\d+)_", row["node_ix_src"])
            review_id = m.group(1) if m else "review"
            seen = numbers[row["doc_name"]]
            seen.setdefault(review_id, len(seen) + 1)
            out[row["doc_name"]].append({
                "reviewer": f"Reviewer {seen[review_id]}",
                "text": re.sub(r"\s+", " ", row["text_src"]).strip(),  # one request per line
                "label": row["label"],
                "addressed": int(row["edits_count"] or 0) > 0,
                "edits": [e for e in (row["edits"] or "").split(";") if e],  # ids in edits_s.csv
            })
    return dict(out)


def comments_markdown(requests: list[dict]) -> str:
    """Requests as a comments file in the same format as dataset/comments/*.md.
    Requests are grouped per reviewer, so the C1, C2, ... order follows this
    grouping; answer_key() uses the same order."""
    lines = ["# Revision comments during review", ""]
    for reviewer in dict.fromkeys(r["reviewer"] for r in requests):
        lines.append(f"## {reviewer}")
        lines += [r["text"] for r in requests if r["reviewer"] == reviewer]
        lines.append("")
    return "\n".join(lines)


def _ordered(requests: list[dict]) -> list[dict]:
    """Requests in the order comments_markdown() writes them (C1, C2, ...)."""
    return [r for reviewer in dict.fromkeys(r["reviewer"] for r in requests)
            for r in requests if r["reviewer"] == reviewer]


def answer_key(requests: list[dict]) -> dict[str, list[str]]:
    """C1, C2, ... -> accepted statuses."""
    return {f"C{i}": (ADDRESSED if r["addressed"] else NOT_ADDRESSED) for i, r in enumerate(_ordered(requests), start=1)}


_edits_cache: dict[str, dict] = {}


def _sentence_edits(root: Path | None = None) -> dict[str, dict]:
    base = Path(root) if root is not None else RE3_DIR
    if not _edits_cache:
        with (base / "data_human" / "revision" / "edits_s.csv").open(newline="", encoding="utf-8") as f:
            _edits_cache.update({row["id"]: row for row in csv.DictReader(f)})
    return _edits_cache


def gold_links(pair: RevisionPair, requests: list[dict], root: Path | None = None) -> dict[str, list[int]]:
    """C1, C2, ... -> numbers of the changes in our diff (review_render.diff_changes)
    that contain the edits Re3 annotators linked to that request. A request that
    was addressed but whose edits we cannot locate gets an empty list."""
    from .review_render import diff_changes  # local import: review_render imports nothing from here

    key = lambda t: re.sub(r"\s+", "", t or "").lower()
    changes = diff_changes(pair)
    after = [key(c.after) for c in changes]
    before = [key(c.before) for c in changes]
    edits = _sentence_edits(root)
    links = {}
    for i, r in enumerate(_ordered(requests), start=1):
        found = set()
        for e in r["edits"]:
            ed = edits.get(e)
            if not ed:
                continue
            new, old = key(ed["text_src"])[:60], key(ed["text_tgt"])[:60]
            for j in range(len(changes)):
                if (new and new in after[j]) or (not new and old and old in before[j]):
                    found.add(j + 1)
        if r["addressed"]:
            links[f"C{i}"] = sorted(found)
    return links


def iter_reviewed_pairs(split: str = "re3", root: Path | None = None):
    """(pair, requests) for every document that has annotated review requests."""
    requests = review_requests(root)
    for pair in iter_pairs(split=split, root=root):
        if pair.doc_id in requests:
            yield pair, requests[pair.doc_id]
