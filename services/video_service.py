"""Real AI video generation service using Lightricks/LTX-Video (diffusers) or optional ComfyUI."""
from __future__ import annotations

import gc
import inspect
from io import BytesIO
import json
import logging
import os
from pathlib import Path
import random
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps, UnidentifiedImageError

import config
import db
from services.job_queue import JobCancelledError, JobContext
from services.model_manager import get_memory_snapshot, model_manager, select_torch_dtype

logger = logging.getLogger(__name__)

_ALLOWED_PIL_FORMATS = {
    "JPEG": ".jpg",
    "PNG": ".png",
    "WEBP": ".webp",
}

STYLE_RULES = {
    "cartoon/anime": (
        "keep the same character design, same colors, same outlines, flat cartoon shading, "
        "smooth 2D animation, consistent face and proportions, simple clean motion, no realistic skin or textures"
    ),
    "realistic": (
        "photorealistic, natural motion, correct physics, same subject identity, consistent lighting and shadows"
    ),
    "3d/pixar-like": (
        "3D animated movie look, same character model, consistent materials, smooth natural movement"
    ),
    "illustration/painting": (
        "keep the brush style and color palette, gentle motion, consistent look"
    ),
    "car/driving": (
        "photorealistic driving shot, same color, same body shape, headlights, wheels, grille, "
        "natural wheel rotation, realistic road reflection, consistent lighting"
    ),
    "other": "natural smooth motion, consistent appearance and lighting",
}

CAMERA_DESCRIPTIONS = {
    "static": "locked static camera",
    "slow zoom in": "slow smooth zoom in",
    "slow zoom out": "slow smooth zoom out",
    "pan left": "gentle camera pan left",
    "pan right": "gentle camera pan right",
    "follow subject": "smooth camera tracking following the subject",
}

DEFAULT_VIDEO_NEGATIVE_PROMPT = (
    "different character, changed colors, extra limbs, deformed face, flickering, "
    "sudden camera jump, blurry, distorted"
)
CAR_NEGATIVE_EXTRA = "floating car, sliding sideways, duplicated wheels, changing car model"


def enhance_video_prompt(
    motion_prompt: str,
    image_description: str = "",
    style: str = "Realistic",
    camera: str = "static",
    use_enhancer: bool = True,
    negative_prompt: str = "",
) -> tuple[str, str]:
    """Deterministically build enhanced video prompt and negative prompt (no extra LLM)."""
    motion = " ".join((motion_prompt or "").split()).strip()
    desc = " ".join((image_description or "").split()).strip()
    neg = " ".join((negative_prompt or "").split()).strip()

    style_key = (style or "Realistic").strip().lower()
    is_car = style_key == "car/driving"

    if not use_enhancer:
        base_prompt = f"{desc}, {motion}".strip(", ") if desc and motion else (motion or desc)
        default_neg = DEFAULT_VIDEO_NEGATIVE_PROMPT + (f", {CAR_NEGATIVE_EXTRA}" if is_car else "")
        return base_prompt, neg or default_neg

    parts: list[str] = []
    if desc:
        parts.append(desc)
    if motion:
        parts.append(motion)

    cam_key = (camera or "static").strip().lower()
    cam_text = CAMERA_DESCRIPTIONS.get(cam_key, cam_key if cam_key else "locked static camera")
    parts.append(cam_text)

    style_text = STYLE_RULES.get(style_key, STYLE_RULES["other"])
    parts.append(style_text)
    parts.append("gentle smooth motion, stable composition")

    final_prompt = ", ".join(p for p in parts if p)
    default_neg = DEFAULT_VIDEO_NEGATIVE_PROMPT + (f", {CAR_NEGATIVE_EXTRA}" if is_car else "")
    return final_prompt, neg or default_neg


def validate_video_frames(num_frames: int | str | None) -> int:
    """Validate frame count against LTX-Video 8n+1 rule and safe bounds."""
    if num_frames is None or num_frames == "":
        return int(getattr(config, "DEFAULT_VIDEO_FRAMES", 49))
    try:
        val = int(num_frames)
    except (TypeError, ValueError) as exc:
        raise ValueError("num_frames must be an integer following the 8n+1 rule (e.g., 25, 49, 65, 81).") from exc

    min_f = int(getattr(config, "MIN_VIDEO_FRAMES", 9))
    max_f = int(getattr(config, "MAX_VIDEO_FRAMES", 97))
    if val < min_f or val > max_f:
        raise ValueError(f"num_frames must be between {min_f} and {max_f} (got {val}).")
    if (val - 1) % 8 != 0:
        raise ValueError(
            f"LTX-Video requires num_frames to follow 8n+1 (e.g., 9, 17, 25, 33, 41, 49, 57, 65, 73, 81, 89, 97); got {val}."
        )
    return val


