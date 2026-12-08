"""Revision feedback judge.

Looks at sentence-level diffs (and image changes) and returns pointers.
Uses an LLM that answers in JSON; review_render.py turns the answer into
Markdown with a fixed layout and checks it.
"""

from __future__ import annotations

import gc
import json
import os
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
from .review_render import ReviewContext, build_context, claimed_changes, comment_entries, render_review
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

CANDIDATE_RULES = """- After each comment, "likely related changes" lists changes that share words with it, best
  first. Check those first: if one of them handles the comment, give its number as "change" and
  quote its AFTER text. The handling change can also be a different one, or there may be none."""

DEFAULT_CANDIDATES = 5  # suggested changes per comment; 0 turns the hints off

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

# full final text plus the changed sentences: only the first rule differs from DRAFT_RULES
DRAFT_WITH_CHANGES_RULES = DRAFT_RULES.replace(
    "- There is no previous revision: do not compare versions and do not use keep, revert or edit.",
    "- The previous revision is given only as the changed sentences in CHANGES SINCE THE PREVIOUS REVISION\n"
    "  (BEFORE = previous revision, AFTER = this draft). Do not use keep, revert or edit.")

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

FULL_TEXT_WITH_CHANGES_SYSTEM = (
    "You are a careful document reviewer. You answer with a single JSON object. "
    "Review the current draft; the sentences changed since the previous revision are listed after it."
)


def _comments_block(ctx: ReviewContext, target: str) -> str:
    if not ctx.comments:
        return ""
    lines = []
    for c in ctx.comments:
        line = f"[{c.id}] {c.commenter}: {c.text}"
        if ctx.candidates.get(c.id):
            line += " (likely related changes: " + ", ".join(f"[{k}]" for k in ctx.candidates[c.id]) + ")"
        lines.append(line)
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
        # ctx.changes in draft mode: full final text plus the changed sentences (opt-in, see
        # build_context); without them the prompt is exactly the first-draft prompt
        with_changes = bool(ctx.changes)
        rules = [DRAFT_WITH_CHANGES_RULES if with_changes else DRAFT_RULES]
        if ctx.comments:
            rules.append(COMMENT_RULES_DRAFT)
        if ctx.images:
            rules.append(IMAGE_RULES_DRAFT)
        pages = (ctx.pair.raw or {}).get("after_pages")
        changes_block = (f"CHANGES SINCE THE PREVIOUS REVISION:\n{diffs_for_prompt(ctx)}\n\n"
                         if with_changes else "")
        return (
            f"You review the {'current' if with_changes else 'first'} draft of a document.\n\n"
            f"{JSON_RULES}\n\nJSON schema:\n{_schema(DRAFT_SCHEMA, ctx, DRAFT_COMMENTS, DRAFT_IMAGES)}\n\n"
            + "\n".join(rules) + "\n\n"
            f"Document id: {ctx.pair.doc_id}\n\n"
            f"TEMPLATE:\n{template_block}\n\n"
            f"DRAFT:\n{with_page_markers(pages) if pages else ctx.pair.after}\n\n"
            f"{changes_block}"
            f"{_images_block(ctx, 'IMAGES')}"
            # comments after the (long) draft text, plus the full list of ids: with the
            # comments first, the model answered only C1 (the schema example)
            f"{_comments_block(ctx, 'this draft')}"
            + (f'Your JSON must contain one "comments" entry for each of: '
               f'{", ".join(c.id for c in ctx.comments)}.\n' if ctx.comments else "")
        )
    rules = [REVISION_RULES]
    if ctx.comments:
        rules.append(COMMENT_RULES_REVISION)
        if ctx.candidates:
            rules.append(CANDIDATE_RULES)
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
        + (f"IteraTeR intent (weak hint): {ctx.pair.iterater_intent}\n" if ctx.pair.iterater_intent else "")
        + "\n"
        f"TEMPLATE:\n{template_block}\n\n"
        f"CHANGED SENTENCES:\n{diffs_for_prompt(ctx)}\n\n"
        f"{_images_block(ctx, 'IMAGE CHANGES')}"
    )


def build_prompt(
    pair: RevisionPair,
    template: str | None,
    comments: str | None = None,
    images: list[ImageChange] | None = None,
    candidates: int = DEFAULT_CANDIDATES,
    full_text_with_changes: bool = False,
) -> str:
    return _prompt_for(build_context(pair, comments, images, candidates, full_text_with_changes), template)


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
        if os.environ.get("JUDGE_STREAM_LOAD") == "1":
            _model = _stream_load(name)
        else:
            _model = AutoModelForCausalLM.from_pretrained(name, dtype=torch.bfloat16, device_map="auto")
    _name = name
    return _tokenizer, _model


