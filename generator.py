"""Turns a prompt or reference image into an image; stores gallery records & 20-prompt history in DB."""
import gc
import logging
from pathlib import Path
import random
import threading
import time

from PIL import Image

import config
import db
import model_loader
from services.inference_lock import INFERENCE_LOCK, JobBusyError, acquire_job_lock
from sizing import choose_size, fit_size
from vision_prompt import extract_embedded_image, organize_prompt

logger = logging.getLogger(__name__)
_gen_lock = INFERENCE_LOCK        # serialized with SmolVLM analysis and OCR on shared lock


def generate_image(prompt: str = "", username: str = "default", reference_image=None):
    """Generate an image from text, a reference image, or both (default size 1024x1024)."""
    pipe = model_loader.get_pipeline()
    if pipe is None:
        raise RuntimeError("The model is not loaded yet.")

    user_prompt = prompt or ""
    if reference_image is None:
        user_prompt, reference_image = extract_embedded_image(user_prompt)

    organized = organize_prompt(user_prompt, reference_image)
    final_prompt = organized["organized_prompt"]
    if not final_prompt:
        raise ValueError("Write a prompt or attach a reference image first.")

    size_hint = organized["user_prompt"] if reference_image is not None else final_prompt
    width, height = choose_size(size_hint)
    seed = random.randint(0, 2**31 - 1)

    with acquire_job_lock():
        if config.MOCK_MODEL:
            image = pipe(
                prompt=final_prompt,
                width=width,
                height=height,
                num_inference_steps=config.STEPS,
                guidance_scale=config.GUIDANCE,
            ).images[0]
        else:
            import torch

            last_error = None
            for _ in range(4):
                try:
                    gc.collect()
                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()
                    image = pipe(
                        prompt=final_prompt,
                        width=width, height=height,
                        num_inference_steps=config.STEPS,
                        guidance_scale=config.GUIDANCE,
                        generator=torch.Generator("cpu").manual_seed(seed),
                    ).images[0]
                    break
                except torch.cuda.OutOfMemoryError as e:     # retry smaller instead of crashing
                    last_error = e
                    gc.collect()
                    torch.cuda.empty_cache()
                    width, height = fit_size(width, height, int(width * height * 0.7))
            else:
                raise RuntimeError(
                    "GPU out of memory even at a small size. Free VRAM or retry at a smaller size."
                ) from last_error

    ts = int(time.time())
    name = f"img_{ts}_{seed}.png"
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    image.save(config.OUTPUT_DIR / name)

    user_key = (username or "default").strip().lower()
    record = {
        "file": name,
        "prompt": final_prompt,
        "user_prompt": organized["user_prompt"],
        "image_prompt": organized["image_prompt"],
        "mode": organized["mode"],
        "width": width,
        "height": height,
        "seed": seed,
        "time": ts,
        "user": username,
        "user_key": user_key,
    }
    db.save_image_and_prompt(record, config.PROMPT_LIMIT)
    record.pop("user_key", None)
    return record


