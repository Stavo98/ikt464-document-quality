"""Where is sentence N? Page, sentence number and section heading.

Locations are computed from sentence indices (from align.py), not by searching
for the text, so repeated text such as identical figure captions cannot point
at the wrong place.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from .align import split_sentences

KNOWN_HEADINGS = re.compile(
    r"^(\d+(\.\d+)*\.?\s+)?(abstract|introduction|related work|background|"
    r"method|methods|methodology|experiments?|results?|discussion|"
    r"conclusions?|references|acknowledge?ments?)$",
    re.I,
)
# "1. Introduction", "2.3. Evaluation Protocol", "3 Results" - but not "19 Dried coolant ..."
NUMBERED_HEADING = re.compile(r"^(\d{1,2}(\.\d+)*\.|\d(\.\d+)*)\s+[A-Z][A-Za-z][A-Za-z ,&()/-]{1,60}$")
DATE_LIKE = re.compile(r"\d{1,4}[/-]\d")
SMALL_WORDS = {"of", "and", "the", "for", "in", "on", "to", "a", "an", "with"}


def is_heading(line: str) -> bool:
    line = line.strip()
    if not 2 <= len(line) <= 70 or DATE_LIKE.search(line):
        return False
    if line.endswith((".", ",", ";", ":")):
        return False
    if KNOWN_HEADINGS.match(line):
        return True
    if NUMBERED_HEADING.match(line) and len(line.split()) <= 9:
        return True
    # short Title Case line without digits: "Technical Background", "REVISION HISTORY"
    words = line.split()
    return (
        len(words) <= 4
        and not any(ch.isdigit() for ch in line)
        and all(w[0].isupper() or w.lower() in SMALL_WORDS for w in words if w[0].isalpha())
        and words[0][0].isupper()
    )


@dataclass
class Location:
    sentence: int | None = None
    total: int = 0
    page: int | None = None
    section: str | None = None

    def __str__(self) -> str:
        parts = []
        if self.page:
            parts.append(f"page {self.page}")
        if self.sentence:
            parts.append(f"sentence {self.sentence}/{self.total}")
        if self.section:
            parts.append(f'section "{self.section}"')
        return ", ".join(parts) or "unknown"


class DocIndex:
    """Sentence offsets, page boundaries and headings for one document.

    text must be the joined page text (see load_pdf.pair_from_pdf), pages the
    per-page text it was joined from, or None for plain-text documents.
    """

    def __init__(self, text: str, pages: list[str] | None = None):
        self.text = text
        self.sentences = split_sentences(text)
        self.offsets: list[int] = []
        cursor = 0
        for s in self.sentences:
            i = text.find(s, cursor)
            i = cursor if i < 0 else i
            self.offsets.append(i)
            cursor = i + len(s)

        # start offset of each non-empty page in the joined text
        self.page_starts: list[tuple[int, int]] = []
        if pages:
            pos = 0
            for number, page in enumerate(pages, start=1):
                if page:
                    self.page_starts.append((pos, number))
                    pos += len(page) + 1  # joined with "\n"

        lines = []
        pos = 0
        for line in text.split("\n"):
            lines.append((pos, line.strip()))
            pos += len(line) + 1
        repeated = {t for t, n in Counter(t for _, t in lines if t).items() if n > 1}  # running headers
        self.headings = [(o, t) for o, t in lines if t not in repeated and is_heading(t)]

    def page_at(self, offset: int) -> int | None:
        page = None
        for start, number in self.page_starts:
            if start > offset:
                break
            page = number
        return page

    def locate(self, idx: int | None) -> Location:
        if idx is None or not 0 <= idx < len(self.sentences):
            return Location(total=len(self.sentences))
        offset = self.offsets[idx]
        section = None
        for o, t in self.headings:
            if o > offset:
                break
            section = t
        return Location(
            sentence=idx + 1,
            total=len(self.sentences),
            page=self.page_at(offset),
            section=section[:60] if section else None,
        )
