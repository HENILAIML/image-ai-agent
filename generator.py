"""Thin compatibility facade delegating image generation and queue ops to services/."""
from __future__ import annotations

from pathlib import Path
import threading
import time
from typing import Any

import config
import db
import model_loader
from services.image_service import generate_text_to_image
from services.job_queue import JobCancelledError, JobContext, job_queue

GenerationCancelled = JobCancelledError


def _map_legacy_status(status: str) -> str:
    if status in ("loading_model", "generating", "saving"):
        return "running"
    if status == "done":
        return "completed"
    if status == "failed":
        return "error"
    if status == "cancelled":
        return "stopped"
    return status


def _to_legacy_job(job: dict[str, Any]) -> dict[str, Any]:
    out = dict(job)
    out["media_type"] = "photo"
    out["status"] = _map_legacy_status(out.get("status", "queued"))
    if out["status"] == "stopped" and not out.get("error"):
        out["error"] = "Generation stopped by user."
    return out


def generate_image(
    prompt: str = "",
    username: str = "default",
    reference_image=None,
    media_type: str = "photo",
    cancel_event: threading.Event | None = None,
    width: int | None = None,
    height: int | None = None,
    steps: int | None = None,
    guidance: float | None = None,
    negative_prompt: str = "",
    ctx: JobContext | None = None,
) -> dict[str, Any]:
    """Generate a FLUX.2 Klein image."""
    media = (media_type or "photo").strip().lower()
    if media in ("image", "text-to-image", "image-to-image"):
        media = "photo"

    if media != "photo":
        raise ValueError("Only Photo/Image generation is supported.")

    return generate_text_to_image(
        prompt=prompt,
        username=username,
        reference_image=reference_image,
        width=width,
        height=height,
        steps=steps,
        guidance=guidance,
        negative_prompt=negative_prompt,
        cancel_event=cancel_event,
        ctx=ctx,
    )


def enqueue_job(
    prompt: str,
    username: str,
    media_type: str = "photo",
    reference_image=None,
    **kwargs,
) -> dict[str, Any]:
    """Validate and place an image generation job onto the FIFO GPU job queue."""
    media = (media_type or "").strip().lower()
    if media in ("image", "text-to-image", "image-to-image"):
        media = "photo"
    if media != "photo":
        raise ValueError("Only Photo/Image generation is supported.")
    if not (prompt or "").strip() and reference_image is None:
        raise ValueError("Write a prompt or attach a reference image first.")

    if not config.MOCK_MODEL:
        ok, preflight_msg = model_loader.check_preflight()
        if not ok:
            raise RuntimeError(preflight_msg)

    state = model_loader.get_state()
    if state["status"] != "ready" or model_loader.get_pipeline() is None:
        raise RuntimeError(state.get("error") or state.get("preflight_error") or "The model is not loaded yet.")

    jtype = "image-to-image" if reference_image is not None else "text-to-image"

    def _runner(ctx: JobContext) -> dict[str, Any]:
        return generate_image(
            prompt=prompt,
            username=username,
            reference_image=reference_image,
            media_type="photo",
            cancel_event=ctx.cancel_event,
            ctx=ctx,
            **kwargs,
        )

    job = job_queue.enqueue(jtype, username=username, prompt=prompt, runner=_runner)
    return _to_legacy_job(job)


def list_user_jobs(username: str) -> list[dict[str, Any]]:
    jobs = job_queue.list_jobs(username, limit=20)
    out = []
    for j in jobs:
        res = j.get("result")
        if res and res.get("file"):
            if not (config.OUTPUT_DIR / Path(res["file"]).name).is_file():
                continue
        out.append(_to_legacy_job(j))
    return out


def stop_job(job_id: str, username: str) -> dict[str, Any] | None:
    job = job_queue.cancel_job(job_id, username)
    return _to_legacy_job(job) if job is not None else None


def delete_job(job_id: str, username: str) -> bool:
    return job_queue.delete_job(job_id, username)


def _is_legacy_video_row(row: dict[str, Any], filename: str) -> bool:
    raw_mtype = (row.get("media_type") or "").strip().lower()
    lower_name = (filename or "").lower()
    return raw_mtype == "video" or lower_name.endswith((".mp4", ".webm"))


def read_history(username: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    """Return stored gallery images newest-first, safely hiding legacy video rows."""
    user_key = username.strip().lower() if username is not None else None
    rows = db.list_images(user_key=user_key, limit=limit * 3)

    result = []
    for row in rows:
        file_name = Path(row["filename"]).name
        if _is_legacy_video_row(row, file_name):
            continue
        if (config.OUTPUT_DIR / file_name).is_file():
            rec_id = row.get("image_id") or file_name
            result.append({
                "id": rec_id,
                "image_id": rec_id,
                "file": file_name,
                "output_path": f"/outputs/{file_name}",
                "prompt": row["prompt"],
                "user_prompt": row.get("user_prompt", ""),
                "image_prompt": row.get("image_prompt", ""),
                "negative_prompt": row.get("negative_prompt", ""),
                "mode": row.get("mode", "text"),
                "media_type": "photo",
                "type": "image",
                "steps": row.get("steps", 0),
                "guidance": row.get("guidance", 0.0),
                "width": row["width"],
                "height": row["height"],
                "seed": row["seed"],
                "time": row["created_at"],
                "user": row["user_key"],
            })
        if len(result) >= limit:
            break
    return result


def read_prompts(username: str, limit: int | None = None) -> list[dict[str, Any]]:
    cap = limit if limit is not None else config.PROMPT_LIMIT
    rows = db.list_prompts(username.strip().lower(), limit=cap * 2)

    enriched = []
    for row in rows:
        safe_name = Path(row["filename"]).name if row["filename"] else ""
        if _is_legacy_video_row(row, safe_name):
            continue
        exists = bool(safe_name and (config.OUTPUT_DIR / safe_name).is_file())
        enriched.append({
            "prompt": row["prompt"],
            "file": safe_name if exists else "",
            "media_type": "photo",
            "type": "image",
            "time": row["created_at"],
            "image_exists": exists,
        })
        if len(enriched) >= cap:
            break
    return enriched


def user_owns_file(filename: str, username: str) -> bool:
    safe_name = Path(filename).name
    if safe_name != filename:
        return False
    return db.image_owned_by(safe_name, username.strip().lower())


def delete_image(filename: str, username: str) -> bool:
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
