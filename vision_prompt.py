"""Lightweight pixel/text reference image prompt organizer (no extra vision model loaded)."""
import base64
from io import BytesIO
import re

import numpy as np
from PIL import Image

_DATA_URI_RE = re.compile(r"data:image/[a-zA-Z0-9.+-]+;base64,[A-Za-z0-9+/=]+")


def _analyze_visual_traits(image: Image.Image) -> str:
    """Extract lighting, color mood, contrast, and texture cues directly from pixels."""
    thumb = image.convert("RGB")
    thumb.thumbnail((256, 256))
    arr = np.asarray(thumb, dtype=np.float32) / 255.0

    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    mean_lum = float(lum.mean())
    contrast = float(lum.std())

    max_c = np.maximum(np.maximum(r, g), b)
    min_c = np.minimum(np.minimum(r, g), b)
    sat = np.where(max_c > 1e-5, (max_c - min_c) / np.maximum(max_c, 1e-5), 0.0)
    mean_sat = float(sat.mean())

    if mean_sat < 0.08:
        color_desc = "monochrome black and white palette"
    elif mean_sat > 0.42:
        color_desc = "vivid saturated colors"
    else:
        warmth = float((r - b).mean())
        if warmth > 0.06:
            color_desc = "warm color tones"
        elif warmth < -0.06:
            color_desc = "cool color tones"
        else:
            color_desc = "balanced neutral tones"

    if mean_lum < 0.28:
        light_desc = "dark moody lighting"
    elif mean_lum > 0.72:
        light_desc = "bright high-key lighting"
    else:
        light_desc = "natural balanced lighting"

    if contrast > 0.26:
        contrast_desc = "strong dramatic contrast"
    elif contrast < 0.14:
        contrast_desc = "soft gentle contrast"
    else:
        contrast_desc = "clean midtone contrast"

    gx = np.abs(np.diff(lum, axis=1)).mean()
    gy = np.abs(np.diff(lum, axis=0)).mean()
    detail = float(gx + gy)
    texture_desc = "crisp detailed textures" if detail > 0.08 else "smooth clean surfaces"

    return f"{color_desc}, {light_desc}, {contrast_desc}, {texture_desc}"


def describe_image(image: Image.Image) -> str:
    """Convert a reference PIL image into a clean descriptive prompt using pixel cues."""
    rgb = image.convert("RGB")
    traits = _analyze_visual_traits(rgb)
    return f"subject and composition matching the reference image, {traits}"


def extract_embedded_image(raw_prompt: str) -> tuple[str, Image.Image | None]:
    """Detect and decode an inline base64 data:image URI if pasted inside the prompt text."""
    text = (raw_prompt or "").strip()
    if not text:
        return "", None

    match = _DATA_URI_RE.search(text)
    if not match:
        return text, None

    uri = match.group(0)
    try:
        _, encoded = uri.split(",", 1)
        raw_bytes = base64.b64decode(re.sub(r"\s+", "", encoded), validate=True)
        img = Image.open(BytesIO(raw_bytes))
        img.load()
        cleaned = (text[:match.start()] + " " + text[match.end():]).strip()
        cleaned = re.sub(r"\s{2,}", " ", cleaned)
        return cleaned, img.convert("RGB")
    except Exception:
        return text, None


def organize_prompt(user_prompt: str, image: Image.Image | None) -> dict:
    """Build an organized generation prompt from text, a reference image, or both."""
    clean_user = re.sub(r"\s+", " ", (user_prompt or "").strip())

    if image is None:
        return {
            "mode": "text",
            "user_prompt": clean_user,
            "image_prompt": "",
            "organized_prompt": clean_user,
        }

    image_desc = describe_image(image)

    if not clean_user:
        organized = f"{image_desc}, cohesive composition, high detail"
        return {
            "mode": "image",
            "user_prompt": "",
            "image_prompt": image_desc,
            "organized_prompt": organized,
        }

    if image_desc.lower() in clean_user.lower():
        return {
            "mode": "image+text",
            "user_prompt": clean_user,
            "image_prompt": image_desc,
            "organized_prompt": clean_user,
        }

    organized = (
        f"{clean_user}, inspired by reference ({image_desc}), "
        "cohesive composition and detailed finish"
    )
    return {
        "mode": "image+text",
        "user_prompt": clean_user,
        "image_prompt": image_desc,
        "organized_prompt": organized,
    }
