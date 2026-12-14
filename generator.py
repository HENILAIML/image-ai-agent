"""Turns a prompt or reference image into an image; stores gallery records & 20-prompt history in DB."""
import gc
from pathlib import Path
import random
import threading
import time

import config
import db
import model_loader
from sizing import choose_size, fit_size
from vision_prompt import extract_embedded_image, organize_prompt

_gen_lock = threading.Lock()        # one image at a time on one GPU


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

    with _gen_lock:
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
                    "GPU out of memory even at a small size. Restart the app and try again."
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
