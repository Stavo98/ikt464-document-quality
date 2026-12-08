"""Turn the judge's JSON into a Markdown review, and check it.

The model only supplies judgements (labels, verdicts, short texts, evidence
quotes). Everything the code already knows - change numbers, locations,
commenter names, image status - is filled in here, so every review has the
same layout and the model cannot misplace or invent those parts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .align import align_sentences, changed_only
from .linking import candidate_changes, rank_changes
from .locate import DocIndex, Location
from .pdf_images import ImageChange, prompt_images
from .schema import RevisionPair

LABELS = ("keep", "revert", "edit")
VERDICTS = ("after is better", "before is better", "equivalent", "mixed")
VERDICT_LABEL = {"after is better": "keep", "equivalent": "keep", "before is better": "revert", "mixed": "edit"}
REVISION_STATUSES = ("fixed", "partially implemented", "ignored", "made worse")
DRAFT_STATUSES = ("addressed", "partially addressed", "not addressed")
NEGATIVE_STATUSES = ("ignored", "not addressed")
FITS = ("yes", "no", "unclear")
ISSUE_SECTIONS = {
    "flow": "Flow",
    "writing": "Writing errors",
    "meaning": "Meaning changes",
    "layout": "Template and layout",
    "other": "Other notes",
}
DIFF_TYPES = {"replace": "replaced text", "insert": "inserted text", "delete": "deleted text"}


# ---------------------------------------------------------------- inputs

@dataclass
class Comment:
    id: str
    commenter: str
    text: str


def parse_comments(md: str | None) -> list[Comment]:
    """One comment per non-empty line under each '## Name' heading."""
    out: list[Comment] = []
    who = None
    for line in (md or "").splitlines():
        line = line.strip()
        if line.startswith("## "):
            who = line[3:].strip()
        elif line and not line.startswith("#") and who:
            text = re.sub(r"^([-*•]|\d+[.)])\s+", "", line)
            out.append(Comment(f"C{len(out) + 1}", who, text))
    return out


@dataclass
class DiffChange:
    id: int
    kind: str  # replaced text | inserted text | deleted text
    before: str
    after: str
    similarity: float
    where_after: Location
    where_before: Location

    @property
    def where(self) -> Location:
        return self.where_after if self.after else self.where_before


def diff_changes(pair: RevisionPair) -> list[DiffChange]:
    raw = pair.raw or {}
    after_idx = DocIndex(pair.after, raw.get("after_pages"))
    before_idx = DocIndex(pair.before, raw.get("before_pages"))
    return [
        DiffChange(
            id=i,
            kind=DIFF_TYPES[r.tag],
            before=r.before,
            after=r.after,
            similarity=r.ratio,
            where_after=after_idx.locate(r.after_idx),
            where_before=before_idx.locate(r.before_idx),
        )
        for i, r in enumerate(changed_only(align_sentences(pair.before, pair.after)), start=1)
    ]


@dataclass
class ReviewContext:
    pair: RevisionPair
    draft: bool
    changes: list[DiffChange] = field(default_factory=list)
    comments: list[Comment] = field(default_factory=list)
    images: list[ImageChange] = field(default_factory=list)  # in [I#] order
    candidates: dict[str, list[int]] = field(default_factory=dict)  # comment id -> likely change numbers


def build_context(
    pair: RevisionPair, comments: str | None, images: list[ImageChange] | None, candidates: int = 0,
    full_text_with_changes: bool = False,
) -> ReviewContext:
    """candidates > 0 suggests that many likely changes per comment (see linking.py).
    full_text_with_changes: review the whole final text as a draft (same task and output as
    the final-text-only review), with the changed sentences listed as extra information."""
    draft = not pair.before.strip() or full_text_with_changes
    ctx = ReviewContext(
        pair=pair,
        draft=draft,
        changes=diff_changes(pair) if pair.before.strip() else [],
        comments=parse_comments(comments),
        images=prompt_images(images or []),
    )
    if candidates and ctx.changes and not draft:  # suggestions belong to the revision task
        texts = [f"{ch.before} {ch.after}" for ch in ctx.changes]
        ctx.candidates = {c.id: candidate_changes(c.text, texts, candidates) for c in ctx.comments}
    return ctx


# ---------------------------------------------------------------- helpers

def _s(x) -> str:
    return "" if x is None else re.sub(r"\s+", " ", str(x)).strip()


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower().strip(" \"'“”.")


def _int(x) -> int | None:
    try:
        return int(str(x).strip().lstrip("[").rstrip("]"))
    except (TypeError, ValueError):
        return None


def _image_index(x) -> int | None:
    m = re.fullmatch(r"\[?I?(\d+)\]?", _s(x), re.I)
    return int(m.group(1)) if m else None


def _choice(x, options: tuple[str, ...]) -> str | None:
    v = _s(x).lower().rstrip(".")
    return v if v in options else None


def _short(text: str, n: int = 300) -> str:
    text = _s(text)
    return text if len(text) <= n else text[: n - 1] + "…"


def _entries(data: dict, key: str) -> list[dict]:
    v = data.get(key)
    return [e for e in v if isinstance(e, dict)] if isinstance(v, list) else []


def _by_id(entries: list[dict], parse) -> dict:
    out = {}
    for e in entries:
        k = parse(e.get("id"))
        if k is not None and k not in out:
            out[k] = e
    return out


def _image_where(c: ImageChange) -> str:
    if c.before and c.after and c.kind in ("resized", "moved", "modified"):
        return f"{c.before.label} → {c.after.label}" if c.before.label != c.after.label else c.after.label
    return (c.after or c.before).label


# ---------------------------------------------------------------- sections

POSITIVE_STATUSES = ("fixed", "partially implemented", "made worse")


def claimed_changes(entries: dict[str, dict], ctx: ReviewContext) -> dict[int, list[str]]:
    """change number -> comment ids (in comment order) that say this change handles them."""
    order = {c.id: n for n, c in enumerate(ctx.comments)}
    claims: dict[int, list[str]] = {}
    for cid, e in entries.items():
        k = _int(e.get("change"))
        if cid in order and k and 1 <= k <= len(ctx.changes) and _choice(e.get("status"), POSITIVE_STATUSES):
            claims.setdefault(k, []).append(cid)
    return {k: sorted(v, key=order.get) for k, v in claims.items()}


def comment_entries(data: dict) -> dict[str, dict]:
    return _by_id(_entries(data, "comments"), lambda x: _s(x).upper() or None)


def shared_changes(entries: dict[str, dict], ctx: ReviewContext, keepers: dict | None = None) -> dict[str, str]:
    """Comments handled by the same change: one comment keeps the change and the
    others are covered by it. The keeper is the comment the judge said the change
    was made for (keepers: change number -> comment id); without that, the one
    with the highest word overlap, then the earliest. Returns {covered id: keeper id}."""
    order = {c.id: n for n, c in enumerate(ctx.comments)}
    text = {c.id: c.text for c in ctx.comments}
    change_texts = [f"{ch.before} {ch.after}" for ch in ctx.changes]
    covered = {}
    for k, cids in claimed_changes(entries, ctx).items():
        if len(cids) < 2:
            continue
        keeper = _s((keepers or {}).get(str(k))).upper()
        if keeper not in cids:
            score = {cid: dict(rank_changes(text[cid], change_texts)).get(k - 1, 0.0) for cid in cids}
            keeper = max(cids, key=lambda cid: (score[cid], -order[cid]))
        covered.update({cid: keeper for cid in cids if cid != keeper})
    return covered


def _render_comments(data: dict, ctx: ReviewContext, checks: list[str]) -> list[str]:
    statuses = DRAFT_STATUSES if ctx.draft else REVISION_STATUSES
    entries = comment_entries(data)
    covered = {} if ctx.draft else shared_changes(entries, ctx, data.get("_keepers"))
    known = {c.id for c in ctx.comments}
    for k in entries:
        if k not in known:
            checks.append(f"The model answered comment {k}, which does not exist.")
    before_norm = _norm(ctx.pair.before)
    lines = ["## Review comments", ""]
    if data.get("_verified"):
        lines += ["_Each comment was checked in its own step against its suggested changes._", ""]
    for n, c in enumerate(ctx.comments, start=1):
        lines.append(f"{n}. **{c.commenter}:** {c.text}")
        e = entries.get(c.id)
        if e is None:
            lines += ["   - **Status:** not reviewed by the model", ""]
            continue
        status = _choice(e.get("status"), statuses)
        evidence = _s(e.get("evidence")).strip("\"“”")
        problems = []
        if status is None:
            problems.append(f'invalid status "{_s(e.get("status"))}"')
        where = "not found"
        quote_targets: list[str] = []
        if ctx.draft:
            page = _int(e.get("page"))
            if page:
                where = f"page {page}"
            quote_targets = [ctx.pair.after]
        else:
            k = _int(e.get("change"))
            if k is not None:
                if 1 <= k <= len(ctx.changes):
                    ch = ctx.changes[k - 1]
                    where = f"change {k} ({ch.where})"
                    quote_targets = [ch.after]
                else:
                    problems.append(f"change {k} does not exist (the diff has {len(ctx.changes)})")
        img = _image_index(e.get("image"))
        if img is not None:
            if 1 <= img <= len(ctx.images):
                ic = ctx.images[img - 1]
                where = (where + "; " if where != "not found" else "") + f"image I{img} ({ic.kind}, {_image_where(ic)})"
                quote_targets.append(ic.description)
            else:
                problems.append(f"image I{img} does not exist")
                img = None

        if status and status not in NEGATIVE_STATUSES:
            if not evidence:
                if img is None:
                    problems.append(f'status is "{status}" but no evidence quote is given')
            else:
                pool = quote_targets or (
                    [ctx.pair.after] if ctx.draft
                    else [ch.after for ch in ctx.changes] + [i.description for i in ctx.images]
                )
                if not any(_norm(evidence) in _norm(t) for t in pool if t):
                    problems.append("evidence quote not found in "
                                    + ("the referenced change/image" if quote_targets else "the changed text"))
                elif not ctx.draft and _norm(evidence) in before_norm:
                    problems.append("evidence quote also appears in BEFORE, so it does not show a change")

        if c.id in covered:  # same change as an earlier/better-matching comment
            status_text = f"covered by {covered[c.id]}"
            where += f" — same change as {covered[c.id]}"
        else:
            status_text = status or _s(e.get("status")) or "—"
        lines.append(f"   - **Status:** {status_text}")
        lines.append(f"   - **Where:** {where}")
        if ctx.candidates.get(c.id):
            lines.append("   - **Suggested changes:** " + ", ".join(f"[{k}]" for k in ctx.candidates[c.id]))
        lines.append(f'   - **Evidence:** "{evidence}"' if evidence else "   - **Evidence:** none")
        if problems:
            lines.append(f"   - **Check:** {'; '.join(problems)}")
        lines.append("")
    return lines


def _render_changes(data: dict, ctx: ReviewContext, checks: list[str]) -> list[str]:
    entries = _by_id(_entries(data, "changes"), _int)
    for k in entries:
        if not 1 <= k <= len(ctx.changes):
            checks.append(f"The model reviewed change {k}, which does not exist (the diff has {len(ctx.changes)}).")
    lines = ["## Changes", ""]
    if not ctx.changes:
        return lines + ["_No sentence-level changes._", ""]
    for ch in ctx.changes:
        e = entries.get(ch.id)
        label = _choice(e.get("label"), LABELS) if e else None
        verdict = _choice(e.get("verdict"), VERDICTS) if e else None
        heading = label or ("not reviewed" if e is None else f'invalid label "{_s(e.get("label"))}"')
        lines += [f"### Change {ch.id} — {heading}", f"- **Where:** {ch.where}", f"- **Type:** {ch.kind}"]
        if ch.before:
            lines.append(f"- **Before:** {_short(ch.before)}")
        if ch.after:
            lines.append(f"- **After:** {_short(ch.after)}")
        if e is None:
            lines += ["- **Check:** the model did not review this change", ""]
            continue
        lines.append(f"- **What changed:** {_s(e.get('what_changed')) or '—'}")
        lines.append(f"- **Before vs after:** {verdict or _s(e.get('verdict')) or '—'}")
        lines.append(f"- **Why this label:** {_s(e.get('why')) or '—'}")
        if label == "revert" and _s(e.get("restore")):
            lines.append(f'- **Restore:** "{_s(e.get("restore"))}"')
        if label == "edit" and _s(e.get("suggestion")):
            lines.append(f'- **Suggested wording:** "{_s(e.get("suggestion"))}"')
        problems = []
        if label is None:
            problems.append("label must be keep, revert or edit")
        if verdict is None:
            problems.append(f'invalid verdict "{_s(e.get("verdict"))}"')
        if label and verdict and VERDICT_LABEL[verdict] != label:
            problems.append(f'"{verdict}" means {VERDICT_LABEL[verdict]}, not {label}')
        if problems:
            lines.append(f"- **Check:** {'; '.join(problems)}")
        lines.append("")
    return lines


def _render_images(data: dict, ctx: ReviewContext, checks: list[str]) -> list[str]:
    entries = _by_id(_entries(data, "images"), _image_index)
    for k in entries:
        if not 1 <= k <= len(ctx.images):
            checks.append(f"The model discussed image I{k}, which does not exist.")
    lines = ["## Images", ""]
    for n, c in enumerate(ctx.images, start=1):
        e = entries.get(n)
        lines += [f"### Image I{n} — {c.kind}", f"- **Where:** {_image_where(c)}"]
        if e is None:
            lines += ["- **Check:** the model did not review this image", ""]
            continue
        if ctx.draft:
            lines.append(f"- **Shows:** {_s(e.get('shows')) or '—'}")
            lines.append(f"- **Issue:** {_s(e.get('issue')) or 'none'}")
        else:
            fits = _choice(e.get("fits_text"), FITS)
            lines.append(f"- **What changed:** {_s(e.get('what_changed')) or '—'}")
            why = _s(e.get("why"))
            lines.append(f"- **Fits the text:** {fits or _s(e.get('fits_text')) or '—'}" + (f" — {why}" if why else ""))
        lines.append("")
    return lines


def _render_issues(data: dict, ctx: ReviewContext, checks: list[str]) -> list[str]:
    grouped: dict[str, list[str]] = {k: [] for k in ISSUE_SECTIONS}
    for e in _entries(data, "issues"):
        cat = _s(e.get("category")).lower()
        cat = cat if cat in ISSUE_SECTIONS else "other"
        if ctx.draft:
            page = _int(e.get("page"))
            where = ", ".join(x for x in (f"page {page}" if page else "", _s(e.get("where"))) if x) or "—"
        else:
            k = _int(e.get("change"))
            if k is None:
                where = _s(e.get("where")) or "general"
            elif 1 <= k <= len(ctx.changes):
                where = f"change {k} ({ctx.changes[k - 1].where})"
            else:
                checks.append(f"An issue refers to change {k}, which does not exist.")
                where = f"change {k} (does not exist)"
        issue, suggestion = _s(e.get("issue")), _s(e.get("suggestion"))
        if issue:
            grouped[cat].append(f"**Where:** {where}. **Issue:** {issue}" + (f" **Suggestion:** {suggestion}" if suggestion else ""))
    lines: list[str] = []
    for cat, title in ISSUE_SECTIONS.items():
        if ctx.draft and cat == "meaning":
            continue
        lines += [f"## {title}", ""]
        items = grouped[cat]
        lines += [f"{i}. {t}" for i, t in enumerate(items, start=1)] if items else ["_None._"]
        lines.append("")
    return lines


def _render_revert(data: dict, ctx: ReviewContext, labels: dict[int, str], checks: list[str]) -> list[str]:
    text = _s(data.get("revert_recommendation"))
    reverts = [k for k, v in labels.items() if v == "revert"]
    if not text and not reverts:
        return []
    lines = ["## Revert recommendation", "", text or "_The model gave no recommendation._", ""]
    # "change 4", "changes 4, 5, and 7", "changes 4 and 5"
    mentioned = {
        int(n)
        for run in re.findall(r"changes?\s+((?:\d+(?:\s*(?:,|and|&)\s*)*)+)", text, re.I)
        for n in re.findall(r"\d+", run)
    }
    wrong = sorted(k for k in mentioned if labels.get(k) not in (None, "revert"))
    if wrong:
        lines.append("- **Check:** mentions " + ", ".join(f"change {k} (labelled {labels[k]})" for k in wrong))
    if reverts:
        lines.append("- **Changes labelled revert:** " + ", ".join(str(k) for k in reverts))
    return lines + [""]


# ---------------------------------------------------------------- entry point

def render_review(data: dict | None, raw: str, ctx: ReviewContext) -> str:
    if data is None:
        return (
            "## Checks\n\n- **Check:** The model did not return valid JSON, so the review could not be "
            "formatted. Its raw reply is below.\n\n## Raw model reply\n\n" + raw.strip() + "\n"
        )
    checks: list[str] = []
    if data.get("_repaired"):
        checks.append("The model's JSON was malformed and had to be repaired before it could be read.")
    lines = ["## Summary", "", _s(data.get("summary")) or "_No summary._", ""]
    if ctx.comments:
        lines += _render_comments(data, ctx, checks)
    labels: dict[int, str] = {}
    if not ctx.draft:
        lines += _render_changes(data, ctx, checks)
        labels = {
            k: lab for k, e in _by_id(_entries(data, "changes"), _int).items()
            if (lab := _choice(e.get("label"), LABELS))
        }
    if ctx.images:
        lines += _render_images(data, ctx, checks)
    lines += _render_issues(data, ctx, checks)
    if not ctx.draft:
        lines += _render_revert(data, ctx, labels, checks)
    if checks:
        lines += ["## Checks", ""] + [f"- **Check:** {c}" for c in checks] + [""]
    return "\n".join(lines).rstrip() + "\n"
