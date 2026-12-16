"""Converts reference images into descriptive prompts and organizes them with user text."""
import base64
from io import BytesIO
import re
import threading

import numpy as np
from PIL import Image

import config

_caption_lock = threading.Lock()
_captioner = {
    "loaded": False,
    "loading": False,
    "failed": False,
    "error": "",
    "processor": None,
    "model": None,
    "device": "cpu",
}

_DATA_URI_RE = re.compile(r"data:image/[a-zA-Z0-9.+-]+;base64,[A-Za-z0-9+/=]+")


def _aux_models_enabled() -> bool:
    """Return True when real vision captioning should load (normal mode or LOAD_AUX_MODELS=1)."""
    import os
    return (not config.MOCK_MODEL) or os.environ.get("LOAD_AUX_MODELS", "").lower() in ("1", "true", "yes")


def get_analyzer_status() -> dict:
    """Return current status of the image analyzer vision captioner."""
    model_id = (config.CAPTION_MODEL or "").strip()
    disabled = not model_id or model_id.lower() in ("none", "off", "disabled")
    with _caption_lock:
        loaded = bool(_captioner["loaded"] and _captioner["model"] is not None)
        loading = bool(_captioner["loading"])
        failed = bool(_captioner["failed"])
        err = _captioner["error"]

    if not _aux_models_enabled():
        status = "mock"
    elif disabled:
        status = "disabled"
    elif loaded:
        status = "ready"
    elif loading:
        status = "loading"
    elif failed:
        status = "error"
    else:
        status = "idle"

    return {
        "status": status,
        "model": model_id,
        "caption_loaded": loaded,
        "mock_mode": not _aux_models_enabled(),
        "error": err,
    }


def _load_captioner(force_retry: bool = False):
    """Lazy-load BLIP image captioner once; falls back cleanly if unavailable or disabled."""
    model_id = (config.CAPTION_MODEL or "").strip()
    if (not _aux_models_enabled()) or not model_id or model_id.lower() in ("none", "off", "disabled"):
        return None, None, "cpu"

    with _caption_lock:
        if _captioner["loaded"] and _captioner["model"] is not None:
            return _captioner["processor"], _captioner["model"], _captioner["device"]
        if force_retry:
            _captioner["failed"] = False
            _captioner["error"] = ""
        if _captioner["failed"]:
            return None, None, "cpu"
        _captioner["loading"] = True

    try:
        import torch
        from transformers import BlipForConditionalGeneration, BlipProcessor

        try:
            processor = BlipProcessor.from_pretrained(model_id, local_files_only=True)
            model = BlipForConditionalGeneration.from_pretrained(model_id, local_files_only=True)
        except Exception:
            processor = BlipProcessor.from_pretrained(model_id)
            model = BlipForConditionalGeneration.from_pretrained(model_id)

        # Keep BLIP on CPU unless GPU has ample VRAM so FLUX.2 keeps GPU memory headroom.
        device = "cpu"
        if torch.cuda.is_available():
            vram_gb = torch.cuda.get_device_properties(0).total_memory / 1024**3
            if vram_gb >= 20:
                device = "cuda"
        model.to(device)
        model.eval()

        with _caption_lock:
            _captioner.update(
                loaded=True,
                loading=False,
                failed=False,
                error="",
                processor=processor,
                model=model,
                device=device,
            )
        return processor, model, device
    except Exception as exc:
        with _caption_lock:
            _captioner["loading"] = False
            _captioner["failed"] = True
            _captioner["error"] = f"{type(exc).__name__}: {exc}"
        return None, None, "cpu"


def preload_captioner(force_retry: bool = False) -> dict:
    """Load the image analyzer vision model on demand and return its status."""
    _load_captioner(force_retry=force_retry)
    return get_analyzer_status()


def start_loading() -> None:
    """Start loading the image analyzer vision model in the background at server boot."""
    if _aux_models_enabled():
        threading.Thread(target=preload_captioner, daemon=True).start()


def _caption_with_blip(image: Image.Image) -> str:
    """Generate a natural-language caption of the image using BLIP if available."""
    processor, model, device = _load_captioner()
    if processor is None or model is None:
        return ""
    try:
        import torch

        inputs = processor(images=image, text="a detailed visual scene of", return_tensors="pt").to(device)
        with torch.no_grad():
            out = model.generate(**inputs, max_new_tokens=48, num_beams=3)
        caption = processor.decode(out[0], skip_special_tokens=True).strip()
        caption = re.sub(r"^a detailed visual scene of\s*", "", caption, flags=re.IGNORECASE).strip()
        return caption
    except Exception:
        return ""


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
    """Convert a reference PIL image into a clean descriptive prompt."""
    rgb = image.convert("RGB")
    caption = _caption_with_blip(rgb)
    traits = _analyze_visual_traits(rgb)
    if caption:
        return f"{caption}, {traits}"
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


def analyze_images_to_prompts(
    named_images: list[tuple[str, Image.Image]],
    note: str = "",
) -> dict:
    """Convert one or more uploaded images into individual prompts plus a combined prompt."""
    clean_note = re.sub(r"\s+", " ", (note or "").strip())
    results = []
    descriptions = []

    for idx, (filename, img) in enumerate(named_images, start=1):
        desc = describe_image(img)
        organized = organize_prompt(clean_note, img)["organized_prompt"]
        results.append({
            "index": idx,
            "filename": filename or f"photo_{idx}.png",
            "image_prompt": desc,
            "organized_prompt": organized,
        })
        descriptions.append(desc)

    if not results:
        return {"results": [], "combined_prompt": clean_note}

    if len(results) == 1:
        combined = results[0]["organized_prompt"]
    else:
        parts = [f"Photo {r['index']} ({r['image_prompt']})" for r in results]
        joined = "; ".join(parts)
        if clean_note:
            combined = f"{clean_note}, combining references: {joined}, cohesive composition, high detail"
        else:
            combined = f"unified scene combining references: {joined}, cohesive composition, high detail"

    st = get_analyzer_status()
    return {
        "results": results,
        "combined_prompt": combined,
        "caption_loaded": st["caption_loaded"],
        "analyzer_status": st["status"],
        "model": st["model"],
        "model_error": st["error"],
    }
