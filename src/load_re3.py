"""Load Re3-Sci document-level v1→v2 pairs from the local dataset tree."""

from __future__ import annotations

import csv
import json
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
