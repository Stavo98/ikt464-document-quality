"""Sentence-align before/after text."""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher


SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")


@dataclass
class AlignedSent:
    tag: str  # equal | replace | delete | insert
    before: str
    after: str
    ratio: float


def split_sentences(text: str) -> list[str]:
    text = (text or "").strip()
    if not text:
        return []
    return [p.strip() for p in SENT_SPLIT.split(text) if p.strip()]


def _row(tag: str, before: str, after: str) -> AlignedSent:
    if tag == "equal":
        ratio = 1.0
    elif before and after:
        ratio = SequenceMatcher(None, before, after).ratio()
    else:
        ratio = 0.0
    return AlignedSent(tag=tag, before=before, after=after, ratio=round(ratio, 3))


def _expand_replace(a_sents: list[str], b_sents: list[str]) -> list[AlignedSent]:
    """Do not keep one giant replace hunk if we can pair sentences."""
    if len(a_sents) == len(b_sents) and a_sents:
        return [_row("replace", x, y) for x, y in zip(a_sents, b_sents)]

    inner = SequenceMatcher(None, a_sents, b_sents, autojunk=False)
    rows: list[AlignedSent] = []
    for tag, i1, i2, j1, j2 in inner.get_opcodes():
        if tag == "equal":
            for s in a_sents[i1:i2]:
                rows.append(_row("equal", s, s))
        elif tag == "delete":
            for s in a_sents[i1:i2]:
                rows.append(_row("delete", s, ""))
        elif tag == "insert":
            for s in b_sents[j1:j2]:
                rows.append(_row("insert", "", s))
        else:
            a_chunk, b_chunk = a_sents[i1:i2], b_sents[j1:j2]
            if len(a_chunk) == len(b_chunk):
                rows.extend(_row("replace", x, y) for x, y in zip(a_chunk, b_chunk))
            else:
                rows.append(_row("replace", " ".join(a_chunk), " ".join(b_chunk)))
    return rows


def align_sentences(before: str, after: str) -> list[AlignedSent]:
    a = split_sentences(before)
    b = split_sentences(after)
    rows: list[AlignedSent] = []
    sm = SequenceMatcher(None, a, b, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        a_sents, b_sents = a[i1:i2], b[j1:j2]
        if tag == "replace":
            rows.extend(_expand_replace(a_sents, b_sents))
        elif tag == "equal":
            for s in a_sents:
                rows.append(_row("equal", s, s))
        elif tag == "delete":
            for s in a_sents:
                rows.append(_row("delete", s, ""))
        elif tag == "insert":
            for s in b_sents:
                rows.append(_row("insert", "", s))
    return rows


def changed_only(rows: list[AlignedSent]) -> list[AlignedSent]:
    return [r for r in rows if r.tag != "equal"]
