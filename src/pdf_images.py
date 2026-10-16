"""Extract images from PDFs and find what changed between two revisions.

Matching is deterministic (hashes and pixel diffs), so the image table in a
review can be trusted even when the LLM text around it cannot. The vision
model in vision.py only adds descriptions on top.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from pypdf import PdfReader

MIN_SIDE = 32          # skip spacer/1x1 images
DHASH_MATCH = 20       # max Hamming distance (of 64 bits) to call two images the same picture
BLOCK = 8              # pixel diff is measured on BLOCK x BLOCK cells
BLOCK_THRESHOLD = 12   # mean grey-level difference that marks a cell as changed
MAX_ASPECT_CHANGE = 0.15
MAX_MODIFIED = 0.5     # above this share of changed pixels it is a different picture
SCATTERED_MAX = 0.15   # changes spread over the whole image below this share are noise
RESIZE_NOISE = 0.005   # changed share tolerated as resampling noise on a resized image
MAX_SHIFT = 4          # pixels of offset tried when lining up two versions of an image


@dataclass
class PdfImage:
    page: int
    name: str
    image: Image.Image = field(repr=False)
    digest: str
    dhash: int

    @property
    def size(self) -> tuple[int, int]:
        return self.image.size

    @property
    def label(self) -> str:
        w, h = self.size
        return f"page {self.page}, {self.name} ({w}x{h})"


@dataclass
class ImageChange:
    kind: str  # unchanged | moved | resized | noise | modified | added | removed | present
    before: PdfImage | None
    after: PdfImage | None
    changed_ratio: float = 0.0
    bbox: tuple[int, int, int, int] | None = None  # changed region, in AFTER pixels
    diff_path: Path | None = None
    description: str = ""


def _dhash(img: Image.Image) -> int:
    g = np.asarray(img.convert("L").resize((9, 8), Image.Resampling.LANCZOS), dtype=np.int16)
    bits = (g[:, 1:] > g[:, :-1]).flatten()
    return int("".join("1" if b else "0" for b in bits), 2)


def _hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def _similar(b: PdfImage, a: PdfImage) -> bool:
    """Plausibly the same picture: close perceptual hash and aspect ratio."""
    ar_b = b.size[0] / b.size[1]
    ar_a = a.size[0] / a.size[1]
    return _hamming(b.dhash, a.dhash) <= DHASH_MATCH and abs(ar_a / ar_b - 1) <= MAX_ASPECT_CHANGE


def extract_images(pdf_path, min_side: int = MIN_SIDE) -> list[PdfImage]:
    out = []
    for i, page in enumerate(PdfReader(str(pdf_path)).pages, start=1):
        try:
            images = list(page.images)
        except Exception:
            continue
        for im in images:
            try:
                pil = im.image.convert("RGB")
            except Exception:
                continue
            if min(pil.size) < min_side:
                continue
            out.append(PdfImage(
                page=i,
                name=im.name,
                image=pil,
                digest=hashlib.md5(pil.tobytes()).hexdigest(),
                dhash=_dhash(pil),
            ))
    return out


def _align(before: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Bring before to the after size. A few pixels of difference (re-scan,
    re-encode) is padded/cropped rather than stretched, so content stays aligned."""
    w, h = size
    if abs(before.width - w) <= 0.02 * w and abs(before.height - h) <= 0.02 * h:
        canvas = Image.new(before.mode, size, "white")
        canvas.paste(before, (0, 0))
        return canvas
    return before.resize(size, Image.Resampling.LANCZOS)


def is_scattered(change: ImageChange) -> bool:
    """Small share of changed cells spread over most of the image: re-scan or
    compression noise rather than an edit."""
    if change.bbox is None or change.after is None:
        return False
    x0, y0, x1, y1 = change.bbox
    w, h = change.after.size
    return (x1 - x0) * (y1 - y0) > 0.5 * w * h and change.changed_ratio < SCATTERED_MAX


def _is_rescaled(before: tuple[int, int], after: tuple[int, int]) -> bool:
    """Scaled by more than the few pixels a re-scan adds."""
    return abs(before[0] - after[0]) > 0.02 * after[0] or abs(before[1] - after[1]) > 0.02 * after[1]


