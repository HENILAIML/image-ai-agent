"""FLUX.2 Klein image generation service with VRAM checks, OOM handling, and step cancellation."""
from __future__ import annotations

import gc
import inspect
from io import BytesIO
import logging
from pathlib import Path
import random
import threading
import time
import uuid
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError

import config
import db
import model_loader
from services.job_queue import JobCancelledError, JobContext
from services.model_manager import get_memory_snapshot, model_manager
from sizing import choose_size, fit_size
from vision_prompt import extract_embedded_image, organize_prompt

logger = logging.getLogger(__name__)

_ASPECT_RATIOS = {
    "1:1": (1024, 1024),
    "16:9": (1344, 768),
    "9:16": (768, 1344),
    "4:3": (1152, 864),
    "3:4": (864, 1152),
}


def resolve_image_dimensions(
    prompt: str,
    width: int | None = None,
    height: int | None = None,
    aspect_ratio: str | None = None,
) -> tuple[int, int]:
    """Resolve and clamp image width/height to safe GPU limits (multiples of 16)."""
    max_w = max(256, int(getattr(config, "IMAGE_MAX_WIDTH", 1344)))
    max_h = max(256, int(getattr(config, "IMAGE_MAX_HEIGHT", 1344)))

    if width is not None or height is not None:
        w = int(width or config.DEFAULT_SIZE[0])
        h = int(height or config.DEFAULT_SIZE[1])
        if w < 256 or h < 256:
            raise ValueError("Image width and height must be at least 256 pixels.")
        if w > max_w or h > max_h:
            raise ValueError(f"Requested size {w}x{h} exceeds safe maximum {max_w}x{max_h}.")
        return fit_size(w, h, config.MAX_PIXELS)

    ratio = (aspect_ratio or "").strip().lower()
    if ratio and ratio != "auto":
        if ratio not in _ASPECT_RATIOS:
            raise ValueError(f"Unsupported aspect ratio '{aspect_ratio}'.")
        rw, rh = _ASPECT_RATIOS[ratio]
        return fit_size(min(rw, max_w), min(rh, max_h), config.MAX_PIXELS)

    w, h = choose_size(prompt)
    return fit_size(min(w, max_w), min(h, max_h), config.MAX_PIXELS)


def resolve_image_steps(steps: int | None = None) -> int:
    """Validate and clamp inference steps to safe maximum."""
    if steps is None or steps == "":
        return max(1, int(config.STEPS))
    val = int(steps)
    max_steps = max(1, int(getattr(config, "IMAGE_MAX_STEPS", 50)))
    if val < 1 or val > max_steps:
        raise ValueError(f"Image steps must be between 1 and {max_steps}.")
    return val


_ALLOWED_PIL_FORMATS = {
    "JPEG": ".jpg",
    "PNG": ".png",
    "WEBP": ".webp",
}


def validate_and_load_uploaded_image(file_storage, temp_dir: Path | None = None) -> tuple[Image.Image, Path]:
    """Validate jpg/png/webp upload size + Pillow signature, save safely with random UUID, return RGB image."""
    if file_storage is None or not getattr(file_storage, "filename", ""):
        raise ValueError("Please attach a jpg, png, or webp image file.")

    ext = Path(file_storage.filename).suffix.lower().lstrip(".")
    if ext not in ("jpg", "jpeg", "png", "webp"):
        raise ValueError("Only jpg, jpeg, png, and webp images are allowed.")

    raw = file_storage.read()
    max_bytes = int(getattr(config, "MAX_REF_UPLOAD_MB", 10)) * 1024 * 1024
    if not raw:
        raise ValueError("Uploaded image file is empty.")
    if len(raw) > max_bytes:
        raise ValueError(f"Uploaded image exceeds {getattr(config, 'MAX_REF_UPLOAD_MB', 10)} MB limit.")

    try:
        probe = Image.open(BytesIO(raw))
        fmt = (probe.format or "").upper()
        probe.verify()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValueError("Uploaded file is not a valid image.") from exc

    if fmt not in _ALLOWED_PIL_FORMATS:
        raise ValueError("Only valid JPEG, PNG, or WebP images are supported.")

    img = Image.open(BytesIO(raw))
    img.load()
    rgb = ImageOps.exif_transpose(img).convert("RGB")

    tmp_root = temp_dir or (config.OUTPUT_DIR / "tmp_uploads")
    tmp_root.mkdir(parents=True, exist_ok=True)
    safe_name = f"ref_{uuid.uuid4().hex}{_ALLOWED_PIL_FORMATS[fmt]}"
    tmp_path = tmp_root / safe_name
    rgb.save(tmp_path)
    return rgb, tmp_path


