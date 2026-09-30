from __future__ import annotations

import argparse

from .align import align_sentences, changed_only
from .render_markdown import write_pair_markdown


def _iter_pairs(dataset: str, split: str):
    if dataset == "re3":
        from .load_re3 import iter_pairs
        return iter_pairs(split="re3" if split == "train" else split)
    from .load_iterater import iter_pairs
    return iter_pairs(split=split)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", choices=("re3", "iterater"), default="re3")
    parser.add_argument("--split", default="train")
    parser.add_argument("--n", type=int, default=5)
    parser.add_argument("--out-dir", default="data/samples")
    args = parser.parse_args()

    for i, pair in enumerate(_iter_pairs(args.dataset, args.split)):
        if i >= args.n:
            break
        print("=" * 60)
        print(pair.doc_id, "depth", pair.revision_depth)
        print("intent:", pair.iterater_intent, "label:", pair.quality_label)

        rows = changed_only(align_sentences(pair.before, pair.after))
        print("n_changed", len(rows))
        for row in rows[:8]:
            print(row.tag, row.ratio)
            print("B:", row.before[:160])
            print("A:", row.after[:160])

        if args.out_dir:
            path = write_pair_markdown(pair, args.out_dir)
            print("wrote", path)


if __name__ == "__main__":
    main()