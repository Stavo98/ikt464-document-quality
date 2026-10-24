from __future__ import annotations

import argparse
import re
from datetime import datetime
from pathlib import Path

from . import judge
from .judge import review_pair
from .load_pdf import pair_from_pdf
from .pdf_images import (
    ImageChange,
    changes_to_markdown,
    compare_images,
    extract_images,
    first_draft_images,
    save_diff,
)
from .render_markdown import write_pair_markdown


def read_comments(path: str) -> str:
    if not path:
        return ""
    return Path(path).read_text(encoding="utf-8")


def image_changes(before: str | None, after: str, out: Path, doc_id: str) -> list[ImageChange]:
    """Compare images between the two PDFs and save before|after diff sheets."""
    after_images = extract_images(after)
    if before is None:
        changes = first_draft_images(after_images)
    else:
        changes = compare_images(extract_images(before), after_images)
    img_dir = out / f"{doc_id}_images"
    for i, c in enumerate(changes, start=1):
        if c.kind in ("modified", "added", "removed", "resized"):
            src = c.after or c.before
            stem = f"{i:02d}_{c.kind}_p{src.page}_{re.sub(r'[^A-Za-z0-9]+', '_', src.name)}"
            save_diff(c, img_dir, stem)
    return changes


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--before", default="none", help="Previous PDF, or 'none' for a first draft")
    parser.add_argument("--after", required=True, help="Current PDF")
    parser.add_argument("--out-dir", default="data/reviews")
    parser.add_argument("--template", default="")
    parser.add_argument("--diff-only", action="store_true")
    parser.add_argument("--comment", default="", help="Markdown comments on the previous revision version")
    parser.add_argument("--no-images", action="store_true", help="Skip image extraction and comparison")
    parser.add_argument("--no-vision", action="store_true",
                        help="Compare images but do not describe them with the vision model")
    parser.add_argument("--max-images", type=int, default=20, help="Max images to describe with the vision model")
    parser.add_argument("--model", default=judge.JUDGE_MODEL, help="Hugging Face id of the judge (text) model")
    parser.add_argument("--vision-model", default="Qwen/Qwen2.5-VL-7B-Instruct",
                        help="Hugging Face id of the model that describes images")
    parser.add_argument("--candidates", type=int, default=judge.DEFAULT_CANDIDATES,
                        help="likely related changes suggested per comment (0 = off)")
    parser.add_argument("--no-verify", action="store_true",
                        help="do not re-check each comment in its own step (needs --candidates)")
    args = parser.parse_args()
    before = None if args.before.lower() == "none" else args.before

    pair = pair_from_pdf(before, args.after)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    images: list[ImageChange] = []
    if not args.no_images:
        images = image_changes(before, args.after, out, pair.doc_id)

    diff_path = write_pair_markdown(pair, out)
    if images:
        with diff_path.open("a", encoding="utf-8") as f:
            f.write("\n" + changes_to_markdown(images, out))
    print("wrote", diff_path)
    if args.diff_only:
        return

    if images and not args.no_vision:
        from . import vision  # loads torch + the vision model only when needed
        vision.VISION_MODEL = args.vision_model
        vision.describe_changes(images, limit=args.max_images)
        vision.unload()

    comments = ""
    if args.comment:
        comments = Path(args.comment).read_text(encoding="utf-8")

    review = review_pair(pair, template=args.template or None, comments=comments, images=images,
                         model=args.model, candidates=args.candidates, verify=not args.no_verify)
    generated = datetime.now().strftime("%Y-%m-%d %H:%M")
    header = (
        f"# Review of {pair.doc_id}\n\n"
        f"- **Document:** {pair.doc_id}\n"
        f"- **Before PDF:** {before or 'none'}\n"
        f"- **After PDF:** {args.after}\n"
        f"- **Comments:** {args.comment or 'none'}\n"
        f"- **Suggested changes per comment:** {args.candidates if comments and args.candidates else 'off'}\n"
        f"- **Per-comment check:** {'on' if comments and args.candidates and not args.no_verify else 'off'}\n"
        f"- **Judge model:** {args.model}\n"
        f"- **Vision model:** {args.vision_model if images and not args.no_vision else 'none'}\n"
        f"- **Generated:** {generated}\n\n"
    )
    footer = "\n\n" + changes_to_markdown(images, out) if images else ""
    path = out / f"{pair.doc_id}_pdf_review.md"
    path.write_text(header + review + footer, encoding="utf-8")
    print("wrote", path)

if __name__ == "__main__":
    main()
