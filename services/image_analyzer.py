"""Thread-safe lazy singleton SmolVLM-500M-Instruct image analyzer for CPU inference.

Memory trade-off (8 GB RAM systems):
- Keeping SmolVLM loaded in memory (~1.0-1.8 GB in float32) makes repeat analyses fast
  because weights are loaded only once.
- Setting SMOLVLM_UNLOAD_AFTER_USE=1 frees SmolVLM RAM immediately after each analysis,
  reducing OOM risk when running diffusion generation afterward at the cost of reload time.
- All analysis and image generation jobs share INFERENCE_LOCK so both heavy models never run
  concurrently.
"""
from __future__ import annotations

import ast
import gc
import json
import logging
import re
import threading
import time
from typing import Any

from PIL import Image

import config
from services.inference_lock import JobBusyError, acquire_job_lock
from utils.device import get_device_and_dtype, get_vram_gb, get_vram_policy

logger = logging.getLogger(__name__)

ANALYSIS_KEYS = (
    "description",
    "objects",
    "products",
    "main_colors",
    "background",
    "product_characteristics",
    "visual_composition",
)
_LIST_KEYS = {"objects", "products", "main_colors", "product_characteristics"}

_ANALYSIS_PROMPT = (
    "Analyze this image and reply ONLY with a single valid JSON object (no markdown, no extra text) "
    "using these exact keys:\n"
    "{\n"
    '  "description": "concise 1-2 sentence overview of the image",\n'
    '  "objects": ["visible object 1", "visible object 2"],\n'
    '  "products": ["commercial product or main subject if any"],\n'
    '  "main_colors": ["dominant color 1", "dominant color 2", "dominant color 3"],\n'
    '  "background": "short description of background and setting",\n'
    '  "product_characteristics": ["material, finish, texture, or design detail"],\n'
    '  "visual_composition": "camera angle, framing, and lighting style"\n'
    "}"
)

_model_lock = threading.Lock()
_state: dict[str, Any] = {
    "processor": None,
    "model": None,
    "model_id": None,
    "device": "cpu",
    "dtype_name": "float32",
}


class AnalyzerLoadError(RuntimeError):
    """Raised when SmolVLM cannot be loaded from local cache or Hugging Face."""


class AnalyzerTimeoutError(TimeoutError):
    """Raised when SmolVLM inference exceeds SMOLVLM_TIMEOUT_SECONDS."""


class AnalyzerInferenceError(RuntimeError):
    """Raised when SmolVLM inference fails unexpectedly."""


def _get_vision_model_cls():
    import transformers

    cls = getattr(transformers, "AutoModelForImageTextToText", None)
    if cls is None:
        cls = getattr(transformers, "AutoModelForVision2Seq", None)
    if cls is None:
        raise AnalyzerLoadError("Installed transformers package lacks AutoModelForImageTextToText / AutoModelForVision2Seq.")
    return cls


def _load_from_pretrained(model_id: str, local_files_only: bool, device: str | None = None, dtype=None):
    import torch
    from transformers import AutoProcessor

    target_device = device
    target_dtype = dtype
    if target_device is None or target_dtype is None:
        target_device, target_dtype, _ = get_device_and_dtype(prefer_bfloat16=True)

    model_cls = _get_vision_model_cls()
    processor = AutoProcessor.from_pretrained(model_id, local_files_only=local_files_only)
    try:
        model = model_cls.from_pretrained(
            model_id,
            dtype=target_dtype,
            low_cpu_mem_usage=True,
            local_files_only=local_files_only,
        )
    except TypeError:
        model = model_cls.from_pretrained(
            model_id,
            torch_dtype=target_dtype,
            low_cpu_mem_usage=True,
            local_files_only=local_files_only,
        )
    model.to(target_device)
    model.eval()
    return processor, model


def _get_or_load_model(force_cpu: bool = False):
    """Thread-safe lazy singleton loader. Loads SmolVLM once and reuses it across requests."""
    import torch

    model_id = (config.SMOLVLM_MODEL_ID or "").strip() or "HuggingFaceTB/SmolVLM-500M-Instruct"
    if force_cpu:
        device, dtype, dtype_name = "cpu", torch.float32, "float32"
    else:
        device, dtype, dtype_name = get_device_and_dtype(prefer_bfloat16=True)

    with _model_lock:
        if (
            _state["processor"] is not None
            and _state["model"] is not None
            and _state["model_id"] == model_id
            and _state["device"] == device
        ):
            return _state["processor"], _state["model"], _state["device"]

        if _state["model"] is not None and _state["device"] != device:
            _state["processor"] = None
            _state["model"] = None
            gc.collect()

        logger.info("Loading SmolVLM analyzer model '%s' (%s %s)...", model_id, device, dtype_name)
        started = time.perf_counter()
        try:
            try:
                processor, model = _load_from_pretrained(model_id, local_files_only=True, device=device, dtype=dtype)
            except TypeError:
                processor, model = _load_from_pretrained(model_id, local_files_only=True)
            logger.info("Loaded '%s' from local Hugging Face cache in %.2fs.", model_id, time.perf_counter() - started)
        except Exception as cache_exc:
            if config.SMOLVLM_OFFLINE_ONLY:
                raise AnalyzerLoadError(
                    f"Model '{model_id}' was not found in the local Hugging Face cache and offline-only mode is enabled."
                ) from cache_exc
            logger.info("Local cache miss for '%s'; attempting download from Hugging Face Hub...", model_id)
            try:
                try:
                    processor, model = _load_from_pretrained(model_id, local_files_only=False, device=device, dtype=dtype)
                except TypeError:
                    processor, model = _load_from_pretrained(model_id, local_files_only=False)
                logger.info("Downloaded and loaded '%s' in %.2fs.", model_id, time.perf_counter() - started)
            except Exception as dl_exc:
                raise AnalyzerLoadError(
                    f"Failed to load '{model_id}' locally ({cache_exc}) or download from Hugging Face ({dl_exc})."
                ) from dl_exc

        _state["processor"] = processor
        _state["model"] = model
        _state["model_id"] = model_id
        _state["device"] = device
        _state["dtype_name"] = dtype_name
        return processor, model, device