def _ensure_flux_loaded() -> Any:
    """Load FLUX.2 Klein via model_manager on the configured GPU."""
    legacy_pipe = model_loader.get_pipeline()
    if legacy_pipe is not None and model_loader.get_state().get("status") == "ready":
        return legacy_pipe

    pipe = model_manager.get_active_pipeline("image")
    if pipe is not None:
        return pipe

    def _loader():
        model_loader.load_model()
        state = model_loader.get_state()
        loaded_pipe = model_loader.get_pipeline()
        if state.get("status") != "ready" or loaded_pipe is None:
            err = state.get("error") or state.get("preflight_error") or "FLUX model failed to load."
            raise RuntimeError(err)
        return {
            "pipeline": loaded_pipe,
            "model_id": state.get("model") or config.MODEL_PATH,
            "device": state.get("device") or "",
            "dtype": state.get("dtype") or "",
            "offload": state.get("offload") or "",
        }

    pipe, _ = model_manager.ensure_loaded("image", _loader)
    return pipe


def _supports_kwarg(pipe: Any, name: str) -> bool:
    try:
        params = inspect.signature(pipe.__call__).parameters
        if name in params:
            return True
        return any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    except Exception:
        return False


def _run_flux_inference(
    pipe: Any,
    final_prompt: str,
    width: int,
    height: int,
    steps: int,
    guidance: float,
    seed: int,
    reference_image: Image.Image | None,
    cancel_event: threading.Event | None,
    ctx: JobContext | None,
) -> tuple[Image.Image, int, int]:
    """Run FLUX.2 Klein inference with step cancellation and CUDA OOM protection."""
    if cancel_event is not None and cancel_event.is_set():
        raise JobCancelledError("Image generation cancelled by user.")

    if config.MOCK_MODEL:
        import torch

        kwargs: dict[str, Any] = {
            "prompt": final_prompt,
            "width": width,
            "height": height,
            "num_inference_steps": steps,
            "guidance_scale": guidance,
        }
        if reference_image is not None and _supports_kwarg(pipe, "image"):
            kwargs["image"] = reference_image
        try:
            res = pipe(**kwargs)
        except torch.cuda.OutOfMemoryError as exc:
            raise RuntimeError(
                f"CUDA out of memory while generating {width}x{height} image. "
                "Try smaller resolution or fewer steps."
            ) from exc
        if cancel_event is not None and cancel_event.is_set():
            raise JobCancelledError("Image generation cancelled by user.")
        if not res or not getattr(res, "images", None):
            raise RuntimeError("Preview pipeline did not return an image.")
        return res.images[0], width, height

    import torch

    def _on_step(pipeline, step_idx, _timestep, callback_kwargs):
        if cancel_event is not None and cancel_event.is_set():
            pipeline._interrupt = True
            raise JobCancelledError("Image generation cancelled by user.")
        if ctx is not None:
            pct = 20 + int(((step_idx + 1) / max(1, steps)) * 65)
            ctx.set_stage("generating", min(85, pct), f"Generating step {step_idx + 1}/{steps}...", cancellable=True)
        return callback_kwargs

    supports_callback = _supports_kwarg(pipe, "callback_on_step_end")
    supports_image = reference_image is not None and _supports_kwarg(pipe, "image")

    gpu_id = model_manager.resolve_slot_for_kind("image")
    last_error = None
    cur_w, cur_h = width, height
    for attempt in range(3):
        if cancel_event is not None and cancel_event.is_set():
            raise JobCancelledError("Image generation cancelled by user.")
        try:
            gc.collect()
            if torch.cuda.is_available():
                with torch.cuda.device(gpu_id):
                    torch.cuda.empty_cache()
                    torch.cuda.reset_peak_memory_stats(gpu_id)

            gen_device = f"cuda:{gpu_id}" if torch.cuda.is_available() else "cpu"
            try:
                generator = torch.Generator(gen_device).manual_seed(seed)
            except Exception:
                generator = torch.Generator("cpu").manual_seed(seed)

            call_kwargs: dict[str, Any] = {
                "prompt": final_prompt,
                "width": cur_w,
                "height": cur_h,
                "num_inference_steps": steps,
                "guidance_scale": guidance,
                "generator": generator,
            }
            if supports_image and reference_image is not None:
                call_kwargs["image"] = reference_image
            if supports_callback and (cancel_event is not None or ctx is not None):
                call_kwargs["callback_on_step_end"] = _on_step

            try:
                res = pipe(**call_kwargs)
            except TypeError:
                call_kwargs.pop("callback_on_step_end", None)
                call_kwargs.pop("image", None)
                res = pipe(**call_kwargs)

            if cancel_event is not None and cancel_event.is_set():
                raise JobCancelledError("Image generation cancelled by user.")

            images = getattr(res, "images", None) if res is not None else None
            if not images or images[0] is None:
                raise RuntimeError("FLUX model finished without returning an image.")
            return images[0], cur_w, cur_h
        except JobCancelledError:
            raise
        except MemoryError as exc:
            raise RuntimeError(
                "System ran out of RAM during FLUX generation. Close other apps or lower image resolution."
            ) from exc
        except torch.cuda.OutOfMemoryError as exc:
            last_error = exc
            gc.collect()
            torch.cuda.empty_cache()
            if attempt < 2:
                cur_w, cur_h = fit_size(cur_w, cur_h, int(cur_w * cur_h * 0.65))
                logger.warning("[ImageService] CUDA OOM; retrying at smaller resolution %dx%d", cur_w, cur_h)
                continue
            raise RuntimeError(
                f"CUDA out of memory on GPU even at {cur_w}x{cur_h}. Try a smaller resolution or fewer steps."
            ) from exc
        except Exception as exc:
            raise RuntimeError(f"FLUX failed to generate image: {type(exc).__name__}: {exc}") from exc

    raise RuntimeError(
        "GPU out of memory while generating image. Lower resolution and try again."
    ) from last_error


