"""Revision feedback judge.

Looks at sentence-level diffs and returns pointers.
Uses LLM.
"""

from __future__ import annotations

from .align import changed_only, align_sentences
from .schema import RevisionPair

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

import re
from .align import changed_only, align_sentences, split_sentences

_tokenizer = None
_model = None

HEADING_RE = re.compile(
    r"^(abstract|introduction|related work|method|methods|methodology|"
    r"experiments?|results?|discussion|conclusion|references|"
    r"chapter\s+\d+|section\s+\d+(\.\d+)*|[0-9]+(\.[0-9]+)*\s+\w+)",
    re.I,
)

ASPECTS = (
    "flow",
    "writing_errors",
    "changed_meaning",
    "template_deviation",
    "other_quality",
)

SYSTEM_PROMPT = """You review a document revision by comparing BEFORE and AFTER.
The AFTER text is the current draft. BEFORE is the previous revision.

Your job is not only to hunt writing errors. For every changed hunk:
1. Say what changed (wording, claim, numbers, structure/layout).
2. Say whether AFTER is better, equivalent, worse, or mixed.
3. Put keep, revert, or edit in the heading using the rules below.
4. If the heading is revert, quote the BEFORE span to restore.
5. Leftover nits in an otherwise better AFTER go under Writing errors, not edit.

Layout means sentence order, paragraph shape, list vs prose, heading-like
openings, and template section structure.

Do not rewrite the whole document.

Reply in GitHub-flavoured Markdown. Use headings, not lowercase tags.
Do not write labels like flow: or writing_errors:.

Label rules (mutually exclusive; pick exactly one; copy the word into the heading):
- keep — accept AFTER. AFTER is better, or the two are equivalent
  (punctuation, quotes, dashes, spelling variants). "keep" always means keep AFTER,
  never keep the original.
- revert — restore BEFORE. BEFORE is better in meaning, flow, or layout.
- edit — write a third version. Use only when NEITHER side is acceptable
  (both wrong, or mixed with a real error in AFTER). Do not use edit just
  because AFTER could still be polished.

The heading MUST match **Before vs after**:
- "After is better" or "equivalent" → keep
- "Before is better" → revert
- "mixed" / both flawed → edit

Forbidden headings: "keep after", "edit after", "keep original".

Tiny examples:
- colour → color → keep
- short clear sentence → longer muddled sentence → revert
- wrong number → different wrong number → edit

## Summary
2-4 sentences. Did the revision help, hurt, or mix both?

## Review comments
One numbered item per reviewer comment from the REVIEW COMMENTS section.
Use the commenter's ## heading as the name.
1. **Commenter:** ... **Comment:** short quote. **Status:** fixed | partially implemented | ignored | made worse. **Where:** change number or section, or "not found".
Do not write "No review comments provided" if any reviewer heading was included.

## Changes
### Change 1 — keep
- **Where:** chapter / sentence from WHERE AFTER
- **What changed:** ...
- **Before vs after:** After is better | Before is better | equivalent | mixed
- **Why this label:** one line that cites the rule above

### Change 2 — revert
...

### Change 3 — edit
...

## Flow
Use a numbered list. One issue per number. Longer documents: one number per place.
1. **Where:** chapter / sentence. **Issue:** ... **Suggestion:** ...
2. ...

## Writing errors
Numbered list, same pattern as Flow.

## Meaning changes
Numbered list, same pattern as Flow.

## Template and layout
Numbered list, same pattern as Flow.

## Other notes
Numbered list if there is more than one note.

Skip any section that does not apply.
If the previous revision is better overall, add:

## Revert recommendation
Which changes to revert, and why.
"""