def should_unload_after_use() -> bool:
    """Return True if SmolVLM should unload after inference based on config and VRAM policy."""
    cfg = config.SMOLVLM_UNLOAD_AFTER_USE
    if isinstance(cfg, bool):
        return cfg
    raw = str(cfg or "auto").strip().lower()
    if raw in ("1", "true", "yes"):
        return True
    if raw in ("0", "false", "no"):
        return False
    # "auto": unload when CUDA VRAM < 12 GB; keep resident on CPU unless explicit
    vram_gb = get_vram_gb()
    if vram_gb > 0:
        return get_vram_policy(vram_gb) != "coexist"
    return False


def is_loaded() -> bool:
    """Return True if SmolVLM processor and model are currently resident in memory."""
    with _model_lock:
        return _state["processor"] is not None and _state["model"] is not None


def unload_analyzer() -> None:
    """Unload SmolVLM from memory to free RAM/VRAM."""
    with _model_lock:
        was_loaded = _state["model"] is not None or _state["processor"] is not None
        _state["processor"] = None
        _state["model"] = None
        _state["model_id"] = None
        _state["device"] = "cpu"
        _state["dtype_name"] = "float32"
    if was_loaded:
        gc.collect()
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass
        logger.info("Unloaded SmolVLM analyzer from memory.")


def prepare_image_for_analysis(image: Image.Image, max_side: int | None = None) -> Image.Image:
    """Convert image to RGB and shrink longest side to <= max_side keeping aspect ratio."""
    limit = max_side or config.SMOLVLM_MAX_IMAGE_SIDE
    rgb = image.convert("RGB")
    w, h = rgb.size
    longest = max(w, h)
    if longest <= limit:
        return rgb
    scale = limit / float(longest)
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    return rgb.resize((new_w, new_h), Image.Resampling.LANCZOS)


def _strip_code_fences(text: str) -> str:
    stripped = (text or "").strip()
    fence_match = re.search(r"```(?:json)?\s*(.*?)```", stripped, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        return fence_match.group(1).strip()
    return stripped


def _extract_json_object_candidate(text: str) -> str | None:
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    in_str = False
    escape = False
    for idx in range(start, len(text)):
        ch = text[idx]
        if escape:
            escape = False
            continue
        if ch == "\\" and in_str:
            escape = True
            continue
        if ch == '"':
            in_str = not in_str
            continue
        if not in_str:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start:idx + 1]
    return text[start:]


def _repair_json_string(candidate: str) -> str:
    repaired = candidate.strip()
    repaired = repaired.replace("\u201c", '"').replace("\u201d", '"').replace("\u2018", "'").replace("\u2019", "'")
    repaired = re.sub(r",\s*([}\]])", r"\1", repaired)
    # Quote bare keys if model omitted double quotes
    repaired = re.sub(r'([{\[,]\s*)([A-Za-z_][A-Za-z0-9_]*)\s*:', r'\1"\2":', repaired)
    if repaired.count("{") > repaired.count("}"):
        repaired += "}" * (repaired.count("{") - repaired.count("}"))
    return repaired


def _to_str_list(val: Any) -> list[str]:
    if val is None:
        return []
    if isinstance(val, list):
        items = [str(x).strip() for x in val if str(x).strip()]
        return items
    if isinstance(val, str):
        parts = [p.strip(" -*\t") for p in re.split(r"[,;\n]+", val) if p.strip(" -*\t")]
        return parts
    return [str(val).strip()] if str(val).strip() else []


def _to_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, list):
        return ", ".join(str(x).strip() for x in val if str(x).strip())
    return re.sub(r"\s+", " ", str(val)).strip()


def _normalize_analysis_dict(raw_dict: dict[str, Any], fallback_text: str = "") -> dict[str, Any]:
    normalized: dict[str, Any] = {}
    lower_map = {str(k).strip().lower(): v for k, v in raw_dict.items()}
    for key in ANALYSIS_KEYS:
        val = lower_map.get(key)
        if key in _LIST_KEYS:
            normalized[key] = _to_str_list(val)
        else:
            normalized[key] = _to_str(val)

    if not normalized["description"] and fallback_text:
        normalized["description"] = re.sub(r"\s+", " ", fallback_text).strip()[:500]
    return normalized


