from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from .judge import review_pair
from .load_pdf import pair_from_pdf
from .render_markdown import write_pair_markdown


def read_comments(path: str) -> str:
    if not path:
        return ""
    return Path(path).read_text(encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--before", required=True, help="Previous PDF")
    parser.add_argument("--after", required=True, help="Current PDF")
    parser.add_argument("--out-dir", default="data/reviews")
    parser.add_argument("--template", default="")
    parser.add_argument("--diff-only", action="store_true")
    parser.add_argument("--comment", default="", help="Markdown comments on the previous revision version")
    args = parser.parse_args()

    pair = pair_from_pdf(args.before, args.after)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    diff_path = write_pair_markdown(pair, out)
    print("wrote", diff_path)
    if args.diff_only:
        return

    comments = ""
    if args.comment:
        comments = Path(args.comment).read_text(encoding="utf-8")

    review = review_pair(pair, template=args.template or None, comments=comments)
    generated = datetime.now().strftime("%Y-%m-%d %H:%M")
    header = (
        f"# Review of {pair.doc_id}\n\n"
        f"- **Document:** {pair.doc_id}\n"
        f"- **Before PDF:** {args.before}\n"
        f"- **After PDF:** {args.after}\n"
        f"- **Comments:** {args.comment or 'none'}\n"
        f"- **Generated:** {generated}\n\n"
    )
    path = out / f"{pair.doc_id}_pdf_review.md"
    path.write_text(header + review, encoding="utf-8")
    print("wrote", path)

if __name__ == "__main__":
    main()