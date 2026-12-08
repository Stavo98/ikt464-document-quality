"""Run the revision judge on revision pairs and save Markdown reviews.

Default mode reviews plain revision pairs. With --hypothesis (Re3 only) every
document that has annotated review requests is reviewed twice - with and
without those requests as reviewer comments - and the human annotations are
saved as an answer key, so hypothesis_test/tally.py can score the run:

  python -m src.run_judge --dataset re3 --hypothesis --n 42 --out-dir hypothesis_test/runs/re3_qwen

Control run: --shuffle-comments gives every document the review requests of a
different document (fixed by --seed). The output folder name always gets
"_random" and "_seed<N>", and the answer key expects "ignored" for every comment, since none
of them belongs to the document.

Previous-revision test: --variants "prev noprev" reviews each document with its
review requests twice - once with the previous revision (the diff, as in
"comments") and once from the final text only. The output folder name always
gets "prev-vs-noprev_withcomments". Use --candidates 0 --no-verify for a fair comparison:
suggested changes and the per-comment check need a diff, so "noprev" cannot use them.

Deficiency test: --variants "prev-nc noprev-nc" is the same pair without reviewer
comments, so every problem in the review is the model's own. The output folder
name always gets "prev-vs-noprev_nocomments".

Full-text test: --variants "fullprev-nc noprev-nc" gives BOTH variants the whole final
text and the same task (review the draft, list problems), without reviewer comments;
"fullprev-nc" also gets the changed sentences (before and after), so access to the
previous revision is the only difference. The output folder name always gets
"fullprev-vs-noprev_nocomments".
"""

from __future__ import annotations

import argparse
import json
import random
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import judge
from .judge import DEFAULT_CANDIDATES, build_prompt, review_pair


def iter_dataset_pairs(dataset: str, split: str):
    if dataset == "re3":
        from .load_re3 import iter_pairs
        return iter_pairs(split=split)
    if dataset == "iterater":
        from .load_iterater import iter_pairs
        return iter_pairs(split=split)
    raise ValueError(f"unknown dataset {dataset!r}; use 're3' or 'iterater'")


# variant -> what the judge gets: reviewer comments? the previous revision?
VARIANTS = {
    "comments": {"comments": True, "previous": True},
    "nocomments": {"comments": False, "previous": True},
    "prev": {"comments": True, "previous": True},     # previous-revision test: same as "comments"
    "noprev": {"comments": True, "previous": False},  # previous-revision test: final text only
    "prev-nc": {"comments": False, "previous": True},     # deficiency test: no comments, with the diff
    "noprev-nc": {"comments": False, "previous": False},  # deficiency test: no comments, final text only
    # full-text test: whole final text + the changed sentences, same task as noprev-nc
    "fullprev-nc": {"comments": False, "previous": True, "full": True},
}


def _header(doc_id: str, model: str, comments: str, candidates: int = 0, verify: bool = False,
            previous: bool = True, full: bool = False) -> str:
    generated = datetime.now(ZoneInfo("Europe/Oslo")).strftime("%Y-%m-%d %H:%M")
    return (
        f"# Review of {doc_id}\n\n"
        f"- **Document:** {doc_id}\n"
        f"- **Previous revision:** "
        f"{'changed sentences shown, with the full final text' if full else 'shown (diff)' if previous else 'not shown (final text only)'}\n"
        f"- **Comments:** {comments}\n"
        f"- **Suggested changes per comment:** {candidates if candidates else 'off'}\n"
        f"- **Per-comment check:** {'on' if verify else 'off'}\n"
        f"- **Judge model:** {model}\n"
        f"- **Generated:** {generated}\n\n"
    )


def shuffled_sources(doc_ids: list[str], seed: int) -> dict[str, str]:
    """Each document -> a different document whose comments it gets. A random
    cycle, so no document keeps its own comments and every comment set is used
    exactly once."""
    order = list(doc_ids)
    random.Random(seed).shuffle(order)
    return {order[i]: order[(i + 1) % len(order)] for i in range(len(order))}


