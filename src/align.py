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
    before_idx: int | None = None  # index of the first BEFORE sentence in this row
    after_idx: int | None = None   # index of the first AFTER sentence in this row


def split_sentences(text: str) -> list[str]:
    text = (text or "").strip()
    if not text:
        return []
    return [p.strip() for p in SENT_SPLIT.split(text) if p.strip()]


def _spacing_key(sentence: str) -> str:
    """Comparison key that ignores all whitespace, so PDF extraction artifacts
    ("p aper" vs "paper", extra blank lines) are not reported as changes."""
    return re.sub(r"\s+", "", sentence)


def _row(tag: str, before: str, after: str, bi: int | None = None, ai: int | None = None) -> AlignedSent:
    if tag == "replace" and _spacing_key(before) == _spacing_key(after):
        tag = "equal"
    if tag == "equal":
        ratio = 1.0
    elif before and after:
        ratio = SequenceMatcher(None, before, after).ratio()
    else:
        ratio = 0.0
    return AlignedSent(tag=tag, before=before, after=after, ratio=round(ratio, 3),
                       before_idx=bi, after_idx=ai)


def _expand_replace(a_sents: list[str], b_sents: list[str], a0: int = 0, b0: int = 0) -> list[AlignedSent]:
    """Do not keep one giant replace hunk if we can pair sentences.
    a0/b0 are the document indices of a_sents[0]/b_sents[0]."""
    if len(a_sents) == len(b_sents) and a_sents:
        return [_row("replace", x, y, a0 + k, b0 + k) for k, (x, y) in enumerate(zip(a_sents, b_sents))]

    inner = SequenceMatcher(None, [_spacing_key(s) for s in a_sents], [_spacing_key(s) for s in b_sents], autojunk=False)
    rows: list[AlignedSent] = []
    for tag, i1, i2, j1, j2 in inner.get_opcodes():
        if tag == "equal":
            for k, s in enumerate(a_sents[i1:i2]):
                rows.append(_row("equal", s, s, a0 + i1 + k, b0 + j1 + k))
        elif tag == "delete":
            for k, s in enumerate(a_sents[i1:i2]):
                rows.append(_row("delete", s, "", a0 + i1 + k, None))
        elif tag == "insert":
            for k, s in enumerate(b_sents[j1:j2]):
                rows.append(_row("insert", "", s, None, b0 + j1 + k))
        else:
            a_chunk, b_chunk = a_sents[i1:i2], b_sents[j1:j2]
            if len(a_chunk) == len(b_chunk):
                rows.extend(_row("replace", x, y, a0 + i1 + k, b0 + j1 + k)
                            for k, (x, y) in enumerate(zip(a_chunk, b_chunk)))
            else:
                rows.append(_row("replace", " ".join(a_chunk), " ".join(b_chunk), a0 + i1, b0 + j1))
    return rows


def align_sentences(before: str, after: str) -> list[AlignedSent]:
    # sentence lists keep the same indices as split_sentences (locate.py relies on that);
    # only whitespace is collapsed for display
    a = [re.sub(r"\s+", " ", s) for s in split_sentences(before)]
    b = [re.sub(r"\s+", " ", s) for s in split_sentences(after)]
    rows: list[AlignedSent] = []
    sm = SequenceMatcher(None, [_spacing_key(s) for s in a], [_spacing_key(s) for s in b], autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        a_sents, b_sents = a[i1:i2], b[j1:j2]
        if tag == "replace":
            rows.extend(_expand_replace(a_sents, b_sents, i1, j1))
        elif tag == "equal":
            for k, s in enumerate(a_sents):
                rows.append(_row("equal", s, s, i1 + k, j1 + k))
        elif tag == "delete":
            for k, s in enumerate(a_sents):
                rows.append(_row("delete", s, "", i1 + k, None))
        elif tag == "insert":
            for k, s in enumerate(b_sents):
                rows.append(_row("insert", "", s, None, j1 + k))
    return rows


def changed_only(rows: list[AlignedSent]) -> list[AlignedSent]:
    return [r for r in rows if r.tag != "equal"]
