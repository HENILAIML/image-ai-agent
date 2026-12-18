"""Thin compatibility facade delegating image/video generation and queue ops to services/."""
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
from services.video_service import generate_video, validate_video_frames
from vision_prompt import extract_embedded_image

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
    jtype = out.get("job_type", "text-to-image")
    out["media_type"] = "video" if "video" in jtype else "photo"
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
    duration_sec=None,
    num_frames: int | None = None,
    width: int | None = None,
    height: int | None = None,
    steps: int | None = None,
    guidance: float | None = None,
    negative_prompt: str = "",
    style: str = "Realistic",
    camera: str = "static",
    fit_mode: str = "center_crop",
    source_image_id: str = "",
    image_description: str = "",
    use_enhancer: bool = True,
    ctx: JobContext | None = None,
) -> dict[str, Any]:
    """Generate a FLUX.2 Klein image or LTX-Video MP4 clip."""
    media = (media_type or "photo").strip().lower()
    if media in ("image", "text-to-image"):
        media = "photo"
    elif media in ("text-to-video", "image-to-video"):
        media = "video"

    if media not in ("photo", "video"):
        raise ValueError("Choose either Photo or Video before generating.")

    if media == "video":
        resolved_frames = num_frames
        if resolved_frames is None and duration_sec is not None and str(duration_sec).strip().lower() not in ("", "auto"):
            fps = max(8, min(30, int(getattr(config, "VIDEO_FPS", 24))))
            raw_sec = float(duration_sec)
            if raw_sec <= 0:
                raise ValueError("Video duration must be positive.")
            approx_n = max(1, round((raw_sec * fps - 1) / 8))
            resolved_frames = min(int(getattr(config, "MAX_VIDEO_FRAMES", 97)), 8 * approx_n + 1)

        if reference_image is None and prompt:
            prompt, reference_image = extract_embedded_image(prompt)

        return generate_video(
            prompt=prompt,
            username=username,
            reference_image=reference_image,
            source_image_id=source_image_id,
            image_description=image_description,
            style=style,
            camera=camera,
            use_enhancer=use_enhancer,
            negative_prompt=negative_prompt,
            fit_mode=fit_mode,
            width=width,
            height=height,
            num_frames=resolved_frames,
            steps=steps,
            guidance=guidance,
            cancel_event=cancel_event,
            ctx=ctx,
        )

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
    duration_sec=None,
    num_frames: int | None = None,
    **kwargs,
) -> dict[str, Any]:
    """Validate and place a photo or video job onto the shared FIFO GPU job queue."""
    media = (media_type or "").strip().lower()
    if media not in ("photo", "video"):
        raise ValueError("Choose either Photo or Video before generating.")
    if not (prompt or "").strip() and reference_image is None:
        raise ValueError("Write a prompt or attach a reference image first.")

    if not config.MOCK_MODEL and media == "photo":
        ok, preflight_msg = model_loader.check_preflight()
        if not ok:
            raise RuntimeError(preflight_msg)

    if media == "photo":
        state = model_loader.get_state()
        if state["status"] != "ready" or model_loader.get_pipeline() is None:
            raise RuntimeError(state.get("error") or state.get("preflight_error") or "The model is not loaded yet.")

    if media == "video":
        if num_frames is not None:
            validate_video_frames(num_frames)
        elif duration_sec is not None and str(duration_sec).strip().lower() not in ("", "auto"):
            try:
                raw_sec = float(duration_sec)
            except (TypeError, ValueError) as exc:
                raise ValueError("duration_sec must be a number.") from exc
            if raw_sec <= 0:
                raise ValueError("Video duration must be positive.")

    jtype = "text-to-image" if media == "photo" else ("image-to-video" if reference_image is not None else "text-to-video")

    def _runner(ctx: JobContext) -> dict[str, Any]:
        return generate_image(
            prompt=prompt,
            username=username,
            reference_image=reference_image,
            media_type=media,
            cancel_event=ctx.cancel_event,
            duration_sec=duration_sec,
            num_frames=num_frames,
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


def read_history(username: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    """Return stored gallery images & generated videos newest-first."""
    user_key = username.strip().lower() if username is not None else None
    rows = db.list_images(user_key=user_key, limit=limit * 2)

    result = []
    for row in rows:
        file_name = Path(row["filename"]).name
        if (config.OUTPUT_DIR / file_name).is_file():
            raw_mtype = row.get("media_type") or ("video" if file_name.lower().endswith((".mp4", ".webm")) else "photo")
            is_vid = raw_mtype == "video" or file_name.lower().endswith((".mp4", ".webm"))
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
                "media_type": "video" if is_vid else "photo",
                "type": "video" if is_vid else "image",
                "source_image_id": row.get("source_image_id", ""),
                "duration_sec": row.get("duration_sec", 0.0),
                "num_frames": row.get("num_frames", 0),
                "fps": row.get("fps", 0),
                "steps": row.get("steps", 0),
                "guidance": row.get("guidance", 0.0),
                "has_audio": False if is_vid else None,
                "width": row["width"],
                "height": row["height"],
                "seed": row["seed"],
                "time": row["created_at"],
                "user": row["user_key"],
            })
        if len(result) >= limit:
            break
    return result


def read_video_history(username: str, limit: int = 50) -> list[dict[str, Any]]:
    """Return only generated videos for username."""
    items = read_history(username=username, limit=limit * 2)
    return [it for it in items if it.get("type") == "video"][:limit]


def read_prompts(username: str, limit: int | None = None) -> list[dict[str, Any]]:
    cap = limit if limit is not None else config.PROMPT_LIMIT
    rows = db.list_prompts(username.strip().lower(), limit=cap)

    enriched = []
    for row in rows:
        safe_name = Path(row["filename"]).name if row["filename"] else ""
        exists = bool(safe_name and (config.OUTPUT_DIR / safe_name).is_file())
        mtype = row.get("media_type", "video" if safe_name.lower().endswith((".mp4", ".webm")) else "photo")
        enriched.append({
            "prompt": row["prompt"],
            "file": safe_name if exists else "",
            "media_type": mtype,
            "type": "video" if mtype == "video" else "image",
            "time": row["created_at"],
            "image_exists": exists,
        })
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
