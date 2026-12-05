"""Describe PDF images with a vision-language model.

pdf_images.py decides *whether* and *where* an image changed; this module only
says *what* is in it, so a wrong description cannot hide or invent a change.
"""

from __future__ import annotations

import gc

import torch
from PIL import Image
from transformers import AutoModelForImageTextToText, AutoProcessor

from .pdf_images import ImageChange, changed_crops

VISION_MODEL = "Qwen/Qwen2.5-VL-7B-Instruct"
MAX_PIXELS = 1024 * 28 * 28  # caps image tokens per picture (~1k)

_name = None
_processor = None
_model = None


def _load(name: str | None = None):
    global _name, _processor, _model
    name = name or VISION_MODEL
    if _model is not None and _name == name:
        return _processor, _model
    unload()
    _name = name
    try:  # Qwen-VL processors take a pixel cap; others do not know the argument
        _processor = AutoProcessor.from_pretrained(name, max_pixels=MAX_PIXELS)
    except (TypeError, ValueError):
        _processor = AutoProcessor.from_pretrained(name)
    _model = AutoModelForImageTextToText.from_pretrained(
        name,
        dtype=torch.bfloat16,
        device_map="auto",
    )
    return _processor, _model


def unload() -> None:
    """Free GPU memory before the text judge loads."""
    global _name, _processor, _model
    _name = _processor = _model = None
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def ask(images: list[Image.Image], question: str, max_new_tokens: int = 300) -> str:
    processor, model = _load()
    content = [{"type": "image", "image": im} for im in images]
    content.append({"type": "text", "text": question})
    messages = [{"role": "user", "content": content}]
    inputs = processor.apply_chat_template(
        messages,
        add_generation_prompt=True,
        tokenize=True,
        return_dict=True,
        return_tensors="pt",
    ).to(model.device)
    out = model.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False)
    new_tokens = out[0, inputs["input_ids"].shape[1]:]
    return processor.decode(new_tokens, skip_special_tokens=True).strip()


DESCRIBE = (
    "This image is from a document. Describe it in 2-3 sentences: what it shows, "
    "and any arrows, labels or highlighted areas. If it contains text, "
    "transcribe the text exactly."
)

COMPARE = (
    "The first image is from the previous revision of a document and the second is "
    "the same image in the current revision. {crop_note}"
    "State exactly what changed between them in 1-3 sentences. If text changed, "
    "quote the old and the new text. Do not describe parts that are the same, "
    "and do not refer to the images by number."
)

CROP_NOTE = (
    "The third and fourth images are close-ups of the changed region "
    "(previous, then current). "
)


def describe_change(change: ImageChange) -> str:
    if change.kind == "modified":
        images = [change.before.image, change.after.image]
        crops = changed_crops(change)
        note = ""
        if crops is not None:
            images += [_upscale(c) for c in crops]
            note = CROP_NOTE
        return ask(images, COMPARE.format(crop_note=note))
    if change.kind in ("added", "present"):
        return ask([change.after.image], DESCRIBE)
    if change.kind == "removed":
        return ask([change.before.image], DESCRIBE)
    if change.kind == "resized":
        return ask([change.after.image], DESCRIBE + " Answer in one sentence.", max_new_tokens=80)
    return ""


def describe_changes(changes: list[ImageChange], limit: int = 20) -> None:
    """Fill in change.description in place. Identical pictures are described once."""
    cache: dict[tuple, str] = {}
    done = 0
    for c in changes:
        if c.kind in ("unchanged", "noise", "moved"):
            continue
        if done >= limit:
            c.description = "(not described: image limit reached)"
            continue
        key = (c.kind, c.before.digest if c.before else None, c.after.digest if c.after else None)
        if key not in cache:
            cache[key] = describe_change(c)
            done += 1
        c.description = cache[key]


def _upscale(img: Image.Image, min_side: int = 224) -> Image.Image:
    """Crops of a few characters are tiny; enlarge so the model can read them."""
    scale = max(1, min_side // max(1, min(img.size)))
    if scale == 1:
        return img
    return img.resize((img.width * scale, img.height * scale), Image.Resampling.LANCZOS)
