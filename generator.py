"""Generates photos & recorded WebM videos, handles RAM preflight, run queue, stop/cancel, and DB storage."""
from collections import deque
import gc
import math
from pathlib import Path
import random
import re
import threading
import time
import uuid

import cv2
import numpy as np
from PIL import Image, ImageDraw

import config
import db
import model_loader
from sizing import choose_size, fit_size
from vision_prompt import extract_embedded_image, organize_prompt

_gen_lock = threading.Lock()        # one generation at a time on GPU/CPU
_queue_lock = threading.Lock()
_queue_cond = threading.Condition(_queue_lock)
_jobs: dict[str, dict] = {}
_job_order: deque[str] = deque()
_worker_started = False


class GenerationCancelled(Exception):
    """Raised when a user stops an active generation job."""


def _ensure_not_cancelled(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise GenerationCancelled("Generation stopped by user.")


def _run_pipeline_once(pipe, final_prompt: str, width: int, height: int, seed: int, cancel_event: threading.Event | None):
    """Run photo/keyframe inference with step cancellation and clear FLUX error checks."""
    _ensure_not_cancelled(cancel_event)

    if config.MOCK_MODEL:
        res = pipe(
            prompt=final_prompt,
            width=width,
            height=height,
            num_inference_steps=config.STEPS,
            guidance_scale=config.GUIDANCE,
        )
        _ensure_not_cancelled(cancel_event)
        if not res or not getattr(res, "images", None):
            raise RuntimeError("Preview pipeline did not return an image.")
        return res.images[0]

    import torch

    def _on_step(pipeline, _step_idx, _timestep, callback_kwargs):
        if cancel_event is not None and cancel_event.is_set():
            pipeline._interrupt = True
            raise GenerationCancelled("Generation stopped by user.")
        return callback_kwargs

    last_error = None
    for _ in range(4):
        _ensure_not_cancelled(cancel_event)
        try:
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

            call_kwargs = {
                "prompt": final_prompt,
                "width": width,
                "height": height,
                "num_inference_steps": config.STEPS,
                "guidance_scale": config.GUIDANCE,
                "generator": torch.Generator("cpu").manual_seed(seed),
            }
            if cancel_event is not None:
                call_kwargs["callback_on_step_end"] = _on_step

            try:
                res = pipe(**call_kwargs)
            except TypeError:
                call_kwargs.pop("callback_on_step_end", None)
                res = pipe(**call_kwargs)

            _ensure_not_cancelled(cancel_event)
            images = getattr(res, "images", None) if res is not None else None
            if not images or images[0] is None:
                raise RuntimeError("FLUX model finished without returning an image.")
            return images[0]
        except GenerationCancelled:
            raise
        except MemoryError as e:
            raise RuntimeError(
                "Your PC ran out of RAM memory during FLUX generation. Close other programs or use MOCK_MODEL=1 / a GPU server."
            ) from e
        except torch.cuda.OutOfMemoryError as e:
            last_error = e
            gc.collect()
            torch.cuda.empty_cache()
            width, height = fit_size(width, height, int(width * height * 0.7))
        except Exception as e:
            raise RuntimeError(f"FLUX failed to generate image: {type(e).__name__}: {e}") from e

    raise RuntimeError(
        "GPU out of memory even after shrinking resolution. Restart the app and try again."
    ) from last_error


_MIN_DURATION_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:-|\s)?(?:minutes?|mins?)\b", re.IGNORECASE)
_SEC_DURATION_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:-|\s)?(?:seconds?|secs?)\b", re.IGNORECASE)
_SHORT_SEC_RE = re.compile(r"(?<!\d)\b(\d{1,3}(?:\.\d+)?)\s*s\b", re.IGNORECASE)


def extract_video_duration(prompt: str) -> float | None:
    """Extract a requested duration (in seconds) from a video prompt, if present."""
    text = (prompt or "").strip()
    if not text:
        return None

    m_min = _MIN_DURATION_RE.search(text)
    if m_min:
        return float(m_min.group(1)) * 60.0

    m_sec = _SEC_DURATION_RE.search(text)
    if m_sec:
        return float(m_sec.group(1))

    m_short = _SHORT_SEC_RE.search(text)
    if m_short:
        return float(m_short.group(1))

    return None


