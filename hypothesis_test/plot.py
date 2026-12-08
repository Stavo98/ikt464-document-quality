"""Throwaway: charts (PNG) and CSV tables from finished runs.

Usage:
  .venv/bin/python hypothesis_test/plot.py                 newest finished run folder
  .venv/bin/python hypothesis_test/plot.py DIR             one run folder
  .venv/bin/python hypothesis_test/plot.py DIR DIR ...     also a comparison chart across runs

Writes into each run folder (in a "plots" subfolder):
  labels.png     share of keep / edit / revert, with vs without reviewer comments
  per_paper.png  per document: change in keep share when comments are added
  comments.png   what the model said about addressed vs not addressed comments
  comments_prev_vs_noprev.png   the same, with vs without the previous revision
                 (folders from the previous-revision test)
  deficiencies_withcomments.png   unaddressed comments caught, and problems the model
                 reported itself (own vs copied comments) - previous-revision test only
  deficiencies_nocomments.png   deficiency test (no comments): problems the model raised
                 with vs without the previous revision, by section and per paper
  findings.csv   previous-revision and deficiency tests: one row per reported problem
  labels.csv    one row per change: label with and without comments
  comments.csv   one row per comment: model status, expected status, cited change
With several folders, also hypothesis_test/runs/compare.png.

Uses the same parsing and scoring as tally.py.
"""

import csv
import sys
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, str(Path(__file__).parent))
from tally import (  # noqa: E402
    COMMENT_VARIANTS, FINDING_SECTIONS, POSITIVE, deficiencies, finished_folders, is_correct, mcnemar_p, positive, read_folder,
    score,
)

# Reference palette from the dataviz guide (light mode): categorical slots 1-3 in fixed order
SERIES = ["#2a78d6", "#eb6834", "#1baf7a"]  # blue, orange, aqua
MISSING = "#b5b4ae"  # neutral grey for "no answer" - not a data category
SURFACE = "#fcfcfb"
TEXT = "#0b0b0b"
TEXT_2 = "#52514e"
GRID = "#e4e3df"

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "text.color": TEXT, "axes.labelcolor": TEXT_2, "xtick.color": TEXT_2, "ytick.color": TEXT,
    "axes.edgecolor": GRID, "font.size": 10, "axes.titlesize": 12, "axes.titleweight": "bold",
    "axes.titlelocation": "left", "axes.spines.top": False, "axes.spines.right": False,
})


def _style(ax, grid_axis="x"):
    ax.grid(axis=grid_axis, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)


def _stacked(ax, rows: list[str], parts: list[str], values: list[list[int]], colors: list[str]):
    """100% stacked horizontal bars; a percentage label inside each segment wide enough for it."""
    for y, vals in enumerate(values):
        total = sum(vals) or 1
        left = 0.0
        for part, v, color in zip(parts, vals, colors):
            w = 100 * v / total
            # 2px surface-coloured edge = the gap between adjacent segments
            ax.barh(y, w, left=left, height=0.5, color=color, edgecolor=SURFACE, linewidth=2)
            if w >= 7:
                ax.text(left + w / 2, y, f"{w:.0f}%", ha="center", va="center",
                        color=TEXT if color == MISSING else "white", fontsize=9, fontweight="bold")
            left += w
        ax.text(101, y, f"n = {total}", va="center", color=TEXT_2, fontsize=9)
    ax.set_yticks(range(len(rows)), rows)
    ax.invert_yaxis()
    ax.set_xlim(0, 112)
    ax.set_xticks([0, 25, 50, 75, 100], ["0%", "25%", "50%", "75%", "100%"])
    ax.legend([plt.Rectangle((0, 0), 1, 1, color=c) for c in colors], parts, ncol=len(parts),
              frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0), handlelength=1, fontsize=9)
    _style(ax)


