"""Report figures for the comment hypothesis, across models and shuffle seeds.

Usage:
  .venv/bin/python hypothesis_test/plot_report.py                  all figures below
  .venv/bin/python hypothesis_test/plot_report.py --model Qwen3-8B  only that model's figure
                  (any model folder name, e.g. Qwen2.5-7B-Instruct; seeds without a run are left out)

Writes into hypothesis_test/report_figures/ (each as .png and .pdf):
  comments_8b               8B models: real comments and shuffled comments (seeds 0, 42, 84) together
  comments_8b_real          8B models, real comments only
  comments_8b_seed0/42/84   8B models, shuffled comments with one seed only
  comments_sizes*           Qwen3 4B, 8B, 14B, 30B-A3B: the same set of figures
  comments_8b_keep, comments_sizes_keep   share of changes kept: no comments, real, every seed (no footnote)
  comments_8b_A/_B, comments_sizes_A/_B   panel A (keep increase) or B (said handled) only, no footnote
  prevnoprev_8b(_A), prevnoprev_sizes(_A) previous revision vs final text (no comments); _A: panel A only
  fullprev_8b_A, fullprev_sizes_A         full-text test: whole final text with vs without the changed
                                          sentences (no comments); numbers in fullprev_numbers.csv
  per_model/<model>         one model: real comments and every seed, one row each
  per_model/<model>_keep    one model: share of changes kept, no comments included
  comments_numbers.csv      every number in the figures, with paired test p-values

Per run, from the same parsing as tally.py:
  keep increase   keep share with comments minus keep share without (percentage points),
                  over all changes in documents with a valid reply in both variants;
                  p = exact McNemar test on changes kept in one variant but not the other
  said handled    share of the reviewer comments the model said were fixed, partially
                  implemented or made worse
For shuffled runs every comment belongs to a different paper, so the right share
of "said handled" is 0%. For real comments the annotators' share is shown for reference.
All figures of one kind share the same x axes, so they can be compared side by side.
"""

import argparse
import csv
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, str(Path(__file__).parent))
from plot import GRID, SERIES, SURFACE, TEXT, TEXT_2, _style  # noqa: E402  (same look as plot.py)
from tally import POSITIVE, RUNS, deficiencies, mcnemar_p, positive, read_folder  # noqa: E402

OUT = Path(__file__).parent / "report_figures"
SEEDS = (0, 42, 84)
QUESTION = "Comments and kept changes"  # figure titles: "<QUESTION>: <models>, <condition>"
GROUPS = {
    "comments_8b": ("8B models", [
        ("Granite 4.1 8B", "granite-4.1-8b"),
        ("Ministral 3 8B", "Ministral-3-8B-Instruct-2512-BF16"),
        ("Qwen3 8B", "Qwen3-8B"),
    ]),
    "comments_sizes": ("Qwen3 by size", [
        ("Qwen3 4B", "Qwen3-4B-Instruct-2507"),
        ("Qwen3 8B", "Qwen3-8B"),
        ("Qwen3 14B", "Qwen3-14B"),
        ("Qwen3 30B-A3B", "Qwen3-30B-A3B-Instruct-2507"),
    ]),
}
NOTES = {
    "comments_sizes": "4B and 30B-A3B: Instruct-2507 versions. 8B and 14B: hybrid versions, run with thinking off.",
}
LABELS = {model: label for _, models in GROUPS.values() for label, model in models}


def _complete(d: Path) -> bool:
    return len(list(d.glob("*/*_review.md"))) >= 84


def folder(model: str, seed: int | None) -> Path | None:
    """Newest complete run folder: real comments (seed None) or shuffled with this seed."""
    pattern = f"*_re3_{model}" if seed is None else f"*_re3_random_{model}_seed{seed}"
    found = sorted(d for d in RUNS.glob(pattern) if d.is_dir() and _complete(d))
    return found[-1] if found else None


