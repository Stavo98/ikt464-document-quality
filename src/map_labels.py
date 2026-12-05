from .config import INTENT_TO_QUALITY
from .schema import RevisionPair


def _intent(row: dict) -> str | None:
    for key in ("major_intent", "intent", "edit_intent"):
        if row.get(key):
            return str(row[key]).strip().lower()
    edits = row.get("edits") or row.get("edit_actions")
    if isinstance(edits, list) and edits:
        first = edits[0]
        if isinstance(first, dict):
            for key in ("major_intent", "intent"):
                if first.get(key):
                    return str(first[key]).strip().lower()
    return None


def map_quality(intent: str | None) -> str:
    if not intent:
        return "no_quality_change"
    return INTENT_TO_QUALITY.get(intent, "mixed")


def pair_from_row(row: dict, split: str) -> RevisionPair:
    intent = _intent(row)
    return RevisionPair(
        doc_id=str(row.get("doc_id", "")),
        revision_depth=int(row.get("revision_depth") or 0),
        before=row.get("before_revision") or "",
        after=row.get("after_revision") or "",
        iterater_intent=intent,
        quality_label=map_quality(intent),
        split=split,
        raw=dict(row),
    )
