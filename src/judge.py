"""Revision feedback judge.

Looks at sentence-level diffs (and image changes) and returns pointers.
Uses an LLM that answers in JSON; review_render.py turns the answer into
Markdown with a fixed layout and checks it.
"""

from __future__ import annotations

import gc
import json
import re

import torch
from transformers import (
    AutoConfig,
    AutoModelForCausalLM,
    AutoModelForImageTextToText,
    AutoProcessor,
    AutoTokenizer,
)

from .load_pdf import with_page_markers
from .pdf_images import ImageChange, changes_for_prompt
from .review_render import ReviewContext, build_context, render_review
from .schema import RevisionPair

JUDGE_MODEL = "Qwen/Qwen2.5-7B-Instruct"

_name = None
_tokenizer = None  # tokenizer for text-only models, processor for multimodal ones
_model = None
_multimodal = False

LABEL_RULES = """Label rules (mutually exclusive; pick exactly one per change):
- keep: accept AFTER. AFTER is better, or the two are equivalent
  (punctuation, quotes, dashes, spelling variants). "keep" always means keep AFTER.
- revert: restore BEFORE. BEFORE is better in meaning, flow, or layout.
- edit: write a third version. Use only when NEITHER side is acceptable
  (both wrong, or mixed with a real error in AFTER). Do not use edit just
  because AFTER could still be polished; put leftover nits in "issues".
The label MUST match the verdict:
- "after is better" or "equivalent" -> keep
- "before is better" -> revert
- "mixed" -> edit
The change type (replaced/inserted/deleted text) is NOT a label.
Tiny examples:
- colour -> color: keep
- short clear sentence -> longer muddled sentence: revert
- wrong number -> different wrong number: edit
Layout means sentence order, paragraph shape, list vs prose, and template structure.
A paragraph that moved shows up as deleted text plus inserted text; judge the move as layout."""

JSON_RULES = """Reply with ONE JSON object and nothing else: no Markdown, no code fences, no text
before or after it. Use double quotes. Keep each text field to one or two sentences."""

REVISION_SCHEMA = """{
  "summary": "2-4 sentences: did the revision help, hurt, or both?",
  "changes": [
    {"id": 1, "label": "keep | revert | edit",
     "verdict": "after is better | before is better | equivalent | mixed",
     "what_changed": "...", "why": "one line that cites the label rules",
     "restore": "BEFORE text to restore if revert, else empty",
     "suggestion": "new wording if edit, else empty"}
  ],<<COMMENTS>><<IMAGES>>
  "issues": [
    {"category": "flow | writing | meaning | layout | other", "change": 1,
     "issue": "...", "suggestion": "..."}
  ],
  "revert_recommendation": "which changes to revert and why, or empty"
}"""

REVISION_COMMENTS = """
  "comments": [
    {"id": "C1", "status": "fixed | partially implemented | ignored | made worse",
     "change": 1, "image": null, "evidence": "exact quote"}
  ],"""

REVISION_IMAGES = """
  "images": [
    {"id": "I1", "what_changed": "...", "fits_text": "yes | no | unclear", "why": "..."}
  ],"""

REVISION_RULES = """Rules:
- "changes" has exactly one entry per [N] in CHANGED SENTENCES, with the same id. Never add others.
- "issues" lists real remaining problems only; [] is fine. "change" is the [N] it is about, or null.
- Do not rewrite the whole document."""

COMMENT_RULES_REVISION = """- "comments" has exactly one entry per [C#] in REVIEW COMMENTS, with the same id.
- "change" is the [N] that handles the comment, or null. "image" is the [I#] that handles it, or null.
- Any status other than "ignored" needs "evidence": a quote copied word for word from the AFTER
  text of that change, or from that image's DESCRIPTION.
- If nothing in CHANGED SENTENCES or IMAGE CHANGES handles the comment, the status is "ignored"
  and evidence is "". Do not assume a comment was handled just because a reviewer asked for it.
- Text that is the same in BEFORE and AFTER does not show a change."""

IMAGE_RULES_REVISION = """- "images" has exactly one entry per [I#] in IMAGE CHANGES. Never invent image changes.
  "fits_text": does the image change agree with the text (e.g. a date in a header image should
  match the dates in the text)?"""

DRAFT_SCHEMA = """{
  "summary": "2-4 sentences: overall quality of the draft and the most important fixes",<<COMMENTS>><<IMAGES>>
  "issues": [
    {"category": "flow | writing | layout | other", "page": 1,
     "where": "section name or a short quote", "issue": "...", "suggestion": "..."}
  ]
}"""