def resolve_video_duration(prompt: str = "", requested_duration=None) -> float:
    """Resolve explicit or prompt-specified video length, strictly capped at MAX_VIDEO_SECONDS (10s)."""
    max_sec = min(10.0, max(1.0, float(getattr(config, "MAX_VIDEO_SECONDS", 10.0))))
    min_sec = max(1.0, float(getattr(config, "MIN_VIDEO_SECONDS", 1.0)))

    if requested_duration is not None and not isinstance(requested_duration, bool):
        raw = str(requested_duration).strip().lower()
        if raw and raw != "auto":
            if raw.endswith("s") and not raw.endswith("ms"):
                raw = raw[:-1].strip()
            try:
                val = float(raw)
            except ValueError as exc:
                raise ValueError(
                    f"Video length must be a number between {int(min_sec)} and {int(max_sec)} seconds."
                ) from exc
            if math.isnan(val) or math.isinf(val) or val <= 0:
                raise ValueError(
                    f"Video length must be between {int(min_sec)} and {int(max_sec)} seconds."
                )
            return round(min(max_sec, max(min_sec, val)), 1)
    elif isinstance(requested_duration, bool):
        raise ValueError(f"Video length must be between {int(min_sec)} and {int(max_sec)} seconds.")

    prompt_sec = extract_video_duration(prompt)
    if prompt_sec is not None:
        return round(min(max_sec, max(min_sec, prompt_sec)), 1)

    fps = max(6, int(getattr(config, "VIDEO_FPS", 12)))
    default_sec = int(getattr(config, "VIDEO_FRAMES", 120)) / fps
    return round(min(max_sec, max(min_sec, default_sec)), 1)