def validate_video_dimensions(width: int | str | None, height: int | str | None) -> tuple[int, int]:
    """Validate video width & height (divisible by 32, within configured safe limits)."""
    def_w = int(getattr(config, "VIDEO_WIDTH", 704))
    def_h = int(getattr(config, "VIDEO_HEIGHT", 480))
    max_w = int(getattr(config, "MAX_VIDEO_WIDTH", 768))
    max_h = int(getattr(config, "MAX_VIDEO_HEIGHT", 512))

    w = def_w if width is None or width == "" else int(width)
    h = def_h if height is None or height == "" else int(height)

    if w < 256 or h < 256:
        raise ValueError("Video width and height must be at least 256 pixels.")
    if w > max_w or h > max_h:
        raise ValueError(f"Video size {w}x{h} exceeds safe limit {max_w}x{max_h}.")
    if w % 32 != 0 or h % 32 != 0:
        raise ValueError(f"LTX-Video requires width and height divisible by 32 (got {w}x{h}).")
    return w, h


def resolve_frames_from_duration(duration: float | str, fps: int = 24) -> tuple[int, float, str]:
    """Convert desired duration (seconds) * fps to nearest valid LTX 8n+1 frame count."""
    try:
        raw_sec = float(duration)
    except (TypeError, ValueError) as exc:
        raise ValueError("duration must be a number in seconds.") from exc
    if raw_sec <= 0:
        raise ValueError("Video duration must be positive.")

    min_f = int(getattr(config, "MIN_VIDEO_FRAMES", 9))
    max_f = int(getattr(config, "MAX_VIDEO_FRAMES", 97))
    target_frames = max(min_f, min(max_f, int(round(raw_sec * max(8, fps)))))
    n = max(1, round((target_frames - 1) / 8))
    snapped = max(min_f, min(max_f, 8 * n + 1))
    actual_sec = round(snapped / max(8, fps), 2)
    note = ""
    if snapped != round(raw_sec * fps):
        note = f"Adjusted {raw_sec:.1f}s @ {fps}fps to {snapped} frames ({actual_sec}s, LTX 8n+1 rule)."
    return snapped, actual_sec, note


def round_video_dimensions(width: int | str | None, height: int | str | None) -> tuple[int, int, str]:
    """Clamp video dimensions to T4 safe bounds and round to multiples of 32."""
    def_w = int(getattr(config, "VIDEO_WIDTH", 512))
    def_h = int(getattr(config, "VIDEO_HEIGHT", 320))
    max_w = int(getattr(config, "MAX_VIDEO_WIDTH", 768))
    max_h = int(getattr(config, "MAX_VIDEO_HEIGHT", 512))

    raw_w = def_w if width is None or width == "" else int(width)
    raw_h = def_h if height is None or height == "" else int(height)

    clamped_w = max(256, min(max_w, raw_w))
    clamped_h = max(256, min(max_h, raw_h))
    rw = max(256, min(max_w, int(round(clamped_w / 32.0)) * 32))
    rh = max(256, min(max_h, int(round(clamped_h / 32.0)) * 32))
    note = ""
    if (rw, rh) != (raw_w, raw_h):
        note = f"Adjusted size {raw_w}x{raw_h} to {rw}x{rh} (multiple of 32, T4 limit {max_w}x{max_h})."
    return rw, rh, note


def validate_video_steps(steps: int | str | None) -> int:
    if steps is None or steps == "":
        return int(getattr(config, "VIDEO_STEPS", 8))
    val = int(steps)
    max_steps = int(getattr(config, "MAX_VIDEO_STEPS", 20))
    if val < 1 or val > max_steps:
        raise ValueError(f"Video steps must be between 1 and {max_steps}.")
    return val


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