def measure(root: Path) -> dict:
    rows = read_folder(root)
    kept_c = kept_n = changes = b = c = 0
    for r in rows.values():
        if r["variant"] != "comments":
            continue
        other = rows.get(f"{r['doc']}_nocomments")
        if not (r["labels"] and other and other["labels"]):
            continue  # no valid reply in one of the variants
        for n, lab in r["labels"].items():
            if n not in other["labels"]:
                continue
            changes += 1
            kc, kn = lab == "keep", other["labels"][n] == "keep"
            kept_c += kc
            kept_n += kn
            b += kc and not kn
            c += kn and not kc
    said = annot = total = 0
    for r in rows.values():
        if r["variant"] != "comments" or not r["key"]:
            continue
        for i, status in enumerate(r["statuses"], start=1):
            accepted = r["key"].get(f"C{i}")
            if not accepted:
                continue
            total += 1
            said += positive(status)
            annot += any(a in POSITIVE for a in accepted)
    return {
        "folder": root.name, "changes": changes,
        "keep_with": 100 * kept_c / changes, "keep_without": 100 * kept_n / changes,
        "keep_increase": 100 * (kept_c - kept_n) / changes, "p_keep": mcnemar_p(b, c),
        "comments": total, "said_handled": 100 * said / total, "annotators_handled": 100 * annot / total,
    }


def load(model: str) -> dict:
    """seed (None = real comments) -> measures, for every complete run of this model."""
    return {seed: measure(d) for seed in (None, *SEEDS) if (d := folder(model, seed))}


# One colour per condition, fixed for every figure: categorical slots 1-4 in order (plot.py
# SERIES = slots 1-3; slot 4 from the dataviz reference palette). "No comments" is the
# reference condition, so it is a neutral dark grey, not a series colour.
SLOT4 = "#f2a600"
STYLE = {  # condition -> (colour, marker, legend label); None = real comments, int = shuffle seed
    "none": (TEXT_2, "s", "no comments"),
    None: (SERIES[0], "o", "real comments"),
    0: (SERIES[1], "D", "shuffled, seed 0"),
    42: (SERIES[2], "D", "shuffled, seed 42"),
    84: (SLOT4, "D", "shuffled, seed 84"),
    # previous-revision test (its own figures): slots 1-2 again, with their own legend
    "prev": (SERIES[0], "o", "with previous revision"),
    # full-text test: same slot as "prev" (it is the variant that gets the previous revision)
    "fullprev": (SERIES[0], "o", "full text + changed sentences"),
    "noprev": (SERIES[1], "s", "final text only"),
}
TIE = "#b5b4ae"  # neutral grey: "same number", not a series


ORDER = tuple(STYLE)  # top-to-bottom order of the conditions within a row (and of the legend)


def _dots(ax, rows: list[tuple[str, dict]], key, fmt: str, used: set) -> list[tuple[int, float]]:
    """rows: (label, {condition: value-or-measures}). Each condition of a row gets its own
    line, so dots with nearly the same value never hide each other, and each is labelled
    with its value. Returns (row, y) of every real-comments dot (for the annotator tick)."""
    real_y = []
    for y, (_, conds) in enumerate(rows):
        cs = [c for c in ORDER if c in conds]
        step = min(0.28, 0.76 / max(1, len(cs) - 1))
        for i, c in enumerate(cs):
            yy = y + (i - (len(cs) - 1) / 2) * step
            v = conds[c] if key is None else conds[c][key]
            colour, marker, _ = STYLE[c]
            ax.scatter(v, yy, s=60 if marker == "o" else 52, marker=marker, color=colour,
                       edgecolor=SURFACE, linewidth=1.2, zorder=3)
            ax.annotate(fmt.format(v), (v, yy), xytext=(8, 0), textcoords="offset points", va="center",
                        fontsize=8, color=TEXT if c is None else TEXT_2)
            used.add(c)
            if c is None:
                real_y.append((y, yy))
    return real_y