def build_prompt(pair: RevisionPair, template: str, comments: str | None = None) -> str:
    template_block = template.strip() if template else "(no template provided)"
    comment_block = comments.strip() if comments else "(no review comments)"
    return (
        f"{SYSTEM_PROMPT}\n"
        f"REVIEW COMMENTS on the BEFORE version. Each ## heading is a reviewer.\n"
        f"{comment_block or '(none)'}\n\n"
        f"Document id: {pair.doc_id}\n"
        f"IteraTeR intent (weak hint): {pair.iterater_intent}\n\n"
        f"TEMPLATE:\n{template_block}\n\n"
        f"Compare BEFORE (previous revision) with AFTER (current draft).\n"
        f"For each hunk pick exactly one heading label:\n"
        f"- keep = accept AFTER (AFTER better or equivalent). Never means keep BEFORE.\n"
        f"- revert = restore BEFORE (BEFORE better).\n"
        f"- edit = neither version is acceptable; a third wording is required.\n"
        f"If **Before vs after** says Before is better, the heading is revert, not keep.\n"
        f"If it says After is better or equivalent, the heading is keep, not edit.\n"
        f"edit is not for leftover polish on a better AFTER.\n"
        f"CHANGED SENTENCES:\n{diffs_for_prompt(pair)}\n"
    )


def _load():
    global _tokenizer, _model
    if _model is not None:
        return _tokenizer, _model
    name = "Qwen/Qwen2.5-7B-Instruct"
    _tokenizer = AutoTokenizer.from_pretrained(name)
    _model = AutoModelForCausalLM.from_pretrained(
        name,
        dtype=torch.bfloat16,
        device_map="auto",
    )
    return _tokenizer, _model


def call_model(prompt: str) -> str:
    tokenizer, model = _load()
    messages = [
        {
            "role": "system",
            "content": (
                "You are a careful document revision reviewer. "
                "For each change heading use exactly one of: keep, revert, edit. "
                "keep = accept AFTER; revert = restore BEFORE; "
                "edit = neither side is acceptable. "
                "The heading must match Before vs after."
            ),
        },
        {"role": "user", "content": prompt},
    ]
    text = tokenizer.apply_chat_template(
        messages,
        tokenize=False,
        add_generation_prompt=True,
    )
    inputs = tokenizer(text, return_tensors="pt").to(model.device)
    out = model.generate(
        **inputs,
        max_new_tokens=2000,
        do_sample=False,
    )
    new_tokens = out[0, inputs["input_ids"].shape[1] :]
    return tokenizer.decode(new_tokens, skip_special_tokens=True).strip()


def locate_span(document: str, span: str) -> str:
    if not span or not document:
        return "chapter: unknown; sentence: unknown; page: unknown (plain text)"
    sentences = split_sentences(document)
    sent_idx = next(
        (i + 1 for i, s in enumerate(sentences) if span[:80] in s or s in span),
        None,
    )
    chapter = "unknown"
    before_span = document.find(span[:60]) if span[:60] else -1
    if before_span >= 0:
        headings = [
            ln.strip()
            for ln in document[:before_span].splitlines()
            if HEADING_RE.match(ln.strip())
        ]
        if headings:
            chapter = headings[-1][:80]
    sent_txt = f"{sent_idx}/{len(sentences)}" if sent_idx else "unknown"
    return f"chapter: {chapter}; sentence: {sent_txt}; page: unknown (plain text)"


def diffs_for_prompt(pair: RevisionPair) -> str:
    rows = changed_only(align_sentences(pair.before, pair.after))
    if not rows:
        return "(no sentence-level changes)"
    blocks = []
    for i, row in enumerate(rows, start=1):
        blocks.append(
            f"[{i} {row.tag} ratio={row.ratio}]\n"
            f"WHERE AFTER: {locate_span(pair.after, row.after)}\n"
            f"WHERE BEFORE: {locate_span(pair.before, row.before)}\n"
            f"BEFORE: {row.before or '(none)'}\n"
            f"AFTER:  {row.after or '(none)'}"
        )
    return "\n\n".join(blocks)


def review_pair(pair: RevisionPair, template: str, comments: str | None = None) -> str:
    prompt = build_prompt(pair, template=template, comments=comments)
    return call_model(prompt)