def plot_labels(rows: dict, out: Path, title: str):
    parts = ["keep", "edit", "revert", "not reviewed / invalid"]
    variants = [v for v in ("comments", "nocomments") if any(r["variant"] == v for r in rows.values())]
    if not variants:
        return
    # only documents reviewed successfully in every variant, so both bars cover the same changes
    docs = {r["doc"] for r in rows.values()
            if all(rows.get(f"{r['doc']}_{v}", {}).get("labels") for v in variants)}
    skipped = len({r["doc"] for r in rows.values()}) - len(docs)
    values = []
    for v in variants:
        c = Counter(lab for r in rows.values() if r["variant"] == v and r["doc"] in docs
                    for lab in r["labels"].values())
        known = [c["keep"], c["edit"], c["revert"]]
        values.append(known + [sum(c.values()) - sum(known)])
    fig, ax = plt.subplots(figsize=(7.5, 2.9))
    _stacked(ax, ["with comments" if v == "comments" else "without comments" for v in variants],
             parts, values, SERIES + [MISSING])
    ax.set_title(f"Change labels with and without reviewer comments\n", pad=14)
    note = f"{len(docs)} documents reviewed in both variants"
    if skipped:
        note += f" ({skipped} left out: no valid model reply in one variant)"
    fig.text(0.01, 0.06, note, color=TEXT_2, fontsize=8)
    fig.text(0.01, 0.01, title, color=TEXT_2, fontsize=8)
    fig.tight_layout(rect=(0, 0.1, 1, 1))  # room for the two footnote lines
    fig.savefig(out / "labels.png", dpi=150)
    plt.close(fig)


def plot_per_paper(rows: dict, out: Path, title: str):
    diffs = []
    for doc in sorted({r["doc"] for r in rows.values()}):
        a, b = rows.get(f"{doc}_comments"), rows.get(f"{doc}_nocomments")
        if not (a and b and a["labels"] and b["labels"]):
            continue
        keep = lambda r: 100 * sum(l == "keep" for l in r["labels"].values()) / len(r["labels"])
        diffs.append((keep(a) - keep(b), doc))
    if not diffs:
        return
    diffs.sort()
    fig, ax = plt.subplots(figsize=(7.5, max(2.5, 0.22 * len(diffs) + 1.2)))
    ys = range(len(diffs))
    ax.axvline(0, color=TEXT_2, linewidth=1)
    ax.hlines(ys, 0, [d for d, _ in diffs], color=GRID, linewidth=1)
    ax.scatter([d for d, _ in diffs], ys, s=36, color=SERIES[0], edgecolor=SURFACE, linewidth=1.5, zorder=3)
    ax.set_yticks(list(ys), [doc for _, doc in diffs], fontsize=8)
    ax.set_xlabel("percentage points (keep share with comments − without)")
    more = sum(d > 0 for d, _ in diffs)
    less = sum(d < 0 for d, _ in diffs)
    ax.set_title(f"Effect of comments on accepting changes, per document\n", pad=6)
    ax.text(0, 1.0, f"{more} documents keep more with comments, {less} keep less, "
                    f"{len(diffs) - more - less} unchanged", transform=ax.transAxes, color=TEXT_2, fontsize=9,
            va="bottom")
    _style(ax)
    fig.text(0.01, 0.005, title, color=TEXT_2, fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "per_paper.png", dpi=150)
    plt.close(fig)


def plot_comments(rows: dict, out: Path, title: str):
    parts = ["said handled", "said ignored", "other / not reviewed"]
    groups = {"addressed": Counter(), "not addressed": Counter()}
    for r in rows.values():
        if r["variant"] != "comments" or not r["key"]:
            continue
        for i, it in enumerate(r["items"], start=1):
            accepted = r["key"].get(f"C{i}")
            if not accepted:
                continue
            group = "addressed" if any(a in POSITIVE for a in accepted) else "not addressed"
            st = it["status"]
            groups[group][parts[0] if positive(st) else parts[1] if st == "ignored" else parts[2]] += 1
    if not any(groups.values()):
        return
    fig, ax = plt.subplots(figsize=(7.5, 2.9))
    _stacked(ax, list(groups), parts, [[g[p] for p in parts] for g in groups.values()], SERIES[:2] + [MISSING])
    s = score(rows)
    ax.set_title("What the model said about each reviewer comment\n", pad=14)
    ax.set_ylabel("according to the annotators,\nthe comment was", fontsize=8)
    fig.text(0.01, 0.06, f"status accuracy {s['correct']}/{s['total']} "
                         f"({100 * s['correct'] / max(1, s['total']):.0f}%), {s['over']} over-claims, "
                         f"{s['under']} under-claims", color=TEXT_2, fontsize=8)
    fig.text(0.01, 0.01, title, color=TEXT_2, fontsize=8)
    fig.tight_layout(rect=(0, 0.1, 1, 1))  # room for the two footnote lines
    fig.savefig(out / "comments.png", dpi=150)
    plt.close(fig)