def _finish(fig, axes, rows, title: str, note: str, used: set, annotators: bool, h: float, stem: Path,
            extra_handles: tuple = ()):
    for ax in axes:
        ax.set_yticks(range(len(rows)), [r[0] for r in rows])
        ax.set_ylim(len(rows) - 0.5, -0.5)
        _style(ax)
        if any(len(conds) > 1 for _, conds in rows):  # rows with several lines: mark where a row ends
            for y in range(len(rows) - 1):
                ax.axhline(y + 0.5, color=GRID, linewidth=0.8, zorder=0)
    handles = [plt.Line2D([], [], marker=STYLE[c][1], linestyle="", markersize=8 if STYLE[c][1] == "o" else 7,
                          color=STYLE[c][0], label=STYLE[c][2])
               for c in ORDER if c in used]
    if annotators:
        handles.append(plt.Line2D([], [], marker="|", linestyle="", markersize=11, markeredgewidth=2, color=TEXT,
                                  label=annotators if isinstance(annotators, str) else "annotators (B)"))
    handles += list(extra_handles)
    # fixed margins in inches, so every figure has the same spacing whatever its height
    fig.subplots_adjust(left=1.45 / fig.get_figwidth(), right=0.97, wspace=0.12,
                        top=1 - 1.05 / h, bottom=((0.95 + 0.17 * note.count("\n")) if note else 0.6) / h)
    fig.suptitle(title, x=0.01, y=1 - 0.12 / h, ha="left", va="top", fontsize=12, fontweight="bold")
    fig.legend(handles=handles, ncol=len(handles), frameon=False, loc="upper left",
               bbox_to_anchor=(0.005, 1 - 0.42 / h), fontsize=9, handletextpad=0.3, columnspacing=1.3)
    if note:
        fig.text(0.01, 0.1 / h, note, color=TEXT_2, fontsize=8, va="bottom")
    stem.parent.mkdir(parents=True, exist_ok=True)
    for ext in ("png", "pdf"):  # not with_suffix: "granite-4.1-8b" would lose ".1-8b"
        fig.savefig(stem.parent / f"{stem.name}.{ext}", dpi=200)
    plt.close(fig)
    print("wrote", stem.parent / f"{stem.name}.png")


def figure(stem: Path, title: str, rows: list[tuple[str, dict]], xlim: tuple, note: str):
    """Effect figure. rows: (label, {condition: measures}), conditions None (real) or a seed."""
    n_lines = max(len(conds) for _, conds in rows)
    h = (0.45 + 0.17 * n_lines) * len(rows) + 2.0
    fig, (left, right) = plt.subplots(1, 2, figsize=(10, h), sharey=True)
    used = set()
    _dots(left, rows, "keep_increase", "{:+.1f}", used)
    for y, yy in _dots(right, rows, "said_handled", "{:.0f}%", used):
        right.scatter(rows[y][1][None]["annotators_handled"], yy, s=110, marker="|", color=TEXT, linewidth=2,
                      zorder=4)
    left.axvline(0, color=TEXT_2, linewidth=1)
    left.set_title("A. Extra changes kept with comments", fontsize=10.5)
    left.set_xlabel("keep share with comments − without (percentage points)")
    left.set_xlim(*xlim)
    right.set_title("B. Comments the model said were handled", fontsize=10.5)
    right.set_xlabel("share of reviewer comments (%)")
    right.set_xlim(0, 100)
    _finish(fig, (left, right), rows, title, note, used, None in used, h, stem)


def increase_figure(stem: Path, title: str, rows: list[tuple[str, dict]], xlim: tuple):
    """Panel A of figure() on its own, without a footnote (the report has the figure text)."""
    n_lines = max(len(conds) for _, conds in rows)
    h = (0.45 + 0.17 * n_lines) * len(rows) + 1.65
    fig, ax = plt.subplots(figsize=(7, h))
    used = set()
    _dots(ax, rows, "keep_increase", "{:+.1f}", used)
    ax.axvline(0, color=TEXT_2, linewidth=1)
    ax.set_xlabel("keep share with comments − without (percentage points)")
    ax.set_xlim(*xlim)
    _finish(fig, (ax,), rows, title, "", used, False, h, stem)


def handled_figure(stem: Path, title: str, rows: list[tuple[str, dict]]):
    """Panel B of figure() on its own, without a footnote (the report has the figure text)."""
    n_lines = max(len(conds) for _, conds in rows)
    h = (0.45 + 0.17 * n_lines) * len(rows) + 1.65
    fig, ax = plt.subplots(figsize=(8, h))  # wider: the legend has five entries
    used = set()
    for y, yy in _dots(ax, rows, "said_handled", "{:.0f}%", used):
        ax.scatter(rows[y][1][None]["annotators_handled"], yy, s=110, marker="|", color=TEXT, linewidth=2,
                   zorder=4)
    ax.set_xlabel("share of reviewer comments the model said were handled (%)")
    ax.set_xlim(0, 100)
    _finish(fig, (ax,), rows, title, "", used, "annotators" if None in used else False, h, stem)