def _best_shift(b: np.ndarray, a: np.ndarray) -> np.ndarray:
    """Shift b by up to MAX_SHIFT pixels to line up with a. Re-rendered line art
    (forms, tables) is often offset by a pixel or two, which would otherwise look
    like every line changed. Edges uncovered by the shift are filled from a."""
    h, w = a.shape
    m = MAX_SHIFT
    if h <= 4 * m or w <= 4 * m:
        return b
    core = (slice(m, h - m), slice(m, w - m))
    best, best_err = (0, 0), np.abs(a[core] - b[core]).mean()
    for dy in range(-m, m + 1):
        for dx in range(-m, m + 1):
            if dx or dy:
                err = np.abs(a[core] - b[m - dy:h - m - dy, m - dx:w - m - dx]).mean()
                if err < best_err:
                    best, best_err = (dy, dx), err
    if best == (0, 0):
        return b
    dy, dx = best
    shifted = a.copy()
    ys = slice(max(dy, 0), h + min(dy, 0))
    xs = slice(max(dx, 0), w + min(dx, 0))
    shifted[ys, xs] = b[max(-dy, 0):h - max(dy, 0), max(-dx, 0):w - max(dx, 0)]
    return shifted


def _pixel_diff(before: Image.Image, after: Image.Image) -> tuple[float, tuple[int, int, int, int] | None]:
    """Share of BLOCK x BLOCK cells whose mean grey difference exceeds BLOCK_THRESHOLD,
    and the bounding box of those cells. Averaging per block ignores scattered
    compression noise but still catches a few changed characters."""
    a = np.asarray(after.convert("L"), dtype=np.float32)
    b = _best_shift(np.asarray(_align(before, after.size).convert("L"), dtype=np.float32), a)
    h, w = a.shape
    hb, wb = -(-h // BLOCK), -(-w // BLOCK)
    diff = np.zeros((hb * BLOCK, wb * BLOCK), dtype=np.float32)
    diff[:h, :w] = np.abs(a - b)
    blocks = diff.reshape(hb, BLOCK, wb, BLOCK).mean(axis=(1, 3)) > BLOCK_THRESHOLD
    if not blocks.any():
        return 0.0, None
    ys, xs = np.nonzero(blocks)
    bbox = (int(xs.min()) * BLOCK, int(ys.min()) * BLOCK,
            min(w, (int(xs.max()) + 1) * BLOCK), min(h, (int(ys.max()) + 1) * BLOCK))
    return float(blocks.mean()), bbox


def compare_images(before: list[PdfImage], after: list[PdfImage]) -> list[ImageChange]:
    left, right = list(before), list(after)
    changes: list[ImageChange] = []

    def take(b: PdfImage, a: PdfImage) -> bool:
        if b.digest == a.digest:
            change = ImageChange("unchanged" if b.page == a.page else "moved", b, a)
        else:
            ratio, bbox = _pixel_diff(b.image, a.image)
            if ratio > MAX_MODIFIED:
                return False
            change = ImageChange("modified" if ratio > 0 else "unchanged", b, a, ratio, bbox)
            if change.kind == "modified" and is_scattered(change):
                change.kind = "noise"
            if b.size != a.size and _is_rescaled(b.size, a.size) and ratio < RESIZE_NOISE:
                # same picture scaled; a few cells differ only from resampling
                change.kind = "resized"
            elif change.kind == "unchanged" and b.page != a.page:
                change.kind = "moved"
        left.remove(b)
        right.remove(a)
        changes.append(change)
        return True

    # 1. identical pixels, same page first
    for a in list(right):
        same = [b for b in left if b.digest == a.digest]
        if same:
            take(min(same, key=lambda b: abs(b.page - a.page)), a)
    # 2. same slot (page + PDF resource name) that still looks like the same picture
    for a in list(right):
        slot = [b for b in left if b.page == a.page and b.name == a.name and _similar(b, a)]
        if slot:
            take(slot[0], a)
    # 3. most similar picture anywhere, nearest hash first
    for a in list(right):
        candidates = sorted((b for b in left if _similar(b, a)), key=lambda b: _hamming(b.dhash, a.dhash))
        for b in candidates:
            if take(b, a):
                break

    changes += [ImageChange("removed", b, None) for b in left]
    changes += [ImageChange("added", None, a) for a in right]
    order = {"modified": 0, "added": 1, "removed": 2, "resized": 3, "moved": 4, "noise": 5, "unchanged": 6}
    changes.sort(key=lambda c: (order[c.kind], (c.after or c.before).page))
    return changes


def first_draft_images(after: list[PdfImage]) -> list[ImageChange]:
    """Without a previous revision every image is just 'present'."""
    return [ImageChange("present", None, a) for a in after]


def changed_crops(change: ImageChange, pad: int = 24) -> tuple[Image.Image, Image.Image] | None:
    """Before/after crops around the changed region, so small text is readable."""
    if change.bbox is None or change.before is None or change.after is None:
        return None
    a = change.after.image
    b = _align(change.before.image, a.size)
    x0, y0, x1, y1 = change.bbox
    box = (max(0, x0 - pad), max(0, y0 - pad), min(a.width, x1 + pad), min(a.height, y1 + pad))
    return b.crop(box), a.crop(box)


def save_diff(change: ImageChange, out_dir: Path, stem: str) -> Path:
    """Side-by-side before | after with the changed region boxed in red."""
    out_dir.mkdir(parents=True, exist_ok=True)
    imgs = [x.image.copy() for x in (change.before, change.after) if x is not None]
    if change.bbox is not None and len(imgs) == 2:
        imgs[0] = _align(imgs[0], imgs[1].size)
        for im in imgs:
            ImageDraw.Draw(im).rectangle(change.bbox, outline=(220, 0, 0), width=3)
    gap = 12
    w = sum(im.width for im in imgs) + gap * (len(imgs) - 1)
    h = max(im.height for im in imgs)
    sheet = Image.new("RGB", (w, h), "white")
    x = 0
    for im in imgs:
        sheet.paste(im, (x, 0))
        x += im.width + gap
    path = out_dir / f"{stem}.png"
    sheet.save(path)
    change.diff_path = path
    return path


def prompt_images(changes: list[ImageChange]) -> list[ImageChange]:
    """The images shown to the judge, in [I#] order (I1 = first)."""
    return [c for c in changes if c.kind not in ("unchanged", "noise")]


def changes_for_prompt(changes: list[ImageChange]) -> str:
    """Numbered [I#] blocks for the judge prompt. Unchanged images are left out."""
    blocks = []
    for n, c in enumerate(prompt_images(changes), start=1):
        if c.kind == "modified":
            where = f"{c.after.label}; {c.changed_ratio:.1%} of pixels changed in region {c.bbox}"
        elif c.kind in ("resized", "moved"):
            where = f"{c.before.label} -> {c.after.label}"
        elif c.kind == "present":
            where = c.after.label
        else:
            where = (c.after or c.before).label
        blocks.append(f"[I{n} {c.kind}] {where}\nDESCRIPTION: {c.description or '(no description)'}")
    return "\n\n".join(blocks)


def changes_to_markdown(changes: list[ImageChange], rel_to: Path) -> str:
    """Deterministic image table for the review file."""
    if not changes:
        return "## Image comparison\n\n_No images found._\n"
    rows = ["## Image comparison", "",
            "| Status | Before | After | Changed pixels | Diff |",
            "|---|---|---|---|---|"]
    for c in changes:
        before = c.before.label if c.before else "—"
        after = c.after.label if c.after else "—"
        ratio = f"{c.changed_ratio:.2%}" if c.kind in ("modified", "noise") else "—"
        diff = f"[view]({c.diff_path.relative_to(rel_to).as_posix().replace(' ', '%20')})" if c.diff_path else "—"
        rows.append(f"| {c.kind} | {before} | {after} | {ratio} | {diff} |")
    described = [c for c in changes if c.description]
    if described:
        rows += ["", "### Image descriptions", ""]
        for c in described:
            rows.append(f"- **{c.kind}, {(c.after or c.before).label}:** {c.description}")
    return "\n".join(rows) + "\n"