def plot_prev_noprev(rows: dict, out: Path, title: str):
    """Previous-revision test: the same comments judged with and without the previous revision."""
    parts = ["said handled", "said ignored", "other / not reviewed"]
    labels, values, notes = [], [], []
    for v, name in (("prev", "with previous revision"), ("noprev", "final text only")):
        groups = {"addressed": Counter(), "not addressed": Counter()}
        for r in rows.values():
            if r["variant"] != v or not r["key"]:
                continue
            for i, it in enumerate(r["items"], start=1):
                acc = r["key"].get(f"C{i}")
                if not acc:
                    continue
                st = it["status"]
                group = "addressed" if any(a in POSITIVE for a in acc) else "not addressed"
                groups[group][parts[0] if positive(st) else parts[1] if st == "ignored" else parts[2]] += 1
        for g, c in groups.items():
            labels.append(f"{name}\n{g}")
            values.append([c[p] for p in parts])
        sv = score(rows, v)
        notes.append(f"{name}: {100 * sv['correct'] / max(1, sv['total']):.0f}% correct")
    # paired: the same comment right in only one of the variants
    b = c = 0
    for doc in sorted({r["doc"] for r in rows.values()}):
        a, z = rows.get(f"{doc}_prev"), rows.get(f"{doc}_noprev")
        if a and z and a["key"]:
            for i, (sa, sz) in enumerate(zip(a["statuses"], z["statuses"]), start=1):
                acc = a["key"].get(f"C{i}")
                if acc:
                    b += is_correct(sa, acc) and not is_correct(sz, acc)
                    c += is_correct(sz, acc) and not is_correct(sa, acc)
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    _stacked(ax, labels, parts, values, SERIES[:2] + [MISSING])
    ax.tick_params(axis="y", labelsize=8)
    ax.set_title("Reviewer comments: with vs without the previous revision\n", pad=14)
    fig.text(0.01, 0.09, "   ·   ".join(notes), color=TEXT_2, fontsize=8)
    fig.text(0.01, 0.05, f"paired, same comments: right only with the previous revision {b}, "
                         f"only without {c} (McNemar p = {mcnemar_p(b, c):.3f})", color=TEXT_2, fontsize=8)
    fig.text(0.01, 0.01, title, color=TEXT_2, fontsize=8)
    fig.tight_layout(rect=(0, 0.12, 1, 1))  # room for the three footnote lines
    fig.savefig(out / "comments_prev_vs_noprev.png", dpi=150)
    plt.close(fig)