def prepare_image_for_video(
    image: Image.Image,
    target_w: int,
    target_h: int,
    fit_mode: str = "center_crop",
) -> Image.Image:
    """Resize an RGB image preserving aspect ratio using center_crop or letterbox."""
    rgb = image.convert("RGB")
    src_w, src_h = rgb.size
    if src_w == target_w and src_h == target_h:
        return rgb

    mode = (fit_mode or "center_crop").strip().lower()
    if mode not in ("center_crop", "letterbox"):
        raise ValueError("fit_mode must be 'center_crop' or 'letterbox'.")

    if mode == "letterbox":
        scale = min(target_w / max(1, src_w), target_h / max(1, src_h))
        nw = max(1, int(round(src_w * scale)))
        nh = max(1, int(round(src_h * scale)))
        resized = rgb.resize((nw, nh), Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", (target_w, target_h), (0, 0, 0))
        canvas.paste(resized, ((target_w - nw) // 2, (target_h - nh) // 2))
        return canvas

    scale = max(target_w / max(1, src_w), target_h / max(1, src_h))
    nw = max(target_w, int(round(src_w * scale)))
    nh = max(target_h, int(round(src_h * scale)))
    resized = rgb.resize((nw, nh), Image.Resampling.LANCZOS)
    left = max(0, (nw - target_w) // 2)
    top = max(0, (nh - target_h) // 2)
    return resized.crop((left, top, left + target_w, top + target_h))


def _resolve_video_dtype(torch_mod, has_gpu: bool, gpu_id: int = 1):
    if not has_gpu:
        return torch_mod.float32, "float32"
    return select_torch_dtype(gpu_id=gpu_id, dtype_pref=str(getattr(config, "VIDEO_DTYPE", "auto")))


def _download_ltx_distilled_components(repo_id: str, ckpt_name: str, token: str | None) -> tuple[str, str]:
    """Download ONLY lightweight pipeline configs/text_encoder + the single 2B distilled checkpoint."""
    from huggingface_hub import hf_hub_download, snapshot_download

    ok_disk, disk_msg, _ = model_manager.check_disk_before_download()
    if not ok_disk:
        raise RuntimeError(disk_msg)

    snap_kwargs: dict[str, Any] = {
        "repo_id": repo_id,
        "allow_patterns": [
            "model_index.json",
            "scheduler/*",
            "tokenizer/*",
            "text_encoder/*",
        ],
        "max_workers": 2,
    }
    dl_kwargs: dict[str, Any] = {"repo_id": repo_id, "filename": ckpt_name}
    if token:
        snap_kwargs["token"] = token
        dl_kwargs["token"] = token

    base_folder = snapshot_download(**snap_kwargs)
    ckpt_file = hf_hub_download(**dl_kwargs)
    return base_folder, ckpt_file


def _create_mock_ltx_pipeline(is_i2v: bool):
    """Lightweight deterministic frame generator used ONLY when config.MOCK_MODEL is True."""
    from types import SimpleNamespace

    def _mock_call(
        prompt: str = "",
        image: Image.Image | None = None,
        height: int = 480,
        width: int = 704,
        num_frames: int = 49,
        **_kwargs,
    ):
        frames: list[Image.Image] = []
        base = image.convert("RGB").resize((width, height), Image.Resampling.LANCZOS) if image is not None else None
        for idx in range(num_frames):
            if base is not None and idx == 0:
                frames.append(base.copy())
                continue
            if base is not None:
                frame = base.copy()
                draw = ImageDraw.Draw(frame)
                x = int(width * ((idx % max(1, num_frames)) / max(1, num_frames)))
                draw.line([(x, height - 6), (min(width, x + 28), height - 6)], fill=(255, 255, 255), width=2)
                frames.append(frame)
            else:
                frame = Image.new("RGB", (width, height), (16, 18, 24))
                draw = ImageDraw.Draw(frame)
                t = idx / max(1, num_frames - 1)
                cx = int(width * (0.15 + 0.7 * t))
                cy = int(height * (0.5 + 0.15 * np.sin(2 * np.pi * t)))
                draw.ellipse([cx - 24, cy - 24, cx + 24, cy + 24], outline=(149, 193, 31), width=3)
                draw.text((20, 20), f"LTX MOCK · {(prompt or '')[:40]}", fill=(240, 240, 240))
                frames.append(frame)
        return SimpleNamespace(frames=[frames])

    return _mock_call


def _get_ltx_pipeline(is_i2v: bool):
    """Load Lightricks/LTX-Video 2B Distilled checkpoint ONLY onto GPU 1 (or GPU 0 if single GPU)."""
    target_cls_name = "LTXImageToVideoPipeline" if is_i2v else "LTXPipeline"
    vid_gpu = model_manager.resolve_slot_for_kind("video")

    def _loader():
        if config.MOCK_MODEL:
            return {
                "pipeline": _create_mock_ltx_pipeline(is_i2v=is_i2v),
                "model_id": f"mock-{config.VIDEO_CHECKPOINT_FILE}",
                "device": "CPU (Preview)",
                "dtype": "mock",
                "offload": "none",
            }

        import os
        import torch
        from diffusers import (
            AutoencoderKLLTXVideo,
            LTXImageToVideoPipeline,
            LTXPipeline,
            LTXVideoTransformer3DModel,
        )

        has_gpu = torch.cuda.is_available()
        dtype, dtype_name = _resolve_video_dtype(torch, has_gpu, gpu_id=vid_gpu)
        cls = LTXImageToVideoPipeline if is_i2v else LTXPipeline
        repo_id = config.VIDEO_MODEL_REPO
        ckpt_name = getattr(config, "VIDEO_CHECKPOINT_FILE", "ltxv-2b-0.9.8-distilled.safetensors")
        explicit_path = (getattr(config, "VIDEO_MODEL_PATH", "") or "").strip()
        hf_token = (getattr(config, "HF_TOKEN", "") or "").strip() or None

        if explicit_path and os.path.isdir(explicit_path):
            pipe = cls.from_pretrained(explicit_path, torch_dtype=dtype)
            model_id = explicit_path
        elif explicit_path and os.path.isfile(explicit_path):
            base_folder, _ = _download_ltx_distilled_components(repo_id, ckpt_name, hf_token)
            transformer = LTXVideoTransformer3DModel.from_single_file(explicit_path, torch_dtype=dtype)
            vae = AutoencoderKLLTXVideo.from_single_file(explicit_path, torch_dtype=dtype)
            pipe = cls.from_pretrained(base_folder, transformer=transformer, vae=vae, torch_dtype=dtype)
            model_id = explicit_path
        else:
            base_folder, ckpt_file = _download_ltx_distilled_components(repo_id, ckpt_name, hf_token)
            transformer = LTXVideoTransformer3DModel.from_single_file(ckpt_file, torch_dtype=dtype)
            vae = AutoencoderKLLTXVideo.from_single_file(ckpt_file, torch_dtype=dtype)
            pipe = cls.from_pretrained(base_folder, transformer=transformer, vae=vae, torch_dtype=dtype)
            model_id = f"{repo_id}/{ckpt_name}"

        if has_gpu and getattr(config, "VIDEO_FP8_CAST", False):
            try:
                pipe.transformer.enable_layerwise_casting(
                    storage_dtype=torch.float8_e4m3fn,
                    compute_dtype=dtype,
                )
            except Exception as exc:
                logger.warning("[VideoService] FP8 layerwise casting unavailable: %s", exc)

        offload_mode = str(getattr(config, "VIDEO_OFFLOAD", "auto")).lower()
        if has_gpu:
            idx = max(0, min(torch.cuda.device_count() - 1, int(vid_gpu)))
            vram_gb = torch.cuda.get_device_properties(idx).total_memory / 1024**3
            if offload_mode == "auto":
                # T5-XXL + 2B transformer + 3D VAE > 14.5 GB T4 VRAM together, so enable model CPU offload on T4
                offload_mode = "none" if vram_gb >= 32 else "model" if vram_gb >= 10 else "sequential"
            if offload_mode == "none":
                pipe.to(f"cuda:{idx}")
            elif offload_mode == "sequential":
                pipe.enable_sequential_cpu_offload(gpu_id=idx)
            else:
                pipe.enable_model_cpu_offload(gpu_id=idx)
        else:
            offload_mode = "cpu"

        for fn_name in ("enable_tiling", "enable_slicing"):
            fn = getattr(getattr(pipe, "vae", None), fn_name, None)
            if callable(fn):
                try:
                    fn()
                except Exception:
                    pass

        return {
            "pipeline": pipe,
            "model_id": model_id,
            "device": f"cuda:{vid_gpu}" if has_gpu else "CPU",
            "dtype": dtype_name,
            "offload": offload_mode,
        }

    pipe, _ = model_manager.ensure_loaded("video", _loader, gpu_id=vid_gpu)

    # Convert between LTXPipeline <-> LTXImageToVideoPipeline in-place without reloading weights
    if not config.MOCK_MODEL and pipe is not None and type(pipe).__name__ != target_cls_name:
        from diffusers import LTXImageToVideoPipeline, LTXPipeline

        target_cls = LTXImageToVideoPipeline if is_i2v else LTXPipeline
        if hasattr(target_cls, "from_pipe"):
            pipe = target_cls.from_pipe(pipe)
            status = model_manager.get_status(kind="video")
            model_manager.set_loaded_state(
                "video",
                pipe,
                model_id=status.get("model_id", ""),
                device=status.get("device", ""),
                dtype=status.get("dtype", ""),
                offload=status.get("offload", ""),
                load_seconds=status.get("load_seconds", 0.0),
                gpu_id=vid_gpu,
            )
    return pipe


def _export_mp4_atomic(frames: list[Any], out_path: Path, fps: int) -> None:
    """Write a silent H.264 MP4 file atomically using imageio-ffmpeg (preferred) or OpenCV fallback."""
    if not frames:
        raise RuntimeError("Video pipeline returned 0 frames.")

    pil_or_np = []
    for f in frames:
        if isinstance(f, Image.Image):
            pil_or_np.append(np.asarray(f.convert("RGB")))
        else:
            arr = np.asarray(f)
            if arr.dtype != np.uint8:
                arr = np.clip(arr * 255.0 if arr.max() <= 1.0 else arr, 0, 255).astype(np.uint8)
            pil_or_np.append(arr)

    tmp_path = out_path.with_name(f".tmp_{out_path.name}")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        try:
            import imageio
            import imageio_ffmpeg  # noqa: F401

            with imageio.get_writer(
                str(tmp_path),
                fps=fps,
                codec="libx264",
                quality=7,
                macro_block_size=16,
                ffmpeg_params=["-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an"],
            ) as writer:
                for arr in pil_or_np:
                    writer.append_data(arr)
            tmp_path.replace(out_path)
            return
        except ImportError:
            pass

        h, w = pil_or_np[0].shape[:2]
        writer = None
        # On Windows without imageio-ffmpeg, OpenCV's avc1/OpenH264 probe can raise fatal 0xc0000008 in threads.
        fourccs = ("mp4v", "avc1") if os.name == "nt" else ("avc1", "mp4v")
        for fourcc in fourccs:
            cand = cv2.VideoWriter(str(tmp_path), cv2.VideoWriter_fourcc(*fourcc), float(fps), (w, h))
            if cand.isOpened():
                writer = cand
                break
            cand.release()
        if writer is None:
            raise RuntimeError("Could not initialize MP4 VideoWriter. Install imageio and imageio-ffmpeg.")

        try:
            for arr in pil_or_np:
                writer.write(cv2.cvtColor(arr, cv2.COLOR_RGB2BGR))
        finally:
            writer.release()

        if not tmp_path.is_file() or tmp_path.stat().st_size == 0:
            raise RuntimeError("Video encoder produced an empty MP4 file.")
        tmp_path.replace(out_path)
    except Exception:
        if tmp_path.is_file():
            tmp_path.unlink(missing_ok=True)
        if out_path.is_file():
            out_path.unlink(missing_ok=True)
        raise


def _run_comfyui_video(
    prompt: str,
    negative_prompt: str,
    width: int,
    height: int,
    num_frames: int,
    fps: int,
    steps: int,
    guidance: float,
    seed: int,
    reference_image: Image.Image | None,
    out_path: Path,
    ctx: JobContext | None,
) -> None:
    """Optional ComfyUI API workflow runner when VIDEO_BACKEND=comfyui and COMFYUI_URL is set."""
    base_url = (getattr(config, "COMFYUI_URL", "") or "").rstrip("/")
    if not base_url:
        raise RuntimeError("COMFYUI_URL is not configured.")

    workflow_path = getattr(config, "COMFYUI_WORKFLOW_PATH", "")
    if not workflow_path or not os.path.isfile(workflow_path):
        raise RuntimeError(
            "COMFYUI_WORKFLOW_PATH is required when VIDEO_BACKEND=comfyui (provide a valid LTX ComfyUI API JSON)."
        )

    workflow = json.loads(Path(workflow_path).read_text(encoding="utf-8"))
    raw_json = json.dumps(workflow)
    raw_json = (
        raw_json.replace("__PROMPT__", json.dumps(prompt)[1:-1])
        .replace("__NEGATIVE_PROMPT__", json.dumps(negative_prompt)[1:-1])
        .replace("__WIDTH__", str(width))
        .replace("__HEIGHT__", str(height))
        .replace("__FRAMES__", str(num_frames))
        .replace("__FPS__", str(fps))
        .replace("__STEPS__", str(steps))
        .replace("__SEED__", str(seed))
    )
    payload = {"prompt": json.loads(raw_json), "client_id": f"hkstudio-{uuid.uuid4().hex[:8]}"}

    if ctx is not None:
        ctx.set_stage("generating", 25, "Submitting workflow to ComfyUI...", cancellable=True)

    req = urllib.request.Request(
        f"{base_url}/prompt",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        queued = json.loads(resp.read().decode("utf-8"))
    prompt_id = queued.get("prompt_id")
    if not prompt_id:
        raise RuntimeError("ComfyUI did not return a prompt_id.")

    for _ in range(600):
        if ctx is not None:
            ctx.raise_if_cancelled()
        with urllib.request.urlopen(f"{base_url}/history/{urllib.parse.quote(prompt_id)}", timeout=15) as hresp:
            hist = json.loads(hresp.read().decode("utf-8"))
        if prompt_id in hist:
            outputs = hist[prompt_id].get("outputs") or {}
            for node_out in outputs.values():
                for key in ("gifs", "videos", "images"):
                    items = node_out.get(key) or []
                    if items:
                        item = items[0]
                        qs = urllib.parse.urlencode({
                            "filename": item["filename"],
                            "subfolder": item.get("subfolder", ""),
                            "type": item.get("type", "output"),
                        })
                        with urllib.request.urlopen(f"{base_url}/view?{qs}", timeout=60) as dl:
                            out_path.parent.mkdir(parents=True, exist_ok=True)
                            out_path.write_bytes(dl.read())
                        return
            raise RuntimeError("ComfyUI finished without producing a video output.")
        time.sleep(1.0)
    raise RuntimeError("ComfyUI video generation timed out.")


def _run_ltx_inference(
    pipe: Any,
    is_i2v: bool,
    prompt: str,
    negative_prompt: str,
    prepared_image: Image.Image | None,
    width: int,
    height: int,
    num_frames: int,
    fps: int,
    steps: int,
    guidance: float,
    seed: int,
    cancel_event: threading.Event | None,
    ctx: JobContext | None,
) -> list[Any]:
    if cancel_event is not None and cancel_event.is_set():
        raise JobCancelledError("Video generation cancelled by user.")

    if config.MOCK_MODEL:
        sig_params = inspect.signature(pipe.__call__).parameters
        mock_kwargs: dict[str, Any] = {
            "prompt": prompt,
            "image": prepared_image,
            "width": width,
            "height": height,
            "num_frames": num_frames,
            "num_inference_steps": steps,
            "guidance_scale": guidance,
        }
        if "negative_prompt" in sig_params and negative_prompt:
            mock_kwargs["negative_prompt"] = negative_prompt
        res = pipe(**mock_kwargs)
        return res.frames[0]

    import torch

    def _on_step(pipeline, step_idx, _timestep, callback_kwargs):
        if cancel_event is not None and cancel_event.is_set():
            pipeline._interrupt = True
            raise JobCancelledError("Video generation cancelled by user.")
        if ctx is not None:
            pct = 20 + int(((step_idx + 1) / max(1, steps)) * 65)
            ctx.set_stage("generating", min(85, pct), f"Denoising frame latent step {step_idx + 1}/{steps}...", cancellable=True)
        return callback_kwargs

    sig_params = inspect.signature(pipe.__call__).parameters
    vid_gpu = model_manager.resolve_slot_for_kind("video")
    gen_device = f"cuda:{vid_gpu}" if torch.cuda.is_available() else "cpu"
    try:
        generator = torch.Generator(gen_device).manual_seed(seed)
    except Exception:
        generator = torch.Generator("cpu").manual_seed(seed)

    call_kwargs: dict[str, Any] = {
        "prompt": prompt,
        "height": height,
        "width": width,
        "num_frames": num_frames,
        "num_inference_steps": steps,
        "guidance_scale": guidance,
        "generator": generator,
    }
    if "negative_prompt" in sig_params and negative_prompt:
        call_kwargs["negative_prompt"] = negative_prompt
    if "frame_rate" in sig_params:
        call_kwargs["frame_rate"] = fps
    if is_i2v and prepared_image is not None and "image" in sig_params:
        call_kwargs["image"] = prepared_image
    if "callback_on_step_end" in sig_params and (cancel_event is not None or ctx is not None):
        call_kwargs["callback_on_step_end"] = _on_step

    try:
        gc.collect()
        if torch.cuda.is_available():
            with torch.cuda.device(vid_gpu):
                torch.cuda.empty_cache()
                torch.cuda.reset_peak_memory_stats(vid_gpu)
        output = pipe(**call_kwargs)
        if cancel_event is not None and cancel_event.is_set():
            raise JobCancelledError("Video generation cancelled by user.")
        frames = getattr(output, "frames", None)
        if not frames or not frames[0]:
            raise RuntimeError("LTX-Video finished without returning frames.")
        return list(frames[0])
    except JobCancelledError:
        raise
    except torch.cuda.OutOfMemoryError as exc:
        gc.collect()
        torch.cuda.empty_cache()
        raise RuntimeError(
            f"CUDA out of memory during LTX-Video ({width}x{height}, {num_frames} frames). "
            "Lower frames/resolution (e.g. 25 frames, 512x320) or enable VIDEO_FP8_CAST=1."
        ) from exc
    except Exception as exc:
        raise RuntimeError(f"LTX-Video failed: {type(exc).__name__}: {exc}") from exc


def generate_video(
    prompt: str = "",
    username: str = "default",
    reference_image: Image.Image | None = None,
    source_image_id: str = "",
    image_description: str = "",
    style: str = "Realistic",
    camera: str = "static",
    use_enhancer: bool = True,
    negative_prompt: str = "",
    fit_mode: str = "center_crop",
    width: int | None = None,
    height: int | None = None,
    num_frames: int | None = None,
    duration: float | None = None,
    fps: int | None = None,
    steps: int | None = None,
    guidance: float | None = None,
    seed: int | None = None,
    round_dims: bool = False,
    cancel_event: threading.Event | None = None,
    ctx: JobContext | None = None,
) -> dict[str, Any]:
    """Generate a real MP4 video with Lightricks/LTX-Video 2B Distilled (T2V or I2V)."""
    if cancel_event is not None and cancel_event.is_set():
        raise JobCancelledError("Video generation cancelled by user.")

    is_i2v = reference_image is not None
    raw_motion = (prompt or "").strip()
    if not raw_motion and not is_i2v:
        raise ValueError("Write a video prompt first.")

    final_prompt, final_neg = enhance_video_prompt(
        motion_prompt=raw_motion or "subtle natural motion",
        image_description=image_description,
        style=style,
        camera=camera,
        use_enhancer=use_enhancer,
        negative_prompt=negative_prompt,
    )

    notes: list[str] = []
    if round_dims:
        req_w, req_h, dim_note = round_video_dimensions(width, height)
        if dim_note:
            notes.append(dim_note)
    else:
        req_w, req_h = validate_video_dimensions(width, height)

    req_fps = max(8, min(30, int(fps or getattr(config, "VIDEO_FPS", 24))))
    if num_frames is not None and num_frames != "":
        req_frames = validate_video_frames(num_frames)
    elif duration is not None and duration != "":
        req_frames, _, frame_note = resolve_frames_from_duration(duration, fps=req_fps)
        if frame_note:
            notes.append(frame_note)
    else:
        default_dur = getattr(config, "VIDEO_DEFAULT_DURATION", None)
        if default_dur is not None:
            req_frames, _, frame_note = resolve_frames_from_duration(default_dur, fps=req_fps)
            if frame_note:
                notes.append(frame_note)
        else:
            req_frames = validate_video_frames(None)

    req_steps = validate_video_steps(steps)
    req_guidance = float(getattr(config, "VIDEO_GUIDANCE", 1.0) if guidance is None or guidance == "" else guidance)
    req_seed = int(seed) if seed is not None else random.randint(0, 2**31 - 1)

    prepared_image = (
        prepare_image_for_video(reference_image, req_w, req_h, fit_mode=fit_mode)
        if is_i2v and reference_image is not None
        else None
    )

    vid_gpu = model_manager.resolve_slot_for_kind("video")
    vram_before = get_memory_snapshot(vid_gpu)
    started_at = time.time()

    ts = int(time.time())
    video_id = f"vid_{uuid.uuid4().hex[:12]}"
    name = f"vid_{ts}_{req_seed}.mp4"
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = config.OUTPUT_DIR / name

    backend = (getattr(config, "VIDEO_BACKEND", "diffusers") or "diffusers").strip().lower()
    if backend == "comfyui" and getattr(config, "COMFYUI_URL", "") and not config.MOCK_MODEL:
        _run_comfyui_video(
            prompt=final_prompt,
            negative_prompt=final_neg,
            width=req_w,
            height=req_h,
            num_frames=req_frames,
            fps=req_fps,
            steps=req_steps,
            guidance=req_guidance,
            seed=req_seed,
            reference_image=prepared_image,
            out_path=out_path,
            ctx=ctx,
        )
    else:
        if ctx is not None:
            ctx.set_stage("loading_model", 10, f"Loading LTX-Video 2B distilled on cuda:{vid_gpu}...", cancellable=False)
        pipe = _get_ltx_pipeline(is_i2v=is_i2v)

        if ctx is not None:
            ctx.set_stage("generating", 20, "Generating video frames with LTX-Video 2B distilled...", cancellable=True)
        frames = _run_ltx_inference(
            pipe=pipe,
            is_i2v=is_i2v,
            prompt=final_prompt,
            negative_prompt=final_neg,
            prepared_image=prepared_image,
            width=req_w,
            height=req_h,
            num_frames=req_frames,
            fps=req_fps,
            steps=req_steps,
            guidance=req_guidance,
            seed=req_seed,
            cancel_event=cancel_event,
            ctx=ctx,
        )

        if ctx is not None:
            ctx.set_stage("saving", 90, "Encoding silent MP4...", cancellable=False)
        _export_mp4_atomic(frames, out_path, fps=req_fps)

    vram_after = get_memory_snapshot(vid_gpu)
    gen_elapsed = round(time.time() - started_at, 2)
    vid_status = model_manager.get_status(kind="video")
    logger.info(
        "[VideoService cuda:%d] Finished in %.2fs (%dx%d, %df@%dfps) | VRAM alloc %.1fMB -> %.1fMB | peak %.1fMB",
        vid_gpu,
        gen_elapsed,
        req_w,
        req_h,
        req_frames,
        req_fps,
        vram_before["vram_allocated_mb"],
        vram_after["vram_allocated_mb"],
        vram_after["vram_peak_mb"],
    )

    duration_sec = round(req_frames / req_fps, 1)
    user_key = (username or "default").strip().lower()
    record = {
        "id": video_id,
        "image_id": video_id,
        "file": name,
        "output_path": f"/outputs/{name}",
        "prompt": final_prompt,
        "user_prompt": raw_motion,
        "image_prompt": image_description,
        "negative_prompt": final_neg,
        "mode": "image-to-video" if is_i2v else "text-to-video",
        "media_type": "video",
        "type": "video",
        "source_image_id": source_image_id or "",
        "duration_sec": duration_sec,
        "num_frames": req_frames,
        "fps": req_fps,
        "steps": req_steps,
        "guidance": req_guidance,
        "has_audio": False,
        "width": req_w,
        "height": req_h,
        "gpu_id": vid_gpu,
        "dtype": vid_status.get("dtype", ""),
        "checkpoint": getattr(config, "VIDEO_CHECKPOINT_FILE", "ltxv-2b-0.9.8-distilled.safetensors"),
        "peak_vram_mb": vram_after["vram_peak_mb"],
        "generation_time_sec": gen_elapsed,
        "adjustment_note": " ".join(notes).strip(),
        "seed": req_seed,
        "time": ts,
        "user": username,
        "user_key": user_key,
    }
    db.save_image_and_prompt(record, config.PROMPT_LIMIT)
    record.pop("user_key", None)
    return record
