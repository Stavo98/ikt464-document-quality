"""Run the revision judge on revision pairs and save Markdown reviews."""

from __future__ import annotations

import argparse
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

from .judge import build_prompt, review_pair


def iter_dataset_pairs(dataset: str, split: str):
    if dataset == "re3":
        from .load_re3 import iter_pairs
        return iter_pairs(split=split)
    if dataset == "iterater":
        from .load_iterater import iter_pairs
        return iter_pairs(split=split)
    raise ValueError(f"unknown dataset {dataset!r}; use 're3' or 'iterater'")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", choices=("re3", "iterater"), default="re3")
    parser.add_argument("--split", default="train")
    parser.add_argument("--n", type=int, default=1)
    parser.add_argument("--out-dir", default="data/reviews")
    parser.add_argument(
        "--template",
        default="",
        help="Optional expected section list, e.g. 'Abstract, Intro, Method, Results'",
    )
    parser.add_argument(
        "--print-prompt",
        action="store_true",
        help="Print the prompt instead of pretending a model ran.",
    )
    args = parser.parse_args()

    template = args.template or None
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    split = "re3" if args.dataset == "re3" and args.split == "train" else args.split

    for i, pair in enumerate(iter_dataset_pairs(args.dataset, split)):
        if i >= args.n:
            break
        prompt = build_prompt(pair, template=template)
        review = prompt if args.print_prompt else review_pair(pair, template=template)
        generated = datetime.now(ZoneInfo("Europe/Oslo")).strftime("%Y-%m-%d %H:%M")
        header = (
            f"# Review of {pair.doc_id}\n\n"
            f"- **Document:** {pair.doc_id}\n"
            f"- **Generated:** {generated}\n\n"
        )
        path = out / f"{pair.doc_id}_d{pair.revision_depth}_review.md"
        path.write_text(header + review, encoding="utf-8")
        print("wrote", path)


if __name__ == "__main__":
    main()
