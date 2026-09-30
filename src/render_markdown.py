"""Write one Markdown file per revision pair."""

from __future__ import annotations

from pathlib import Path

from .align import align_sentences, changed_only
from .schema import RevisionPair


def pair_to_markdown(pair: RevisionPair) -> str:
    changed = changed_only(align_sentences(pair.before, pair.after))
    lines = [
        f"# {pair.doc_id} (depth {pair.revision_depth})",
        "",
        f"- IteraTeR intent: `{pair.iterater_intent}`",
        f"- quality label: `{pair.quality_label}`",
        f"- changed sentences: `{len(changed)}`",
        "",
        "## Changed sentences",
        "",
    ]
    if not changed:
        lines.append("_No sentence-level changes detected._")
        lines.append("")
    else:
        for i, row in enumerate(changed, start=1):
            lines.append(f"### {i}. `{row.tag}` (ratio {row.ratio})")
            lines.append("")
            if row.before:
                lines.append(f"- **Before:** {row.before}")
            if row.after:
                lines.append(f"- **After:** {row.after}")
            lines.append("")

    lines.extend(
        [
            "## Full before",
            "",
            pair.before.strip() or "_empty_",
            "",
            "## Full after",
            "",
            pair.after.strip() or "_empty_",
            "",
        ]
    )
    return "\n".join(lines)


def write_pair_markdown(pair: RevisionPair, out_dir: str | Path) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{pair.doc_id}_d{pair.revision_depth}.md"
    path.write_text(pair_to_markdown(pair), encoding="utf-8")
    return path