def _render_video_webm(
    base_image: Image.Image,
    out_path: Path,
    prompt: str,
    width: int,
    height: int,
    cancel_event: threading.Event | None,
    duration_sec: float | None = None,
) -> tuple[int, int, float]:
    """Encode a smooth recorded WebM video clip from the generated base visual."""
    # Scale video frame cleanly for smooth browser playback & fast encoding
    max_side = 768
    scale = min(1.0, max_side / max(width, height))
    vw = max(128, int(width * scale) // 2 * 2)
    vh = max(128, int(height * scale) // 2 * 2)

    fps = max(6, config.VIDEO_FPS)
    max_sec = min(10.0, max(1.0, float(getattr(config, "MAX_VIDEO_SECONDS", 10.0))))
    target_sec = resolve_video_duration(prompt, duration_sec)
    target_sec = min(max_sec, max(1.0, target_sec))
    max_frames = int(round(max_sec * fps))
    total_frames = max(12, min(max_frames, int(round(target_sec * fps))))

    rgb_base = base_image.convert("RGB").resize((vw, vh), Image.Resampling.LANCZOS)
    src = np.asarray(rgb_base)

    tmp_path = out_path.with_name(f".tmp_{out_path.name}")
    writer = cv2.VideoWriter(str(tmp_path), cv2.VideoWriter_fourcc(*"VP80"), fps, (vw, vh))
    if not writer.isOpened():
        if tmp_path.is_file():
            tmp_path.unlink(missing_ok=True)
        raise RuntimeError("Video encoder failed to initialize WebM VideoWriter.")

    try:
        for idx in range(total_frames):
            _ensure_not_cancelled(cancel_event)
            t = idx / max(1, total_frames - 1)
            # Smooth Ken-Burns zoom + subtle pan across frames
            zoom = 1.0 + 0.14 * (0.5 - 0.5 * np.cos(np.pi * t))
            crop_w = max(64, int(vw / zoom))
            crop_h = max(64, int(vh / zoom))
            max_x = max(0, vw - crop_w)
            max_y = max(0, vh - crop_h)
            x0 = int(max_x * (0.25 + 0.5 * t))
            y0 = int(max_y * (0.5 + 0.3 * np.sin(np.pi * t)))

            cropped = src[y0:y0 + crop_h, x0:x0 + crop_w]
            frame_rgb = cv2.resize(cropped, (vw, vh), interpolation=cv2.INTER_LINEAR)

            if config.MOCK_MODEL:
                pil_frame = Image.fromarray(frame_rgb)
                draw = ImageDraw.Draw(pil_frame)
                bar_w = int((vw - 48) * t)
                draw.rectangle([24, vh - 22, 24 + bar_w, vh - 16], fill=(245, 245, 245))
                cx = int(vw * (0.2 + 0.6 * t))
                cy = int(vh * (0.5 + 0.12 * np.sin(2 * np.pi * t)))
                draw.ellipse([cx - 18, cy - 18, cx + 18, cy + 18], outline=(255, 255, 255), width=2)
                draw.text((24, 20), f"VIDEO · {(prompt or '')[:42]}", fill=(235, 235, 235))
                frame_rgb = np.asarray(pil_frame)

            frame_bgr = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR)
            writer.write(frame_bgr)
    except Exception:
        writer.release()
        if tmp_path.is_file():
            tmp_path.unlink(missing_ok=True)
        if out_path.is_file():
            out_path.unlink(missing_ok=True)
        raise

    writer.release()
    tmp_path.replace(out_path)
    return vw, vh, round(total_frames / fps, 1)


def generate_image(
    prompt: str = "",
    username: str = "default",
    reference_image=None,
    media_type: str = "photo",
    cancel_event: threading.Event | None = None,
    duration_sec=None,
):
    """Generate a photo or recorded video from text, a reference image, or both."""
    media = (media_type or "photo").strip().lower()
    if media not in ("photo", "video"):
        raise ValueError("Choose either Photo or Video before generating.")

    _ensure_not_cancelled(cancel_event)

    # Pre-flight hardware/RAM check BEFORE starting FLUX generation
    if not config.MOCK_MODEL:
        ok, preflight_msg = model_loader.check_preflight()
        if not ok:
            raise RuntimeError(preflight_msg)

    state = model_loader.get_state()
    pipe = model_loader.get_pipeline()
    if pipe is None or state["status"] != "ready":
        err_msg = state.get("error") or state.get("preflight_error") or "The model is not loaded yet."
        raise RuntimeError(err_msg)

    user_prompt = prompt or ""
    if reference_image is None:
        user_prompt, reference_image = extract_embedded_image(user_prompt)

    organized = organize_prompt(user_prompt, reference_image)
    final_prompt = organized["organized_prompt"]
    if not final_prompt:
        raise ValueError("Write a prompt or attach a reference image first.")

    requested_video_sec = 0.0
    if media == "video":
        requested_video_sec = resolve_video_duration(organized["user_prompt"] or user_prompt, duration_sec)

    size_hint = organized["user_prompt"] if reference_image is not None else final_prompt
    width, height = choose_size(size_hint)
    seed = random.randint(0, 2**31 - 1)

    with _gen_lock:
        _ensure_not_cancelled(cancel_event)
        base_image = _run_pipeline_once(pipe, final_prompt, width, height, seed, cancel_event)
        _ensure_not_cancelled(cancel_event)

        ts = int(time.time())
        config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

        actual_duration_sec = 0.0
        if media == "video":
            name = f"vid_{ts}_{seed}.webm"
            out_path = config.OUTPUT_DIR / name
            width, height, actual_duration_sec = _render_video_webm(
                base_image, out_path, final_prompt, width, height, cancel_event,
                duration_sec=requested_video_sec,
            )
        else:
            name = f"img_{ts}_{seed}.png"
            base_image.save(config.OUTPUT_DIR / name)

    user_key = (username or "default").strip().lower()
    record = {
        "file": name,
        "prompt": final_prompt,
        "user_prompt": organized["user_prompt"],
        "image_prompt": organized["image_prompt"],
        "mode": organized["mode"],
        "media_type": media,
        "duration_sec": actual_duration_sec,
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


# ---------------- RUN QUEUE & STOP / CANCEL ----------------

def _queue_worker_loop() -> None:
    while True:
        with _queue_cond:
            while not _job_order:
                _queue_cond.wait()
            job_id = _job_order.popleft()
            job = _jobs.get(job_id)
            if job is None or job["status"] != "queued":
                continue
            if job["cancel_event"].is_set():
                job["status"] = "stopped"
                job["finished_at"] = int(time.time())
                continue
            job["status"] = "running"
            job["started_at"] = time.time()

        try:
            record = generate_image(
                prompt=job["prompt"],
                username=job["username"],
                reference_image=job["reference_image"],
                media_type=job["media_type"],
                cancel_event=job["cancel_event"],
                duration_sec=job.get("duration_sec"),
            )
            with _queue_lock:
                job["status"] = "completed"
                job["result"] = record
                job["finished_at"] = int(time.time())
        except GenerationCancelled:
            with _queue_lock:
                job["status"] = "stopped"
                job["error"] = "Generation stopped by user."
                job["finished_at"] = int(time.time())
        except Exception as exc:
            with _queue_lock:
                job["status"] = "error"
                job["error"] = str(exc)
                job["finished_at"] = int(time.time())


def _ensure_worker_started() -> None:
    global _worker_started
    with _queue_lock:
        if not _worker_started:
            threading.Thread(target=_queue_worker_loop, daemon=True).start()
            _worker_started = True


def _serialize_job(job: dict, queue_pos: int = 0) -> dict:
    elapsed = 0
    if job["status"] == "running" and job.get("started_at"):
        elapsed = int(time.time() - job["started_at"])
    return {
        "id": job["id"],
        "status": job["status"],
        "media_type": job["media_type"],
        "duration_sec": job.get("duration_sec", 0.0),
        "prompt": job["display_prompt"],
        "created_at": job["created_at"],
        "elapsed_sec": elapsed,
        "queue_position": queue_pos,
        "error": job.get("error", ""),
        "result": job.get("result"),
    }


def enqueue_job(
    prompt: str,
    username: str,
    media_type: str = "photo",
    reference_image=None,
    duration_sec=None,
) -> dict:
    """Validate and place a generation job onto the FIFO run queue."""
    media = (media_type or "").strip().lower()
    if media not in ("photo", "video"):
        raise ValueError("Choose either Photo or Video before generating.")
    if not (prompt or "").strip() and reference_image is None:
        raise ValueError("Write a prompt or attach a reference image first.")

    resolved_duration = 0.0
    if media == "video":
        resolved_duration = resolve_video_duration(prompt, duration_sec)

    if not config.MOCK_MODEL:
        ok, preflight_msg = model_loader.check_preflight()
        if not ok:
            raise RuntimeError(preflight_msg)

    state = model_loader.get_state()
    if state["status"] != "ready" or model_loader.get_pipeline() is None:
        raise RuntimeError(state.get("error") or state.get("preflight_error") or "The model is not loaded yet.")

    _ensure_worker_started()
    job_id = f"job_{int(time.time())}_{uuid.uuid4().hex[:8]}"
    display_prompt = (prompt or "").strip() or "Reference image"
    if len(display_prompt) > 120:
        display_prompt = display_prompt[:117] + "..."

    job = {
        "id": job_id,
        "username": username,
        "user_key": username.strip().lower(),
        "prompt": prompt or "",
        "display_prompt": display_prompt,
        "media_type": media,
        "duration_sec": resolved_duration,
        "reference_image": reference_image,
        "status": "queued",
        "created_at": int(time.time()),
        "started_at": None,
        "finished_at": None,
        "error": "",
        "result": None,
        "cancel_event": threading.Event(),
    }

    with _queue_cond:
        _jobs[job_id] = job
        _job_order.append(job_id)
        pos = len(_job_order)
        _queue_cond.notify_all()
        return _serialize_job(job, queue_pos=pos)


def list_user_jobs(username: str) -> list[dict]:
    """Return active and recent jobs for the given user (skipping results deleted from disk)."""
    user_key = username.strip().lower()
    with _queue_lock:
        queued_positions = {jid: idx + 1 for idx, jid in enumerate(_job_order)}
        user_jobs = [j for j in _jobs.values() if j["user_key"] == user_key]
        user_jobs.sort(key=lambda j: j["created_at"], reverse=True)
        out = []
        for job in user_jobs[:20]:
            serialized = _serialize_job(job, queued_positions.get(job["id"], 0))
            res = serialized.get("result")
            if res and res.get("file"):
                if not (config.OUTPUT_DIR / Path(res["file"]).name).is_file():
                    continue
            out.append(serialized)
        return out


def stop_job(job_id: str, username: str) -> dict | None:
    """Stop a queued or running job owned by username."""
    user_key = username.strip().lower()
    with _queue_cond:
        job = _jobs.get(job_id)
        if not job or job["user_key"] != user_key:
            return None
        job["cancel_event"].set()
        if job["status"] == "queued":
            job["status"] = "stopped"
            job["error"] = "Generation stopped by user."
            job["finished_at"] = int(time.time())
            try:
                _job_order.remove(job_id)
            except ValueError:
                pass
        return _serialize_job(job, 0)


def delete_job(job_id: str, username: str) -> bool:
    """Stop (if active) and remove a job record owned by username."""
    user_key = username.strip().lower()
    with _queue_cond:
        job = _jobs.get(job_id)
        if not job or job["user_key"] != user_key:
            return False
        job["cancel_event"].set()
        try:
            _job_order.remove(job_id)
        except ValueError:
            pass
        _jobs.pop(job_id, None)
        return True


def read_history(username: str | None = None, limit: int = 100) -> list[dict]:
    """Return stored gallery photos & recorded videos newest-first."""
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
                "media_type": row.get("media_type", "video" if file_name.endswith(".webm") else "photo"),
                "duration_sec": row.get("duration_sec", 0.0),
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
            "media_type": row.get("media_type", "video" if safe_name.endswith(".webm") else "photo"),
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
    """Delete an image/video file and its DB record if owned by username."""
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
