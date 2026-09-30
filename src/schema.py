from dataclasses import dataclass, asdict
from typing import Any


@dataclass
class RevisionPair:
    doc_id: str
    revision_depth: int
    before: str
    after: str
    iterater_intent: str | None
    quality_label: str
    split: str
    raw: dict[str, Any] | None = None

    def to_prompt_after_only(self) -> str:
        return (
            "Judge document quality from the FINAL version only.\n\n"
            f"FINAL:\n{self.after}\n"
        )

    def to_prompt_revision_aware(self) -> str:
        return (
            "Compare the previous and current versions.\n"
            "Did the revision fix problems, introduce problems, both, or neither?\n\n"
            f"BEFORE:\n{self.before}\n\nAFTER:\n{self.after}\n"
        )

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("raw", None)
        return d