def generate_text_to_image(
    prompt: str = "",
    username: str = "default",
    reference_image: Image.Image | None = None,
    width: int | None = None,
    height: int | None = None,
    aspect_ratio: str | None = None,
    steps: int | None = None,
    guidance: float | None = None,
    negative_prompt: str = "",
    seed: int | None = None,
    cancel_event: threading.Event | None = None,
    ctx: JobContext | None = None,
) -> dict[str, Any]:
    """Generate a FLUX.2 Klein image, save to outputs/, and persist its DB record."""
    if cancel_event is not None and cancel_event.is_set():
        raise JobCancelledError("Image generation cancelled by user.")

    user_prompt = prompt or ""
    if reference_image is None:
        user_prompt, reference_image = extract_embedded_image(user_prompt)

    organized = organize_prompt(user_prompt, reference_image)
    final_prompt = organized["organized_prompt"]
    if not final_prompt:
        raise ValueError("Write a prompt or attach a reference image first.")

    size_hint = organized["user_prompt"] if reference_image is not None else final_prompt
    req_w, req_h = resolve_image_dimensions(size_hint, width=width, height=height, aspect_ratio=aspect_ratio)
    req_steps = resolve_image_steps(steps)
    req_guidance = float(config.GUIDANCE if guidance is None or guidance == "" else guidance)
    req_seed = int(seed) if seed is not None else random.randint(0, 2**31 - 1)

    if ctx is not None:
        ctx.set_stage("loading_model", 10, "Loading FLUX.2 Klein...", cancellable=False)
    img_gpu = model_manager.resolve_slot_for_kind("image")
    vram_before = get_memory_snapshot(img_gpu)
    started_at = time.time()
    pipe = _ensure_flux_loaded()

    # Check whether loaded pipeline accepts negative_prompt; Flux2KleinPipeline does not.
    neg_text = (negative_prompt or "").strip()
    neg_supported = bool(neg_text and _supports_kwarg(pipe, "negative_prompt"))
    if neg_text and not neg_supported:
        logger.debug("[ImageService] Active FLUX pipeline does not accept negative_prompt; skipping.")

    if ctx is not None:
        ctx.set_stage("generating", 20, "Generating image with FLUX.2 Klein...", cancellable=True)

    img, out_w, out_h = _run_flux_inference(
        pipe=pipe,
        final_prompt=final_prompt,
        width=req_w,
        height=req_h,
        steps=req_steps,
        guidance=req_guidance,
        seed=req_seed,
        reference_image=reference_image,
        cancel_event=cancel_event,
        ctx=ctx,
    )

    if ctx is not None:
        ctx.set_stage("saving", 90, "Saving PNG image...", cancellable=False)

    vram_after = get_memory_snapshot(img_gpu)
    gen_elapsed = round(time.time() - started_at, 2)
    logger.info(
        "[ImageService cuda:%d] Finished in %.2fs | VRAM alloc %.1fMB -> %.1fMB | peak %.1fMB",
        img_gpu,
        gen_elapsed,
        vram_before["vram_allocated_mb"],
        vram_after["vram_allocated_mb"],
        vram_after["vram_peak_mb"],
    )

    ts = int(time.time())
    image_id = f"img_{uuid.uuid4().hex[:12]}"
    name = f"img_{ts}_{req_seed}.png"
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = config.OUTPUT_DIR / name
    img.save(out_path)

    user_key = (username or "default").strip().lower()
    record = {
        "id": image_id,
        "image_id": image_id,
        "file": name,
        "output_path": f"/outputs/{name}",
        "prompt": final_prompt,
        "user_prompt": organized["user_prompt"],
        "image_prompt": organized["image_prompt"],
        "negative_prompt": neg_text if neg_supported else "",
        "mode": organized["mode"],
        "media_type": "photo",
        "type": "image",
        "duration_sec": 0.0,
        "steps": req_steps,
        "guidance": req_guidance,
        "width": out_w,
        "height": out_h,
        "gpu_id": img_gpu,
        "dtype": model_loader.get_state().get("dtype", ""),
        "peak_vram_mb": vram_after["vram_peak_mb"],
        "generation_time_sec": gen_elapsed,
        "seed": req_seed,
        "time": ts,
        "user": username,
        "user_key": user_key,
    }
    db.save_image_and_prompt(record, config.PROMPT_LIMIT)
    record.pop("user_key", None)
    return record


def generate_image_to_image(
    prompt: str = "",
    reference_image: Image.Image | None = None,
    username: str = "default",
    width: int | None = None,
    height: int | None = None,
    aspect_ratio: str | None = None,
    steps: int | None = None,
    guidance: float | None = None,
    negative_prompt: str = "",
    seed: int | None = None,
    cancel_event: threading.Event | None = None,
    ctx: JobContext | None = None,
) -> dict[str, Any]:
    """Generate an edited/conditioned image with FLUX.2 Klein image-to-image support."""
    if reference_image is None:
        raise ValueError("Attach or select an input image for Image-to-Image generation.")
    return generate_text_to_image(
        prompt=prompt,
        username=username,
        reference_image=reference_image,
        width=width,
        height=height,
        aspect_ratio=aspect_ratio,
        steps=steps,
        guidance=guidance,
        negative_prompt=negative_prompt,
        seed=seed,
        cancel_event=cancel_event,
        ctx=ctx,
    )