def run_hypothesis(args, template: str | None, out: Path) -> None:
    """Both variants per reviewed Re3 document, in the folder layout tally.py reads:
    <out>/<doc>_comments/<doc>_review.md, <out>/<doc>_nocomments/<doc>_review.md,
    plus <out>/answer_key.json (statuses) and <out>/gold_links.json (which changes
    address each request)."""
    from .load_re3 import answer_key, comments_markdown, gold_links, iter_reviewed_pairs

    key_path = out / "answer_key.json"
    keys = json.loads(key_path.read_text(encoding="utf-8")) if key_path.exists() else {}
    link_path = out / "gold_links.json"
    links = json.loads(link_path.read_text(encoding="utf-8")) if link_path.exists() else {}
    variants = args.variants.split()
    unknown = set(variants) - set(VARIANTS)
    if unknown:
        raise SystemExit(f"unknown variant(s) {sorted(unknown)}; choose from {list(VARIANTS)}")
    reviewed = list(iter_reviewed_pairs())
    source = {}
    if args.shuffle_comments:
        # donors come from all annotated documents, so this also works with a small --n
        source = shuffled_sources([p.doc_id for p, _ in reviewed], args.seed)
        (out / "comment_sources.json").write_text(json.dumps(
            {"seed": args.seed, "document -> comments taken from": source}, indent=1), encoding="utf-8")
    requests_of = {p.doc_id: r for p, r in reviewed}
    for i, (pair, requests) in enumerate(reviewed):
        if i >= args.n:
            break
        if not args.intent_hint:
            pair = replace(pair, iterater_intent=None)  # keep the variants identical apart from comments
        if args.shuffle_comments:
            requests = requests_of[source[pair.doc_id]]
            comments = comments_markdown(requests)
            # none of these comments belongs to this document: the right answer is always "ignored"
            keys[pair.doc_id] = {c: ["ignored"] for c in answer_key(requests)}
            links[pair.doc_id] = {}
        else:
            comments = comments_markdown(requests)
            keys[pair.doc_id] = answer_key(requests)
            links[pair.doc_id] = gold_links(pair, requests)
        key_path.write_text(json.dumps(keys, indent=1), encoding="utf-8")  # saved as we go
        link_path.write_text(json.dumps(links, indent=1), encoding="utf-8")
        for variant in variants:
            folder = out / f"{pair.doc_id}_{variant}"
            path = folder / f"{pair.doc_id}_review.md"
            if path.exists() and not args.overwrite:
                print("skip", path, "(exists)")  # lets an interrupted run continue
                continue
            given = comments if VARIANTS[variant]["comments"] else None
            # noprev: no previous revision, so judge reviews the final text alone (draft mode)
            doc = pair if VARIANTS[variant]["previous"] else replace(pair, before="")
            full = VARIANTS[variant].get("full", False)  # fullprev-nc: whole final text + changed sentences
            if args.print_prompt:
                review = build_prompt(doc, template=template, comments=given, candidates=args.candidates,
                                      full_text_with_changes=full)
            else:
                review = review_pair(doc, template=template, comments=given, model=args.model,
                                     candidates=args.candidates, verify=not args.no_verify,
                                     full_text_with_changes=full)
            folder.mkdir(parents=True, exist_ok=True)
            if given:
                (folder / f"{pair.doc_id}_comments.md").write_text(given, encoding="utf-8")
            label = "none"
            if given and args.shuffle_comments:
                label = (f"{len(requests)} review requests from a DIFFERENT paper "
                         f"({source[pair.doc_id]}, shuffled control, seed {args.seed})")
            elif given:
                label = f"{len(requests)} review requests from Re3-Sci"
            uses_diff = VARIANTS[variant]["previous"] and not full  # suggestions and the check need the revision task
            header = _header(pair.doc_id, args.model, label, args.candidates if given and uses_diff else 0,
                             bool(given and uses_diff and args.candidates and not args.no_verify),
                             previous=uses_diff, full=full)
            path.write_text(header + review, encoding="utf-8")
            print("wrote", path, flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", choices=("re3", "iterater"), default="re3")
    parser.add_argument("--split", default="train")
    parser.add_argument("--n", type=int, default=1, help="max documents")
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
    parser.add_argument("--model", default=judge.JUDGE_MODEL, help="Hugging Face id of the judge model")
    parser.add_argument("--hypothesis", action="store_true",
                        help="Re3 only: review each annotated document with and without its review "
                             "requests, and save the answer key")
    parser.add_argument("--variants", default="comments nocomments",
                        help="with --hypothesis: any of comments, nocomments, prev, noprev, prev-nc, noprev-nc, fullprev-nc")
    parser.add_argument("--intent-hint", action="store_true",
                        help="include Re3's edit intent as a hint in the prompt (off by default)")
    parser.add_argument("--overwrite", action="store_true", help="redo reviews that already exist")
    parser.add_argument("--candidates", type=int, default=DEFAULT_CANDIDATES,
                        help="likely related changes suggested per comment (0 = off)")
    parser.add_argument("--no-verify", action="store_true",
                        help="do not re-check each comment in its own step (needs --candidates)")
    parser.add_argument("--shuffle-comments", action="store_true",
                        help="control run (with --hypothesis): give each document the review requests of a "
                             "different document; the output folder name gets '_random'")
    parser.add_argument("--seed", type=int, default=0, help="random seed for --shuffle-comments")
    args = parser.parse_args()

    template = args.template or None
    out = Path(args.out_dir)
    if args.shuffle_comments:
        if not args.hypothesis:
            parser.error("--shuffle-comments needs --hypothesis")
        if "random" not in out.name:
            out = out.with_name(out.name + "_random")  # never mistaken for a run with the real comments
        if f"seed{args.seed}" not in out.name:
            out = out.with_name(out.name + f"_seed{args.seed}")  # runs with different seeds sort apart
        print("shuffled control run -> output folder", out, flush=True)
    if "noprev" in args.variants.split() and "prev-vs-noprev" not in out.name:
        out = out.with_name(out.name + "_prev-vs-noprev_withcomments")  # the folder name says which test it is
        print("previous-revision test -> output folder", out, flush=True)
    if "fullprev-nc" in args.variants.split() and "fullprev-vs-noprev" not in out.name:
        out = out.with_name(out.name + "_fullprev-vs-noprev_nocomments")  # checked first: has "nocomments"
        print("full-text test (no comments) -> output folder", out, flush=True)
    if "noprev-nc" in args.variants.split() and not any(w in out.name for w in ("nocomments", "deficiencies")):
        out = out.with_name(out.name + "_prev-vs-noprev_nocomments")
        print("deficiency test (no comments) -> output folder", out, flush=True)
    out.mkdir(parents=True, exist_ok=True)

    if args.hypothesis:
        if args.dataset != "re3":
            parser.error("--hypothesis needs --dataset re3 (only Re3 has annotated review requests)")
        run_hypothesis(args, template, out)
        return

    split = "re3" if args.dataset == "re3" and args.split == "train" else args.split

    for i, pair in enumerate(iter_dataset_pairs(args.dataset, split)):
        if i >= args.n:
            break
        if not args.intent_hint:
            pair = replace(pair, iterater_intent=None)
        prompt = build_prompt(pair, template=template)
        review = prompt if args.print_prompt else review_pair(pair, template=template, model=args.model)
        path = out / f"{pair.doc_id}_d{pair.revision_depth}_review.md"
        path.write_text(_header(pair.doc_id, args.model, "none") + review, encoding="utf-8")
        print("wrote", path)


if __name__ == "__main__":
    main()