def generate_image_with_reference(
    image_path: Path,
    image_id: str,
    final_prompt: str,
    original_prompt: str = "",
    strength: float | None = None,
    width: int | None = None,
    height: int | None = None,
    steps: int | None = None,
    username: str = "default",
) -> dict:
    """Run reference-conditioned generation through the already-loaded Flux.2 Klein (or SDXL img2img) pipeline."""
    pipe = model_loader.get_pipeline()
    if pipe is None:
        raise RuntimeError("The model is not loaded yet.")

    clean_final = (final_prompt or "").strip() or (original_prompt or "").strip()
    if not clean_final:
        raise ValueError("A prompt is required for reference generation.")

    ref_strength = config.DEFAULT_REF_STRENGTH if strength is None else float(strength)
    if not (0.05 <= ref_strength <= 1.0):
        raise ValueError("strength must be between 0.05 and 1.0.")

    default_w, default_h = config.DEFAULT_SIZE
    req_w = int(width) if width is not None else default_w
    req_h = int(height) if height is not None else default_h
    if req_w < 256 or req_h < 256 or req_w > 2048 or req_h > 2048:
        raise ValueError("width and height must be between 256 and 2048.")
    target_w, target_h = fit_size(req_w, req_h, config.MAX_PIXELS)

    num_steps = int(steps) if steps is not None else int(config.STEPS)
    if not (1 <= num_steps <= 100):
        raise ValueError("steps must be between 1 and 100.")

    with Image.open(image_path) as ref_img:
        ref_rgb = ref_img.convert("RGB")
        ref_resized = ref_rgb.resize((target_w, target_h), Image.Resampling.LANCZOS)

    seed = random.randint(0, 2**31 - 1)
    with acquire_job_lock():
        if config.MOCK_MODEL:
            image = pipe(
                prompt=clean_final,
                image=ref_resized,
                strength=ref_strength,
                width=target_w,
                height=target_h,
                num_inference_steps=num_steps,
                guidance_scale=config.GUIDANCE,
            ).images[0]
        else:
            import math
            import torch

            is_sdxl = hasattr(pipe, "unet") and hasattr(pipe, "text_encoder_2")
            run_pipe = pipe
            if is_sdxl:
                from diffusers import StableDiffusionXLImg2ImgPipeline

                run_pipe = StableDiffusionXLImg2ImgPipeline.from_pipe(pipe)

            last_error = None
            cur_w, cur_h = target_w, target_h
            cur_ref = ref_resized
            for _ in range(4):
                try:
                    gc.collect()
                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()
                    if is_sdxl:
                        effective_steps = max(num_steps, math.ceil(1.0 / ref_strength))
                        image = run_pipe(
                            prompt=clean_final,
                            image=cur_ref,
                            strength=ref_strength,
                            num_inference_steps=effective_steps,
                            guidance_scale=config.GUIDANCE,
                            original_size=(cur_w, cur_h),
                            target_size=(cur_w, cur_h),
                            generator=torch.Generator("cpu").manual_seed(seed),
                        ).images[0]
                    else:
                        image = run_pipe(
                            prompt=clean_final,
                            image=cur_ref,
                            width=cur_w,
                            height=cur_h,
                            num_inference_steps=num_steps,
                            guidance_scale=config.GUIDANCE,
                            generator=torch.Generator("cpu").manual_seed(seed),
                        ).images[0]
                    target_w, target_h = cur_w, cur_h
                    break
                except torch.cuda.OutOfMemoryError as e:
                    last_error = e
                    gc.collect()
                    torch.cuda.empty_cache()
                    cur_w, cur_h = fit_size(cur_w, cur_h, int(cur_w * cur_h * 0.7))
                    cur_ref = ref_rgb.resize((cur_w, cur_h), Image.Resampling.LANCZOS)
            else:
                raise RuntimeError(
                    "GPU out of memory even at a small size. Free VRAM or retry at a smaller size."
                ) from last_error

    ts = int(time.time())
    name = f"img_{ts}_{seed}.png"
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    image.save(config.OUTPUT_DIR / name)

    clean_original = (original_prompt or "").strip()
    user_key = (username or "default").strip().lower()
    record = {
        "file": name,
        "prompt": clean_final,
        "original_prompt": clean_original,
        "enhanced_prompt": clean_final,
        "user_prompt": clean_original,
        "image_prompt": f"ref:{image_id} (strength={ref_strength:.2f})",
        "mode": "reference",
        "reference_image_id": image_id,
        "strength": round(ref_strength, 3),
        "width": target_w,
        "height": target_h,
        "seed": seed,
        "time": ts,
        "user": username,
        "user_key": user_key,
    }
    db.save_image_and_prompt(record, config.PROMPT_LIMIT)
    record.pop("user_key", None)
    logger.info(
        "Generated reference file=%s (%dx%d, steps=%d, strength=%.2f) for user=%s",
        name,
        target_w,
        target_h,
        num_steps,
        ref_strength,
        user_key,
    )
    return record


def read_history(username: str | None = None, limit: int = 100) -> list[dict]:
    """Return stored gallery images newest-first, filtered by user when given."""
    user_key = username.strip().lower() if username is not None else None
    rows = db.list_images(user_key=user_key, limit=limit * 2)

    result = []
    for row in rows:
        file_name = Path(row["filename"]).name
        if (config.OUTPUT_DIR / file_name).is_file():
            result.append({
                "file": file_name,
                "prompt": row["prompt"],
                "user_prompt": row["user_prompt"],
                "image_prompt": row["image_prompt"],
                "mode": row["mode"],
                "reference_image_id": row.get("reference_image_id", ""),
                "strength": row.get("strength"),
                "width": row["width"],
                "height": row["height"],
                "seed": row["seed"],
                "time": row["created_at"],
                "user": row["user_key"],
            })
        if len(result) >= limit:
            break
    return result


def read_prompts(username: str, limit: int | None = None) -> list[dict]:
    """Return up to `limit` (default 20) recent prompts sent by the user."""
    cap = limit if limit is not None else config.PROMPT_LIMIT
    rows = db.list_prompts(username.strip().lower(), limit=cap)

    enriched = []
    for row in rows:
        safe_name = Path(row["filename"]).name if row["filename"] else ""
        exists = bool(safe_name and (config.OUTPUT_DIR / safe_name).is_file())
        enriched.append({
            "prompt": row["prompt"],
            "file": safe_name if exists else "",
            "time": row["created_at"],
            "image_exists": exists,
        })
    return enriched


def user_owns_file(filename: str, username: str) -> bool:
    """Return True if the file exists in DB gallery for this user."""
    safe_name = Path(filename).name
    if safe_name != filename:
        return False
    return db.image_owned_by(safe_name, username.strip().lower())


def delete_image(filename: str, username: str) -> bool:
    """Delete an image file and its DB record if owned by username."""
    safe_name = Path(filename).name
    if not safe_name or safe_name != filename:
        return False

    if not db.delete_image_record(safe_name, username.strip().lower()):
        return False

    target = (config.OUTPUT_DIR / safe_name).resolve()
    output_root = config.OUTPUT_DIR.resolve()
    if output_root in target.parents and target.is_file():
        for attempt in range(5):
            try:
                target.unlink()
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.05)
    return True