def plot_deficiencies(rows: dict, out: Path, title: str):
    """Previous-revision test: deficiencies reported with vs without the previous revision."""
    s = deficiencies(rows)
    names = ["with previous\nrevision", "final text\nonly"]
    vs = [s["prev"], s["noprev"]]
    fig, (left, right) = plt.subplots(1, 2, figsize=(9.5, 4.2), gridspec_kw={"width_ratios": [1, 1.1]})

    # left: the known deficiencies (unaddressed comments), caught vs false alarms
    caught = [100 * v["caught"] / max(1, v["unaddressed"]) for v in vs]
    alarm = [100 * v["false_alarm"] / max(1, v["addressed"]) for v in vs]
    for k, (vals, color, off) in enumerate(((caught, SERIES[2], -0.17), (alarm, SERIES[1], 0.17))):
        ys = [y + off for y in range(2)]
        left.barh(ys, vals, height=0.32, color=color, edgecolor=SURFACE, linewidth=2)
        for y, v in zip(ys, vals):
            left.text(v + 1.5, y, f"{v:.0f}%", va="center", fontsize=9)
    left.set_yticks(range(2), names)
    left.invert_yaxis()
    left.set_xlim(0, 100)
    left.set_xticks([0, 25, 50, 75, 100], ["0%", "25%", "50%", "75%", "100%"])
    left.set_xlabel("share of comments the model judged as unfixed", fontsize=8)
    left.set_title("A. Spotting reviewer comments left unfixed", fontsize=10.5, pad=34)
    left.legend([plt.Rectangle((0, 0), 1, 1, color=c) for c in (SERIES[2], SERIES[1])],
                ["unfixed comment correctly flagged (higher = better)",
                 "fixed comment wrongly flagged as unfixed (lower = better)"],
                ncol=1, frameon=False,
                loc="lower left", bbox_to_anchor=(0, 1.0), handlelength=1, fontsize=8)
    _style(left)

    # right: problems the model reported itself, split into own and copied comments
    own = [sum(v["own"].values()) for v in vs]
    copied = [sum(v["all"].values()) - o for v, o in zip(vs, own)]
    right.barh(range(2), own, height=0.5, color=SERIES[0], edgecolor=SURFACE, linewidth=2)
    right.barh(range(2), copied, left=own, height=0.5, color=MISSING, edgecolor=SURFACE, linewidth=2)
    for y in range(2):
        right.text(own[y] / 2, y, str(own[y]), ha="center", va="center", color="white", fontsize=9,
                   fontweight="bold")
        if copied[y] >= max(own + copied) * 0.08:  # too narrow segments get no label
            right.text(own[y] + copied[y] / 2, y, str(copied[y]), ha="center", va="center", fontsize=9,
                       fontweight="bold")
        right.text(own[y] + copied[y] + max(own + copied) * 0.03, y,
                   f"{vs[y]['unplaced']} comment evidence\nquotes not in the paper", va="center", color=TEXT_2, fontsize=8)
    right.set_yticks(range(2), [""] * 2)
    right.invert_yaxis()
    right.set_xlim(0, max(o + c for o, c in zip(own, copied)) * 1.35)
    right.set_xlabel(f"problems listed, summed over {len(s['docs'])} papers", fontsize=8)
    right.set_title("B. Problems the model raised (not verified)", fontsize=10.5, pad=34)
    right.legend([plt.Rectangle((0, 0), 1, 1, color=c) for c in (SERIES[0], MISSING)],
                 ["new problem raised by the model", "reviewer comment restated as a problem"],
                 ncol=1, frameon=False,
                 loc="lower left", bbox_to_anchor=(0, 1.0), handlelength=1, fontsize=8)
    _style(right)

    more = sum(b > a for _, a, b in s["own_per_doc"])
    less = sum(b < a for _, a, b in s["own_per_doc"])
    notes = [f"{len(s['docs'])} papers, same comments in both. B per paper: more new problems from the final text "
             f"in {more}, with the previous revision in {less} (p = {mcnemar_p(more, less):.2f}).", title]
    for k, note in enumerate(reversed(notes)):
        fig.text(0.01, 0.01 + 0.04 * k, note, color=TEXT_2, fontsize=8)
    fig.suptitle("Does the previous revision help the model find deficiencies?", x=0.01, ha="left",
                 fontsize=12, fontweight="bold")
    fig.tight_layout(rect=(0, 0.08, 1, 0.97))  # room for the two footnote lines
    fig.savefig(out / "deficiencies_withcomments.png", dpi=150)
    plt.close(fig)