DRAFT_COMMENTS = """
  "comments": [
    {"id": "C1", "status": "addressed | partially addressed | not addressed",
     "page": 1, "evidence": "exact quote"}
  ],"""

DRAFT_IMAGES = """
  "images": [
    {"id": "I1", "shows": "...", "issue": "..."}
  ],"""

DRAFT_RULES = """Rules:
- There is no previous revision: do not compare versions and do not use keep, revert or edit.
- "issues" lists real problems only; [] is fine. "page" is the PAGE number, or null.
- Do not rewrite the whole document."""

COMMENT_RULES_DRAFT = """- "comments" has exactly one entry per [C#] in REVIEW COMMENTS, with the same id.
- Any status other than "not addressed" needs "evidence": a quote copied word for word from the DRAFT.
  If you cannot quote one, the status is "not addressed" and evidence is ""."""

IMAGE_RULES_DRAFT = """- "images" has exactly one entry per [I#] in IMAGES. "issue" names ONE concrete problem
  (e.g. no figure in the text refers to it, it is unreadable, it contradicts the text) or is "none".
  Logos and page decorations need no figure reference."""

REVISION_SYSTEM = (
    "You are a careful document revision reviewer. You answer with a single JSON object. "
    "Each change gets exactly one label: keep (accept AFTER), revert (restore BEFORE) "
    "or edit (neither side is acceptable), and the label must match the verdict."
)

FIRST_DRAFT_SYSTEM = (
    "You are a careful document reviewer. You answer with a single JSON object. "
    "This is a first draft with no previous revision; review it on its own."
)


def _comments_block(ctx: ReviewContext, target: str) -> str:
    if not ctx.comments:
        return ""
    lines = [f"[{c.id}] {c.commenter}: {c.text}" for c in ctx.comments]
    return f"REVIEW COMMENTS on {target}:\n" + "\n".join(lines) + "\n\n"


def _images_block(ctx: ReviewContext, title: str) -> str:
    block = changes_for_prompt(ctx.images)
    if not block:
        return ""
    return f"{title} (found by pixel comparison; each DESCRIPTION comes from a vision model):\n{block}\n\n"


def _schema(schema: str, ctx: ReviewContext, comments: str, images: str) -> str:
    return (schema
            .replace("<<COMMENTS>>", comments if ctx.comments else "")
            .replace("<<IMAGES>>", images if ctx.images else ""))


def diffs_for_prompt(ctx: ReviewContext) -> str:
    if not ctx.changes:
        return "(no sentence-level changes)"
    return "\n\n".join(
        f"[{c.id}] {c.kind} (similarity {c.similarity}), {c.where}\n"
        f"BEFORE: {c.before or '(none)'}\n"
        f"AFTER:  {c.after or '(none)'}"
        for c in ctx.changes
    )


def _prompt_for(ctx: ReviewContext, template: str | None) -> str:
    template_block = template.strip() if template else "(no template provided)"
    if ctx.draft:
        rules = [DRAFT_RULES]
        if ctx.comments:
            rules.append(COMMENT_RULES_DRAFT)
        if ctx.images:
            rules.append(IMAGE_RULES_DRAFT)
        pages = (ctx.pair.raw or {}).get("after_pages")
        return (
            "You review the first draft of a document.\n\n"
            f"{JSON_RULES}\n\nJSON schema:\n{_schema(DRAFT_SCHEMA, ctx, DRAFT_COMMENTS, DRAFT_IMAGES)}\n\n"
            + "\n".join(rules) + "\n\n"
            f"{_comments_block(ctx, 'this draft')}"
            f"Document id: {ctx.pair.doc_id}\n\n"
            f"TEMPLATE:\n{template_block}\n\n"
            f"DRAFT:\n{with_page_markers(pages) if pages else ctx.pair.after}\n\n"
            f"{_images_block(ctx, 'IMAGES')}"
        )
    rules = [REVISION_RULES]
    if ctx.comments:
        rules.append(COMMENT_RULES_REVISION)
    if ctx.images:
        rules.append(IMAGE_RULES_REVISION)
    return (
        "You review a document revision by comparing BEFORE (previous revision) with AFTER (current draft).\n"
        "For every change: say what changed, whether AFTER is better, equivalent, worse or mixed, "
        "and give it a label.\n\n"
        f"{LABEL_RULES}\n\n{JSON_RULES}\n\n"
        f"JSON schema:\n{_schema(REVISION_SCHEMA, ctx, REVISION_COMMENTS, REVISION_IMAGES)}\n\n"
        + "\n".join(rules) + "\n\n"
        f"{_comments_block(ctx, 'the BEFORE version')}"
        f"Document id: {ctx.pair.doc_id}\n"
        f"IteraTeR intent (weak hint): {ctx.pair.iterater_intent}\n\n"
        f"TEMPLATE:\n{template_block}\n\n"
        f"CHANGED SENTENCES:\n{diffs_for_prompt(ctx)}\n\n"
        f"{_images_block(ctx, 'IMAGE CHANGES')}"
    )


