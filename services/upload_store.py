"""Secure storage, validation, and lifecycle cleanup for uploaded reference images."""
from __future__ import annotations

from io import BytesIO
import json
import logging
from pathlib import Path
import re
import time
import uuid

from PIL import Image, ImageOps, UnidentifiedImageError
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

import config

logger = logging.getLogger(__name__)
Image.MAX_IMAGE_PIXELS = config.MAX_IMAGE_PIXELS

_UUID_HEX_RE = re.compile(r"^[a-f0-9]{32}$")
_PIL_FORMAT_TO_EXT = {
    "JPEG": ("jpg", "JPEG", "image/jpeg"),
    "PNG": ("png", "PNG", "image/png"),
    "WEBP": ("webp", "WEBP", "image/webp"),
}


class UploadValidationError(ValueError):
    """Raised when an uploaded reference image fails validation."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def _normalize_user_key(username: str) -> str:
    return (username or "default").strip().lower()


def _validate_image_id(image_id: str) -> str:
    clean = (image_id or "").strip().lower()
    if not _UUID_HEX_RE.match(clean):
        raise UploadValidationError("Invalid image_id format.", status_code=400)
    return clean


def cleanup_stale_uploads(ttl_seconds: int | None = None) -> int:
    """Delete reference uploads older than ttl_seconds without touching generated outputs."""
    ttl = config.REF_UPLOAD_TTL_SECONDS if ttl_seconds is None else max(0, int(ttl_seconds))
    ref_dir = config.get_ref_upload_dir()
    if not ref_dir.is_dir():
        return 0

    cutoff = time.time() - ttl
    removed = 0
    for item in ref_dir.iterdir():
        if not item.is_file():
            continue
        try:
            if item.stat().st_mtime < cutoff:
                item.unlink(missing_ok=True)
                removed += 1
        except OSError as exc:
            logger.warning("Failed to remove stale upload %s: %s", item.name, exc)
    if removed:
        logger.info("Cleaned up %d stale reference upload file(s).", removed)
    return removed


def save_reference_upload(file_storage: FileStorage | None, username: str) -> dict:
    """Validate, strip EXIF, convert to RGB, and store a reference image under a UUID."""
    if file_storage is None or not file_storage.filename:
        raise UploadValidationError("No reference image file provided.", status_code=400)

    safe_orig = secure_filename(file_storage.filename)
    if not safe_orig or "." not in safe_orig:
        raise UploadValidationError(
            "Invalid filename. Accepted formats: JPG, JPEG, PNG, WEBP.",
            status_code=400,
        )

    ext = safe_orig.rsplit(".", 1)[-1].lower()
    if ext not in config.ALLOWED_REF_EXTENSIONS:
        raise UploadValidationError(
            f"Unsupported file extension '.{ext}'. Accepted formats: JPG, JPEG, PNG, WEBP.",
            status_code=400,
        )

    raw = file_storage.read()
    if not raw:
        raise UploadValidationError("Uploaded image file is empty.", status_code=400)

    max_bytes = config.MAX_REF_UPLOAD_MB * 1024 * 1024
    if len(raw) > max_bytes:
        raise UploadValidationError(
            f"Image exceeds maximum size of {config.MAX_REF_UPLOAD_MB} MB.",
            status_code=413,
        )

    # First pass: verify file integrity with Pillow (catches corrupt / spoofed files & decompression bombs)
    Image.MAX_IMAGE_PIXELS = config.MAX_IMAGE_PIXELS
    try:
        with Image.open(BytesIO(raw)) as probe:
            detected_format = (probe.format or "").upper()
            probe.verify()
    except Image.DecompressionBombError as exc:
        raise UploadValidationError("Image exceeds safe pixel decompression limit.", status_code=400) from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise UploadValidationError("Invalid or corrupted image file.", status_code=400) from exc

    if detected_format not in _PIL_FORMAT_TO_EXT:
        raise UploadValidationError(
            "Unsupported image content. Only valid JPG, PNG, and WEBP images are accepted.",
            status_code=400,
        )

    # Second pass: decode pixels, apply orientation, check dimensions, strip EXIF, convert to RGB
    try:
        with Image.open(BytesIO(raw)) as decoded:
            oriented = ImageOps.exif_transpose(decoded)
            oriented.load()
            width, height = oriented.size
            max_dim = config.MAX_REF_IMAGE_DIM
            if width <= 0 or height <= 0:
                raise UploadValidationError("Image has invalid dimensions.", status_code=400)
            if width > max_dim or height > max_dim:
                raise UploadValidationError(
                    f"Image dimensions ({width}x{height}) exceed maximum allowed {max_dim}x{max_dim} px.",
                    status_code=400,
                )
            rgb_image = oriented.convert("RGB")
    except UploadValidationError:
        raise
    except Image.DecompressionBombError as exc:
        raise UploadValidationError("Image exceeds safe pixel decompression limit.", status_code=400) from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise UploadValidationError("Could not decode image pixels.", status_code=400) from exc

    ref_dir = config.get_ref_upload_dir()
    ref_dir.mkdir(parents=True, exist_ok=True)
    cleanup_stale_uploads()

    save_ext, pil_format, mimetype = _PIL_FORMAT_TO_EXT[detected_format]
    image_id = uuid.uuid4().hex
    target_filename = f"{image_id}.{save_ext}"
    target_path = ref_dir / target_filename
    while target_path.exists():
        image_id = uuid.uuid4().hex
        target_filename = f"{image_id}.{save_ext}"
        target_path = ref_dir / target_filename

    # Re-encode clean RGB pixels without EXIF or metadata chunks
    clean_img = Image.new("RGB", rgb_image.size)
    clean_img.paste(rgb_image)
    save_kwargs = {"quality": 95} if pil_format in ("JPEG", "WEBP") else {}
    clean_img.save(target_path, format=pil_format, **save_kwargs)

    meta = {
        "image_id": image_id,
        "filename": target_filename,
        "mimetype": mimetype,
        "original_filename": safe_orig,
        "user_key": _normalize_user_key(username),
        "width": width,
        "height": height,
        "created_at": int(time.time()),
    }
    meta_path = ref_dir / f"{image_id}.json"
    meta_path.write_text(json.dumps(meta), encoding="utf-8")

    logger.info("Stored reference upload %s (%dx%d) for user=%s", target_filename, width, height, meta["user_key"])
    return {
        "image_id": image_id,
        "url": f"/api/image-analysis/uploads/{image_id}",
        "width": width,
        "height": height,
    }


def _load_metadata(image_id: str, username: str) -> tuple[dict, Path, Path] | None:
    clean_id = _validate_image_id(image_id)
    ref_dir = config.get_ref_upload_dir()
    meta_path = (ref_dir / f"{clean_id}.json").resolve()
    ref_root = ref_dir.resolve()
    if ref_root not in meta_path.parents or not meta_path.is_file():
        return None

    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None

    if meta.get("user_key") != _normalize_user_key(username):
        return None

    fname = Path(str(meta.get("filename", ""))).name
    img_path = (ref_dir / fname).resolve()
    if ref_root not in img_path.parents or not img_path.is_file():
        return None
    return meta, img_path, meta_path


def get_reference_image(image_id: str, username: str) -> tuple[dict, Path] | None:
    """Return (metadata, image_path) for an owned uploaded reference image, or None."""
    loaded = _load_metadata(image_id, username)
    if loaded is None:
        return None
    meta, img_path, _ = loaded
    return meta, img_path


def delete_reference_image(image_id: str, username: str) -> bool:
    """Delete an owned uploaded reference image and its sidecar metadata from disk."""
    loaded = _load_metadata(image_id, username)
    if loaded is None:
        return False
    _, img_path, meta_path = loaded

    for target in (img_path, meta_path):
        for attempt in range(5):
            try:
                target.unlink(missing_ok=True)
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.05)

    logger.info("Deleted reference upload %s for user=%s", image_id, _normalize_user_key(username))
    return True