EXPERT_RE = re.compile(r"^(?P<prefix>.*\.mlp\.experts)\.(?P<expert>\d+)\.(?P<proj>gate_proj|up_proj|down_proj)\.weight$")


def _stream_load(name: str):
    """Opt-in (JUDGE_STREAM_LOAD=1), text-only models: build the model on the GPU and
    copy the weights in one tensor at a time, so they never sit in CPU RAM. The
    normal load peaks at about the weight size in RAM, which caps the container
    (32 GB) at ~12B models; this peaks at a few GB, so a 14B model fits."""
    from huggingface_hub import snapshot_download
    from safetensors import safe_open

    path = name if os.path.isdir(name) else snapshot_download(
        name, allow_patterns=["*.json", "*.safetensors", "*.model", "*.txt"])
    config = AutoConfig.from_pretrained(name)
    with torch.device("cuda:0"):
        model = AutoModelForCausalLM.from_config(config, dtype=torch.bfloat16)
    # Buffers that are not in the checkpoint (rotary tables) must match a normal load to
    # the last bit: computed on the GPU they differ by ~1e-7, which shifts the logits.
    # A normal load computes them on the CPU, so take them from a 1-layer CPU copy.
    import copy
    small = copy.deepcopy(config)
    small.num_hidden_layers = 1
    if isinstance(getattr(small, "layer_types", None), list):
        small.layer_types = small.layer_types[:1]
    cpu_buffers = dict(AutoModelForCausalLM.from_config(small, dtype=torch.bfloat16).named_buffers())
    for bname, buf in model.named_buffers():
        if bname in cpu_buffers and cpu_buffers[bname].shape == buf.shape:
            buf.copy_(cpu_buffers[bname])
    del cpu_buffers
    gc.collect()
    params = model.state_dict()
    seen = set()
    expert_parts = {}  # fused expert tensor -> number of per-expert pieces copied into it
    for f in sorted(os.listdir(path)):
        if not f.endswith(".safetensors"):
            continue
        with safe_open(os.path.join(path, f), framework="pt", device="cuda:0") as fh:
            for key in fh.keys():
                if key in params:
                    params[key].copy_(fh.get_tensor(key))
                    seen.add(key)
                    continue
                # Mixture-of-experts checkpoints (Qwen3-MoE, ...) store each expert separately;
                # transformers 5 fuses them per layer, as its own loader does (qwen2_moe rule):
                # gate_up_proj[e] = [gate_proj; up_proj], down_proj[e] = down_proj
                m = EXPERT_RE.match(key)
                fused = m and f"{m['prefix']}.{'down_proj' if m['proj'] == 'down_proj' else 'gate_up_proj'}"
                if not fused or fused not in params:
                    raise RuntimeError(f"stream load: checkpoint tensor {key!r} not in the model; "
                                       "load this model without JUDGE_STREAM_LOAD")
                target = params[fused][int(m["expert"])]
                half = target.shape[0] // 2
                part = {"gate_proj": target[:half], "up_proj": target[half:], "down_proj": target}[m["proj"]]
                part.copy_(fh.get_tensor(key))
                expert_parts[fused] = expert_parts.get(fused, 0) + 1
    for fused, n in expert_parts.items():
        need = params[fused].shape[0] * (1 if fused.endswith("down_proj") else 2)
        if n != need:
            raise RuntimeError(f"stream load: {fused} got {n} expert pieces, expected {need}")
        seen.add(fused)
    missing = set(params) - seen
    if getattr(config, "tie_word_embeddings", False):
        missing.discard("lm_head.weight")
        model.tie_weights()
    if missing:
        raise RuntimeError(f"stream load: {len(missing)} weights missing from the checkpoint, "
                           f"e.g. {sorted(missing)[:3]}")
    try:  # stop tokens etc., which from_pretrained would read too
        from transformers import GenerationConfig
        model.generation_config = GenerationConfig.from_pretrained(name)
    except OSError:
        pass
    return model.eval()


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


VERIFY_SYSTEM = (
    "You check whether one reviewer comment was handled by a document revision. "
    "You answer with a single JSON object."
)

VERIFY_PROMPT = """A reviewer commented on the previous version of a document. Below are the changes that
are most likely related to the comment. Decide whether any of them handles the comment.

A change handles a comment when it responds to the reviewer's concern, even in different words:
it may reword or soften a claim, add evidence, a citation, a method detail or an explanation,
remove a problem, or fix what was pointed out.

COMMENT ({commenter}): {comment}

CHANGES:
{changes}

Reply with ONE JSON object and nothing else:
{{"change": <number of the change that handles it, or null>,
  "status": "fixed | partially implemented | made worse | ignored",
  "evidence": "<quote copied word for word from that change's AFTER text, or empty>"}}
- fixed: the change does what was asked or resolves the concern.
- partially implemented: it addresses part of the concern.
- made worse: it makes the pointed-out problem worse.
- ignored: none of these changes responds to the comment."""


