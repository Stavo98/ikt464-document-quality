import re
import shutil
import subprocess
from pathlib import Path
from pypdf import PdfReader
from .schema import RevisionPair

MIN_CHARS_PER_PAGE = 40

def needs_ocr(pdf_path) -> bool:
    reader = PdfReader(str(pdf_path))
    if not reader.pages:
        return False
    chars = sum(len(page.extract_text() or "") for page in reader.pages)
    return chars < MIN_CHARS_PER_PAGE * len(reader.pages)

def ensure_ocr(pdf_path) -> Path:
    src = Path(pdf_path)
    if not needs_ocr(src):
        return src
    out = src.with_name(f"{src.stem}_ocr.pdf")
    if out.is_file() and not needs_ocr(out):
        return out
    subprocess.run(
        ["ocrmypdf", "--force-ocr", str(src), str(out)],
        check=True
    )
    return out

# Page furniture that changes on every reprint and is not document content:
# "Page 1 of\n3" / "2 of 48" footers and "04/08/2024 02:10 PM user" print stamps.
PAGE_FOOTER_RE = re.compile(r"^\s*(Page )?\d+ of\s*\n?\s*\d+\s*$", re.M | re.I)
RUNNING_HEADER_SHARE = 0.5  # a line on at least this share of pages is a running header/footer
PRINT_STAMP_RE = re.compile(r"^\s*\d{1,2}/\d{1,2}/\d{4} \d{1,2}:\d{2} [AP]M(\s+\S+)?\s*$", re.M)


def strip_page_noise(text: str) -> str:
    text = PAGE_FOOTER_RE.sub("", text)
    text = PRINT_STAMP_RE.sub("", text)
    return re.sub(r"\n{2,}", "\n", text).strip()


def _strip_running_lines(pages: list[str]) -> list[str]:
    """Drop lines that repeat on most pages ("APPROVED FOR PUBLIC RELEASE", "NASA-STD-5006A W/CHANGE 2")."""
    if len(pages) < 4:
        return pages
    counts: dict[str, int] = {}
    for page in pages:
        for line in {l.strip() for l in page.splitlines() if l.strip()}:
            counts[line] = counts.get(line, 0) + 1
    running = {l for l, n in counts.items() if n >= RUNNING_HEADER_SHARE * len(pages)}
    if not running:
        return pages
    return [
        re.sub(r"\n{2,}", "\n", "\n".join(l for l in page.splitlines() if l.strip() not in running)).strip()
        for page in pages
    ]


def _pages(reader: PdfReader) -> list[str]:
    return _strip_running_lines([strip_page_noise(page.extract_text() or "") for page in reader.pages])


def with_page_markers(pages: list[str]) -> str:
    """Text with PAGE N headings, for prompts where the model should cite pages."""
    return "\n\n".join(f"PAGE {i}\n{t}" for i, t in enumerate(pages, start=1) if t)


def page_of(pages: list[str], span: str) -> int | None:
    """1-based page that contains the start of span, if any."""
    probe = span.strip()[:60]
    if not probe:
        return None
    return next((i for i, t in enumerate(pages, start=1) if probe in t), None)


def pair_from_pdf(before_pdf, after_pdf) -> RevisionPair:
    """before_pdf may be None for a first draft with no previous revision.

    before/after hold the plain text without PAGE markers, so a sentence that
    moves across a page break is not reported as a change. The per-page text
    is kept in raw for page lookups.
    """
    after_path = ensure_ocr(after_pdf)
    after_pages = _pages(PdfReader(str(after_path)))
    before_pages: list[str] = []
    if before_pdf is not None:
        before_pages = _pages(PdfReader(str(ensure_ocr(before_pdf))))
    return RevisionPair(
        doc_id=after_path.stem,
        revision_depth=1 if before_pdf is not None else 0,
        before="\n".join(t for t in before_pages if t),
        after="\n".join(t for t in after_pages if t),
        iterater_intent=None,
        quality_label="unknown",
        split="pdf",
        raw={
            "before_pdf": str(before_pdf) if before_pdf is not None else None,
            "after_pdf": str(after_pdf),
            "before_pages": before_pages,
            "after_pages": after_pages,
        },
    )