def build_prompt(
    pair: RevisionPair,
    template: str | None,
    comments: str | None = None,
    images: list[ImageChange] | None = None,
) -> str:
    return _prompt_for(build_context(pair, comments, images), template)


def unload() -> None:
    global _name, _tokenizer, _model
    _name = _tokenizer = _model = None
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def _load(name: str | None = None):
    """Load the judge. Text-only models (…ForCausalLM) use a tokenizer; multimodal
    ones (Qwen3.5, Gemma 4, Mistral 3, …) load through their processor and are
    only given text here."""
    global _name, _tokenizer, _model, _multimodal
    name = name or JUDGE_MODEL
    if _model is not None and _name == name:
        return _tokenizer, _model
    unload()
    arch = (AutoConfig.from_pretrained(name).architectures or [""])[0]
    _multimodal = not arch.endswith("ForCausalLM")
    if _multimodal:
        _tokenizer = AutoProcessor.from_pretrained(name)
        _model = AutoModelForImageTextToText.from_pretrained(name, dtype=torch.bfloat16, device_map="auto")
    else:
        _tokenizer = AutoTokenizer.from_pretrained(name)
        _model = AutoModelForCausalLM.from_pretrained(name, dtype=torch.bfloat16, device_map="auto")
    _name = name
    return _tokenizer, _model


THINK_RE = re.compile(r"<think>.*?</think>", re.S)


def call_model(prompt: str, system: str = REVISION_SYSTEM, model_name: str | None = None) -> str:
    tokenizer, model = _load(model_name)
    if _multimodal:  # processors expect typed content parts
        messages = [
            {"role": "system", "content": [{"type": "text", "text": system}]},
            {"role": "user", "content": [{"type": "text", "text": prompt}]},
        ]
    else:
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ]
    # enable_thinking=False turns off reasoning blocks in models that have them
    # (Qwen3.x and others); templates without the flag ignore it
    inputs = tokenizer.apply_chat_template(
        messages,
        add_generation_prompt=True,
        tokenize=True,
        return_dict=True,
        return_tensors="pt",
        enable_thinking=False,
    ).to(model.device)
    out = model.generate(
        **inputs,
        max_new_tokens=10000,
        do_sample=False,
    )
    new_tokens = out[0, inputs["input_ids"].shape[1] :]
    text = tokenizer.decode(new_tokens, skip_special_tokens=True)
    return THINK_RE.sub("", text).strip()


# repairs for common slips, tried in order: trailing commas before } or ],
# and notes written after a string value: "evidence": "..." (not present ...),
_TRAILING_COMMA = (re.compile(r",\s*([}\]])"), r"\1")
_NOTE_AFTER_STRING = (re.compile(r'("(?:[^"\\]|\\.)*")[ \t]*\([^()\n]*\)"?(?=\s*[,}\]\n])'), r"\1")


def parse_json(text: str) -> dict | None:
    """First JSON object in the reply; tolerates code fences and trailing text.
    A reply that only parses after repair gets "_repaired": True, so the
    review can say so instead of hiding the model's mistake."""
    text = re.sub(r"```(?:json)?", "", text)
    start = text.find("{")
    if start < 0:
        return None
    body = text[start:]
    candidates = [(body, False)]
    fixed = body
    for pattern, repl in (_NOTE_AFTER_STRING, _TRAILING_COMMA):
        fixed = pattern.sub(repl, fixed)
        candidates.append((fixed, True))
    for candidate, repaired in candidates:
        try:
            obj, _ = json.JSONDecoder().raw_decode(candidate)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict):
            return None
        if repaired:
            obj["_repaired"] = True
        return obj
    return None


def review_pair(
    pair: RevisionPair,
    template: str | None,
    comments: str | None = None,
    images: list[ImageChange] | None = None,
    model: str | None = None,
) -> str:
    ctx = build_context(pair, comments, images)
    prompt = _prompt_for(ctx, template)
    system = FIRST_DRAFT_SYSTEM if ctx.draft else REVISION_SYSTEM
    raw = call_model(prompt, system=system, model_name=model)
    data = parse_json(raw)
    if data is None:  # one retry with a reminder
        raw = call_model(prompt + "\nYour previous reply was not valid JSON. Reply with the JSON object only.",
                         system=system, model_name=model)
        data = parse_json(raw)
    return render_review(data, raw, ctx)