def parse_analysis_response(raw_text: str) -> dict[str, Any]:
    """Parse SmolVLM output into strict analysis JSON with multi-stage repair and raw-text fallback."""
    cleaned = _strip_code_fences(raw_text)

    # 1) Direct JSON parse
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return _normalize_analysis_dict(parsed, cleaned)
    except ValueError:
        pass

    # 2) Extract JSON object + repair pass
    candidate = _extract_json_object_candidate(cleaned)
    if candidate:
        for attempt in (candidate, _repair_json_string(candidate)):
            try:
                parsed = json.loads(attempt)
                if isinstance(parsed, dict):
                    return _normalize_analysis_dict(parsed, cleaned)
            except ValueError:
                pass
            try:
                lit = ast.literal_eval(attempt)
                if isinstance(lit, dict):
                    return _normalize_analysis_dict(lit, cleaned)
            except (ValueError, SyntaxError):
                pass

    # 3) Fallback: extract key-value lines or wrap raw text cleanly (never 500)
    extracted: dict[str, Any] = {}
    for key in ANALYSIS_KEYS:
        match = re.search(rf'["\']?{key}["\']?\s*:\s*(.+)', cleaned, flags=re.IGNORECASE)
        if match:
            val = match.group(1).strip().rstrip(",")
            extracted[key] = val.strip('"\'[]')
    return _normalize_analysis_dict(extracted, fallback_text=cleaned)


def _run_smolvlm_inference(image: Image.Image, force_cpu: bool = False) -> str:
    import torch
    from transformers import StoppingCriteria, StoppingCriteriaList

    processor, model, device = _get_or_load_model(force_cpu=force_cpu)
    max_side = config.SMOLVLM_MAX_IMAGE_SIDE_GPU if device == "cuda" else config.SMOLVLM_MAX_IMAGE_SIDE
    prepared = prepare_image_for_analysis(image, max_side=max_side)

    messages = [
        {
            "role": "user",
            "content": [
                {"type": "image"},
                {"type": "text", "text": _ANALYSIS_PROMPT},
            ],
        }
    ]
    prompt_text = processor.apply_chat_template(messages, add_generation_prompt=True)
    inputs = processor(text=prompt_text, images=[prepared], return_tensors="pt")
    inputs = {k: v.to(device) if hasattr(v, "to") else v for k, v in inputs.items()}

    timeout_sec = max(5.0, float(config.SMOLVLM_TIMEOUT_SECONDS))
    deadline = time.monotonic() + timeout_sec

    class _DeadlineStoppingCriteria(StoppingCriteria):
        def __init__(self, end_time: float) -> None:
            self.end_time = end_time
            self.timed_out = False

        def __call__(self, input_ids, scores, **kwargs) -> bool:
            if time.monotonic() > self.end_time:
                self.timed_out = True
                return True
            return False

    stopper = _DeadlineStoppingCriteria(deadline)
    prompt_len = inputs["input_ids"].shape[1] if "input_ids" in inputs else 0

    with torch.inference_mode():
        generated_ids = model.generate(
            **inputs,
            max_new_tokens=config.SMOLVLM_MAX_NEW_TOKENS,
            do_sample=False,
            stopping_criteria=StoppingCriteriaList([stopper]),
        )

    if stopper.timed_out:
        raise AnalyzerTimeoutError(
            f"Image analysis timed out after {config.SMOLVLM_TIMEOUT_SECONDS} seconds."
        )

    if generated_ids.shape[1] > prompt_len:
        output_tokens = generated_ids[:, prompt_len:]
    else:
        output_tokens = generated_ids
    return processor.batch_decode(output_tokens, skip_special_tokens=True)[0].strip()


def analyze_image(image_path) -> dict[str, Any]:
    """Analyze an image file with SmolVLM and return {analysis, elapsed_seconds}."""
    import torch

    started = time.perf_counter()
    with Image.open(image_path) as img:
        rgb_image = img.convert("RGB")

    with acquire_job_lock():
        try:
            try:
                raw_text = _run_smolvlm_inference(rgb_image, force_cpu=False)
            except torch.cuda.OutOfMemoryError:
                logger.warning("CUDA OOM during SmolVLM analysis; freeing VRAM and retrying on CPU...")
                unload_analyzer()
                raw_text = _run_smolvlm_inference(rgb_image, force_cpu=True)
        except (AnalyzerLoadError, AnalyzerTimeoutError, JobBusyError):
            raise
        except Exception as exc:
            logger.exception("SmolVLM inference failed")
            raise AnalyzerInferenceError(f"Image analysis failed: {exc}") from exc
        finally:
            if should_unload_after_use():
                unload_analyzer()

    analysis = parse_analysis_response(raw_text)
    elapsed = round(time.perf_counter() - started, 2)
    logger.info("SmolVLM analysis finished in %.2fs.", elapsed)
    return {
        "analysis": analysis,
        "elapsed_seconds": elapsed,
    }