def plot_deficiencies_nocomments(rows: dict, out: Path, title: str, pair: tuple[str, str] = ("prev-nc", "noprev-nc")):
    """Deficiency test (no comments): problems the model raised with vs without the previous revision.
    pair ("fullprev-nc", "noprev-nc"): full-text test, both variants see the whole final text."""
    full = pair[0] == "fullprev-nc"
    with_label = "full text +\nchanged sentences" if full else "with previous\nrevision"
    with_short = "with the changed sentences" if full else "with previous revision"
    with_more = "the changed sentences" if full else "the previous revision"
    s = deficiencies(rows, pair)
    vs = [s["prev"], s["noprev"]]
    colors = SERIES + ["#8f63d2", "#c9a227"]  # one per review section
    fig, (left, right) = plt.subplots(1, 2, figsize=(9.5, 4.2), gridspec_kw={"width_ratios": [1.4, 1]})

    # left: total problems per variant, split by review section
    totals = [sum(v["all"].values()) for v in vs]
    for y, v in enumerate(vs):
        x = 0
        for sec, color in zip(FINDING_SECTIONS, colors):
            w = v["all"][sec]
            left.barh(y, w, left=x, height=0.5, color=color, edgecolor=SURFACE, linewidth=2)
            if w >= max(totals) * 0.06:
                left.text(x + w / 2, y, str(w), ha="center", va="center", color="white", fontsize=9,
                          fontweight="bold")
            x += w
        left.text(x + max(totals) * 0.02, y, f"{totals[y]} in total",
                  va="center", color=TEXT_2, fontsize=8)
    left.set_yticks(range(2), [with_label, "final text\nonly"])
    left.invert_yaxis()
    left.set_xlim(0, max(totals) * 1.4 or 1)
    left.set_xlabel(f"problems raised by the model, summed over {len(s['docs'])} papers", fontsize=8)
    left.set_title("A. Problems raised, by review section", fontsize=10.5, pad=34)
    left.legend([plt.Rectangle((0, 0), 1, 1, color=c) for c in colors], FINDING_SECTIONS, ncol=3, frameon=False,
                loc="lower left", bbox_to_anchor=(0, 1.0), handlelength=1, fontsize=8)
    _style(left)

    # right: the same paper in both variants, one dot per paper
    pts = [(a, b) for _, a, b in s["own_per_doc"]]
    top = max([a for a, _ in pts] + [b for _, b in pts] + [1]) * 1.08
    right.plot([0, top], [0, top], color=TEXT_2, linewidth=1, linestyle="--")
    right.scatter([a for a, _ in pts], [b for _, b in pts], s=30, color=SERIES[0], edgecolor=SURFACE,
                  linewidth=1.2, zorder=3, alpha=0.85)
    right.set_xlim(-0.04 * top, top)  # small margin so papers with 0 problems stay visible
    right.set_ylim(-0.04 * top, top)
    right.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))  # counts: whole numbers
    right.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    right.set_xlabel(f"problems {with_short}", fontsize=8)
    right.set_ylabel("problems from final text only", fontsize=8)
    more = sum(b > a for a, b in pts)
    less = sum(b < a for a, b in pts)
    right.set_title("B. Per paper", fontsize=10.5, pad=34)
    right.text(0, 1.03, f"above the line: more from the final text only ({more})\nbelow: more with "
                        f"{with_more} ({less})", transform=right.transAxes, color=TEXT_2, fontsize=8, va="bottom")
    _style(right, grid_axis="both")

    fig.text(0.01, 0.05, f"{len(s['docs'])} papers, no reviewer comments in either variant"
                         + (", both see the whole final text" if full else "") + ". Problems are counted, "
                         f"not checked for correctness. Per paper: sign test p = {mcnemar_p(more, less):.2f}.",
             color=TEXT_2, fontsize=8)
    fig.text(0.01, 0.01, title, color=TEXT_2, fontsize=8)
    fig.suptitle(("Do the changed sentences help the model find deficiencies? (full text, no reviewer comments)"
                  if full else "Does the previous revision help the model find deficiencies? (no reviewer comments)"),
                 x=0.01,
                 ha="left", fontsize=12, fontweight="bold")
    fig.tight_layout(rect=(0, 0.08, 1, 0.97))  # room for the two footnote lines
    fig.savefig(out / ("deficiencies_fulltext.png" if full else "deficiencies_nocomments.png"), dpi=150)
    plt.close(fig)