def keep_figure(stem: Path, title: str, rows: list[tuple[str, dict]], xlim: tuple, note: str):
    """Share of changes kept, including the run without comments.
    rows: (label, {condition: keep share %}), conditions "none", None (real) or a seed."""
    n_lines = max(len(conds) for _, conds in rows)
    h = (0.45 + 0.17 * n_lines) * len(rows) + (2.0 if note else 1.65)
    fig, ax = plt.subplots(figsize=(8, h))
    used = set()
    _dots(ax, rows, None, "{:.0f}%", used)
    ax.set_xlabel("share of changes the model kept (%)")
    ax.set_xlim(*xlim)
    _finish(fig, (ax,), rows, title, note, used, False, h, stem)


def make_note(shuffled: bool, extra: str = "", keep: bool = False) -> str:
    note = "42 papers; each model reviews every paper with and without comments."
    if keep:
        note += "\nNo comments: the review without comments from the real-comments run (the same prompt in every run)."
    elif shuffled:
        note += " Shuffled: each paper gets the comments of a different paper, so 0% handled is correct."
    return note + ("\n" + extra if extra else "")


def _cond_label(c) -> str:
    return STYLE[c][2]


def model_figures(model: str, data: dict, xlim: tuple, keep_xlim: tuple):
    name = LABELS.get(model, model)
    shuffled = any(s is not None for s in data)
    figure(OUT / "per_model" / model, f"{QUESTION}: {name}",
           [(_cond_label(s), {s: m}) for s, m in data.items()], xlim, make_note(shuffled))
    rows = [(_cond_label("none"), {"none": data[None]["keep_without"]})] if None in data else []
    rows += [(_cond_label(s), {s: m["keep_with"]}) for s, m in data.items()]
    keep_figure(OUT / "per_model" / f"{model}_keep", f"Share of changes kept: {name}", rows, keep_xlim,
                make_note(shuffled, keep=True))


def xlim_of(datas: list[dict]) -> tuple:
    vals = [m["keep_increase"] for d in datas for m in d.values()]
    return min(0, min(vals)) - 1, max(vals) + 3.5