def _verify_comments(ctx: ReviewContext, data: dict, model: str | None) -> None:
    """Re-check every comment on its own against its suggested changes, and let
    that focused answer replace the comment's entry from the main pass. In one
    big pass the model mostly answers "ignored", even when the handling change
    is among the suggestions."""
    by_id = {c.id: c for c in ctx.comments}
    entries = {str(e.get("id", "")).upper(): e for e in data.get("comments", []) if isinstance(e, dict)}
    for cid, nums in ctx.candidates.items():
        if not nums:
            continue
        c = by_id[cid]
        changes = "\n\n".join(
            f"[{n}] {ctx.changes[n - 1].kind}\n"
            f"BEFORE: {_clip(ctx.changes[n - 1].before) or '(none)'}\n"
            f"AFTER:  {_clip(ctx.changes[n - 1].after) or '(none)'}"
            for n in nums
        )
        prompt = VERIFY_PROMPT.format(commenter=c.commenter, comment=c.text, changes=changes)
        answer = parse_json(call_model(prompt, system=VERIFY_SYSTEM, model_name=model))
        if answer is None:
            continue  # keep the main-pass entry
        entry = entries.setdefault(cid, {"id": cid})
        entry.update({
            "status": answer.get("status"),
            "change": answer.get("change"),
            "image": None,
            "evidence": answer.get("evidence") or "",
        })
    data["comments"] = list(entries.values())
    data["_verified"] = True


KEEPER_PROMPT = """Several reviewer comments say that the same change in a document revision handles them.
Decide which ONE comment this change was most directly made for.

CHANGE [{number}] {kind}
BEFORE: {before}
AFTER:  {after}

COMMENTS:
{comments}

Reply with ONE JSON object and nothing else:
{{"comment": "<id of the comment the change was made for, e.g. C3>", "why": "<one sentence>"}}"""


def _choose_keepers(ctx: ReviewContext, data: dict, model: str | None) -> None:
    """For each change claimed by several comments, ask which comment it was made
    for; review_render marks the others "covered by" that comment."""
    text = {c.id: (c.commenter, c.text) for c in ctx.comments}
    keepers = {}
    for k, cids in claimed_changes(comment_entries(data), ctx).items():
        if len(cids) < 2:
            continue
        ch = ctx.changes[k - 1]
        prompt = KEEPER_PROMPT.format(
            number=k, kind=ch.kind,
            before=_clip(ch.before) or "(none)", after=_clip(ch.after) or "(none)",
            comments="\n".join(f"[{cid}] {text[cid][0]}: {text[cid][1]}" for cid in cids),
        )
        answer = parse_json(call_model(prompt, system=VERIFY_SYSTEM, model_name=model))
        choice = str((answer or {}).get("comment", "")).strip().strip("[]").upper()
        if choice in cids:
            keepers[str(k)] = choice
    data["_keepers"] = keepers


def _clip(text: str, n: int = 700) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= n else text[:n] + " …"


def review_pair(
    pair: RevisionPair,
    template: str | None,
    comments: str | None = None,
    images: list[ImageChange] | None = None,
    model: str | None = None,
    candidates: int = DEFAULT_CANDIDATES,
    verify: bool = True,
    full_text_with_changes: bool = False,
) -> str:
    """verify: with comments and suggested changes, check each comment in its
    own short call (see _verify_comments).
    full_text_with_changes: review the whole final text (draft task) with the changed
    sentences listed as extra information."""
    ctx = build_context(pair, comments, images, candidates, full_text_with_changes)
    prompt = _prompt_for(ctx, template)
    if ctx.draft:
        system = FULL_TEXT_WITH_CHANGES_SYSTEM if ctx.changes else FIRST_DRAFT_SYSTEM
    else:
        system = REVISION_SYSTEM
    raw = call_model(prompt, system=system, model_name=model)
    data = parse_json(raw)
    if data is None:  # one retry with a reminder
        raw = call_model(prompt + "\nYour previous reply was not valid JSON. Reply with the JSON object only.",
                         system=system, model_name=model)
        data = parse_json(raw)
    if data is not None and verify and ctx.candidates:
        _verify_comments(ctx, data, model)
    if data is not None and ctx.comments and not ctx.draft:
        _choose_keepers(ctx, data, model)
    return render_review(data, raw, ctx)