def write_findings_csv(rows: dict, out: Path):
    with (out / "findings.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["document", "variant", "section", "copy_of_comment", "finding"])
        for r in rows.values():
            for it in r.get("findings", []):
                w.writerow([r["doc"], r["variant"], it["section"], "yes" if it["copied"] else "no", it["text"]])


def write_csv(rows: dict, out: Path):
    with (out / "labels.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["document", "change", "label_with_comments", "label_without_comments", "linked_to_a_comment"])
        for doc in sorted({r["doc"] for r in rows.values()}):
            a, b = rows.get(f"{doc}_comments"), rows.get(f"{doc}_nocomments")
            linked = {k for ks in ((a or {}).get("links") or {}).values() for k in ks}
            for n in sorted(set((a or {}).get("labels", {})) | set((b or {}).get("labels", {}))):
                w.writerow([doc, n, (a or {}).get("labels", {}).get(n, ""), (b or {}).get("labels", {}).get(n, ""),
                            "yes" if n in linked else "no"])
    with (out / "comments.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["document", "variant", "comment", "model_status", "expected", "correct", "cited_change",
                    "gold_changes"])
        for r in rows.values():
            if r["variant"] not in COMMENT_VARIANTS:
                continue
            for i, it in enumerate(r["items"], start=1):
                accepted = (r["key"] or {}).get(f"C{i}")
                gold = ((r.get("links") or {}).get(f"C{i}")) or []
                w.writerow([r["doc"], r["variant"], f"C{i}", it["status"], " / ".join(accepted or []),
                            "" if not accepted else ("yes" if is_correct(it["status"], accepted) else "no"),
                            it["change"] or "", " ".join(map(str, gold))])


def plot_compare(folders: list[tuple[Path, dict]], dest: Path):
    names, acc, found = [], [], []
    for root, rows in folders:
        s = score(rows)
        names.append(root.name.split("_", 2)[-1] if root.name[:8].isdigit() else root.name)
        acc.append(100 * s["correct"] / s["total"] if s["total"] else 0)
        found.append(100 * s["found"] / s["gold_n"] if s["gold_n"] else 0)
    # two panels with their own axis instead of two measures on one chart
    fig, axes = plt.subplots(1, 2, figsize=(9, 0.45 * len(names) + 1.6), sharey=True)
    for ax, vals, label in ((axes[0], acc, "status accuracy"), (axes[1], found, "found the right change")):
        ax.barh(range(len(names)), vals, height=0.5, color=SERIES[0])
        for y, v in enumerate(vals):
            ax.text(v + 1, y, f"{v:.0f}%", va="center", fontsize=9)
        ax.set_xlim(0, 110)
        ax.set_title(label, fontsize=11)
        _style(ax)
    axes[0].set_yticks(range(len(names)), names, fontsize=8)
    axes[0].invert_yaxis()
    fig.tight_layout()
    fig.savefig(dest, dpi=150)
    plt.close(fig)


def main():
    args = sys.argv[1:]
    dirs = [Path(a) for a in args] if args else finished_folders()[-1:]
    folders = [(d, rows) for d in dirs if (rows := read_folder(d))]
    if not folders:
        sys.exit("no finished *_review.md files found")
    for root, rows in folders:
        out = root / "plots"
        out.mkdir(exist_ok=True)
        title = f"{root.name} · judge: {next(iter(rows.values()))['model']}"  # folder name carries the seed
        plot_labels(rows, out, title)
        plot_per_paper(rows, out, title)
        plot_comments(rows, out, title)
        if {"prev", "noprev"} <= {r["variant"] for r in rows.values()}:
            plot_prev_noprev(rows, out, title)
            plot_deficiencies(rows, out, title)
            write_findings_csv(rows, out)
        if {"prev-nc", "noprev-nc"} <= {r["variant"] for r in rows.values()}:
            plot_deficiencies_nocomments(rows, out, title)
            write_findings_csv(rows, out)
        if {"fullprev-nc", "noprev-nc"} <= {r["variant"] for r in rows.values()}:
            plot_deficiencies_nocomments(rows, out, title, ("fullprev-nc", "noprev-nc"))
            write_findings_csv(rows, out)
        write_csv(rows, out)
        print("wrote", out)
    if len(folders) > 1:
        dest = folders[0][0].parent / "compare.png"
        plot_compare(folders, dest)
        print("wrote", dest)


if __name__ == "__main__":
    main()