def keep_xlim_of(datas: list[dict]) -> tuple:
    vals = [v for d in datas for m in d.values() for v in (m["keep_with"], m["keep_without"])]
    return max(0, 10 * (min(vals) // 10) - 5), min(100, max(vals) + 10)


def prev_folder(model: str, full: bool = False) -> Path | None:
    """Newest complete previous-revision test without comments (older runs: "_deficiencies_").
    full: the full-text test (both variants see the whole final text)."""
    pats = ((f"*_re3_fullprev-vs-noprev_nocomments_{model}",) if full else
            (f"*_re3_prev-vs-noprev_nocomments_{model}", f"*_re3_deficiencies_{model}"))
    found = sorted(d for pat in pats for d in RUNS.glob(pat) if d.is_dir() and _complete(d))
    return max(found, key=lambda d: d.name) if found else None


def prev_measure(root: Path, pair: tuple[str, str] = ("prev-nc", "noprev-nc")) -> dict:
    """Problems the model raised itself, with the previous revision vs from the final text
    only - the same counting as tally.py (deficiency_nocomments_section)."""
    s = deficiencies(read_folder(root), pair)
    k = len(s["docs"])
    per_doc = s["own_per_doc"]  # (doc, with previous, final text only)
    more_final = sum(b > a for _, a, b in per_doc)
    more_prev = sum(a > b for _, a, b in per_doc)
    return {
        "folder": root.name, "papers": k,
        "prev": sum(s["prev"]["all"].values()) / k, "noprev": sum(s["noprev"]["all"].values()) / k,
        "more_with_previous": more_prev, "tie": k - more_prev - more_final, "more_from_final_text": more_final,
        "p_sign": mcnemar_p(more_final, more_prev),
    }


def prev_figure(stem: Path, title: str, rows: list[tuple[str, dict]], xlim: tuple, note: str):
    """A: mean problems per paper, both variants. B: per paper, which variant raised more."""
    h = (0.45 + 0.17 * 2) * len(rows) + 2.0
    fig, (left, right) = plt.subplots(1, 2, figsize=(10, h), sharey=True)
    used = set()
    _dots(left, [(label, {"prev": m["prev"], "noprev": m["noprev"]}) for label, m in rows], None, "{:.1f}", used)
    left.set_title("A. Problems raised per paper (mean)", fontsize=10.5)
    left.set_xlabel("problems the model raised itself, per paper")
    left.set_xlim(*xlim)
    parts = [("more_with_previous", STYLE["prev"][0]), ("tie", TIE), ("more_from_final_text", STYLE["noprev"][0])]
    for y, (_, m) in enumerate(rows):
        x0 = 0.0
        for key, colour in parts:
            w = 100 * m[key] / m["papers"]
            right.barh(y, w, left=x0, height=0.42, color=colour, edgecolor=SURFACE, linewidth=2)
            if w >= 8:
                right.text(x0 + w / 2, y, str(m[key]), ha="center", va="center", fontsize=8.5, fontweight="bold",
                           color=TEXT if colour == TIE else "white")
            x0 += w
        p = m["p_sign"]
        right.text(101.5, y, ("p < 0.001" if p < 0.001 else f"p = {p:.2f}") + f"\n{m['papers']} papers",
                   va="center", fontsize=8, color=TEXT_2, linespacing=1.3)
    right.set_title("B. Which raised more problems, per paper", fontsize=10.5)
    right.set_xlabel("share of papers (%); numbers in the bars are papers")
    right.set_xlim(0, 118)
    right.set_xticks([0, 25, 50, 75, 100])
    tie = plt.Line2D([], [], marker="s", linestyle="", markersize=8, color=TIE, label="same number (B)")
    _finish(fig, (left, right), rows, title, note, used, False, h, stem, extra_handles=(tie,))


def prev_mean_figure(stem: Path, title: str, rows: list[tuple[str, dict]], xlim: tuple, with_key: str = "prev"):
    """Panel A of prev_figure on its own, without a footnote (the report has the figure text);
    the row labels say how many papers each mean covers."""
    h = (0.45 + 0.17 * 2) * len(rows) + 1.65
    fig, ax = plt.subplots(figsize=(7, h))
    used = set()
    rows = [(f"{label}\n({m['papers']} papers)", {with_key: m["prev"], "noprev": m["noprev"]}) for label, m in rows]
    _dots(ax, rows, None, "{:.1f}", used)
    ax.set_xlabel("problems the model raised itself, per paper (mean)")
    ax.set_xlim(*xlim)
    _finish(fig, (ax,), rows, title, "", used, False, h, stem)


def fullprev_figures(full: dict, xlim: tuple):
    """Full-text test: both variants see the whole final text; one also gets the changed sentences.
    Panel-A style figures without a footnote, plus the numbers. Groups with a missing model are skipped."""
    table = []
    for name, (group, models) in GROUPS.items():
        stem = name.replace("comments_", "fullprev_")
        if any(m not in full for _, m in models):
            print(f"skip {stem}: no full-text run for", ", ".join(m for _, m in models if m not in full))
            continue
        prev_mean_figure(OUT / f"{stem}_A", f"Problems raised per paper, full text: {group}",
                         [(label, full[m]) for label, m in models], xlim, with_key="fullprev")
        table += [{"figure": stem, "model": label, **full[m]} for label, m in models]
    if table:
        with open(OUT / "fullprev_numbers.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(table[0]))
            w.writeheader()
            for row in table:
                w.writerow({k: round(v, 4) if isinstance(v, float) else v for k, v in row.items()})
        print("wrote", OUT / "fullprev_numbers.csv")


def prev_main():
    data, full = {}, {}
    for _, models in GROUPS.values():
        for _, model in models:
            d = prev_folder(model)
            if not d:
                sys.exit(f"{model}: no complete previous-revision test (no comments)")
            data[model] = prev_measure(d)
            d = prev_folder(model, full=True)
            if d:
                full[model] = prev_measure(d, ("fullprev-nc", "noprev-nc"))
    # one x axis for both tests, so their figures compare directly
    vals = [v for m in (*data.values(), *full.values()) for v in (m["prev"], m["noprev"])]
    xlim = (0, max(vals) * 1.25)
    if full:
        fullprev_figures(full, xlim)
    table = []
    for name, (group, models) in GROUPS.items():
        stem = name.replace("comments_", "prevnoprev_")
        note = ("Each paper reviewed without reviewer comments: once with the previous revision (the model sees "
                "what changed),\nonce from the final text only. Problems: entries in the review's Writing errors, "
                "Meaning changes, Flow,\nTemplate and layout and Other notes sections (counted, not checked "
                "against an answer key). p: sign test over the papers with a valid reply\nin both versions (of 42).")
        if name in NOTES:
            note += "\n" + NOTES[name]
        prev_figure(OUT / stem, f"Previous revision and problems found: {group}",
                    [(label, data[m]) for label, m in models], xlim, note)
        prev_mean_figure(OUT / f"{stem}_A", f"Problems raised per paper: {group}",
                         [(label, data[m]) for label, m in models], xlim)
        table += [{"figure": stem, "model": label, **data[m]} for label, m in models]
    with open(OUT / "prevnoprev_numbers.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(table[0]))
        w.writeheader()
        for row in table:
            w.writerow({k: round(v, 4) if isinstance(v, float) else v for k, v in row.items()})
    print("wrote", OUT / "prevnoprev_numbers.csv")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", help="only the figures of this model (run folder name, e.g. Qwen3-8B)")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    if args.model:
        data = load(args.model)
        if not data:
            sys.exit(f"no complete runs for {args.model}")
        model_figures(args.model, data, xlim_of([data]), keep_xlim_of([data]))
        return

    data = {model: load(model) for _, models in GROUPS.values() for _, model in models}
    for model, d in data.items():
        missing = [("real" if s is None else f"seed {s}") for s in (None, *SEEDS) if s not in d]
        if missing:
            sys.exit(f"{model}: no complete run for {', '.join(missing)}")
    # one axis per measure for every figure, so they compare directly
    xlim, keep_xlim = xlim_of(list(data.values())), keep_xlim_of(list(data.values()))
    table = []
    for name, (group, models) in GROUPS.items():
        extra = NOTES.get(name, "")
        figure(OUT / name, f"{QUESTION}: {group}",
               [(label, {s: data[m][s] for s in (None, *SEEDS)}) for label, m in models], xlim,
               make_note(True, extra))
        figure(OUT / f"{name}_real", f"{QUESTION}: {group}, real comments",
               [(label, {None: data[m][None]}) for label, m in models], xlim, make_note(False, extra))
        for s in SEEDS:
            figure(OUT / f"{name}_seed{s}", f"{QUESTION}: {group}, shuffled comments (seed {s})",
                   [(label, {s: data[m][s]}) for label, m in models], xlim, make_note(True, extra))
        keep_figure(OUT / f"{name}_keep", f"Share of changes kept: {group}",
                    [(label, {"none": data[m][None]["keep_without"],
                              **{s: data[m][s]["keep_with"] for s in (None, *SEEDS)}}) for label, m in models],
                    keep_xlim, "")  # no footnote: the report has the figure text
        increase_figure(OUT / f"{name}_A", f"Extra changes kept with comments: {group}",
                        [(label, {s: data[m][s] for s in (None, *SEEDS)}) for label, m in models], xlim)
        handled_figure(OUT / f"{name}_B", f"Comments the model said were handled: {group}",
                       [(label, {s: data[m][s] for s in (None, *SEEDS)}) for label, m in models])
        for label, m in models:
            for s, meas in data[m].items():
                table.append({"figure": name, "model": label,
                              "comment_setup": "real" if s is None else f"shuffled, seed {s}", **meas})
    for model, d in data.items():
        model_figures(model, d, xlim, keep_xlim)
    with open(OUT / "comments_numbers.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(table[0]))
        w.writeheader()
        for row in table:
            w.writerow({k: round(v, 4) if isinstance(v, float) else v for k, v in row.items()})
    print("wrote", OUT / "comments_numbers.csv")
    prev_main()


if __name__ == "__main__":
    main()
