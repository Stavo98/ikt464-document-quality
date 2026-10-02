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

def _page_text(reader: PdfReader) -> str:
    parts = []
    for i, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            parts.append(f"PAGE {i}\n{text}")
    return "\n\n".join(parts)

def pair_from_pdf(before_pdf, after_pdf) -> RevisionPair:
    before_path, after_path = ensure_ocr(before_pdf), ensure_ocr(after_pdf)
    before = _page_text(PdfReader(str(before_path)))
    after = _page_text(PdfReader(str(after_path)))
    return RevisionPair(
        doc_id=after_path.stem,
        revision_depth=1,
        before=before,
        after=after,
        iterater_intent=None,
        quality_label="unknown",
        split="pdf",
    )
