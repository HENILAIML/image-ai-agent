"""Blueprint for reference image upload, deletion, serving, analysis, and prompt enhancement."""
from __future__ import annotations

from io import BytesIO
import logging

from flask import Blueprint, g, jsonify, request, send_file

import auth
from services.image_analyzer import (
    AnalyzerInferenceError,
    AnalyzerLoadError,
    AnalyzerTimeoutError,
    analyze_image,
)
from services.inference_lock import JobBusyError
from services.prompt_enhancer import enhance_prompt
from services.upload_store import (
    UploadValidationError,
    delete_reference_image,
    get_reference_image,
    save_reference_upload,
)

logger = logging.getLogger(__name__)

image_analysis_bp = Blueprint("image_analysis", __name__, url_prefix="/api/image-analysis")


@image_analysis_bp.post("/upload")
@auth.login_required
def upload_reference_image():
    """Upload, validate, sanitize, and store a reference image."""
    uploaded = request.files.get("image") or request.files.get("file")
    try:
        result = save_reference_upload(uploaded, username=g.current_user)
        return jsonify(result), 201
    except UploadValidationError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    except Exception as exc:
        logger.exception("Unexpected error during reference image upload")
        return jsonify({"error": f"Upload failed: {exc}"}), 500


@image_analysis_bp.get("/uploads/<image_id>")
@auth.login_required
def serve_reference_image(image_id: str):
    """Serve an uploaded reference image preview owned by the current user."""
    try:
        found = get_reference_image(image_id, username=g.current_user)
    except UploadValidationError:
        return jsonify({"error": "Invalid image_id."}), 400
    if found is None:
        return jsonify({"error": "Reference image not found."}), 404

    meta, img_path = found
    data = img_path.read_bytes()
    return send_file(
        BytesIO(data),
        mimetype=meta.get("mimetype", "image/png"),
        as_attachment=False,
        download_name=meta.get("filename", f"{image_id}.png"),
    )


@image_analysis_bp.delete("/<image_id>")
@auth.login_required
def remove_reference_image(image_id: str):
    """Delete an uploaded reference image from disk."""
    try:
        deleted = delete_reference_image(image_id, username=g.current_user)
    except UploadValidationError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    if not deleted:
        return jsonify({"error": "Reference image not found."}), 404
    return jsonify({"ok": True, "image_id": image_id})


@image_analysis_bp.post("/analyze")
@auth.login_required
def analyze_reference_image():
    """Run SmolVLM image analysis on a previously uploaded reference image."""
    data = request.get_json(silent=True) or {}
    image_id = (data.get("image_id") or "").strip()
    if not image_id:
        return jsonify({"error": "image_id is required."}), 400

    try:
        found = get_reference_image(image_id, username=g.current_user)
    except UploadValidationError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    if found is None:
        return jsonify({"error": "Reference image not found."}), 404

    _, img_path = found
    try:
        result = analyze_image(img_path)
        return jsonify(result), 200
    except JobBusyError as exc:
        return jsonify({"error": str(exc)}), 429
    except AnalyzerLoadError as exc:
        return jsonify({"error": str(exc)}), 503
    except AnalyzerTimeoutError as exc:
        return jsonify({"error": str(exc)}), 504
    except AnalyzerInferenceError as exc:
        return jsonify({"error": str(exc)}), 502
    except Exception as exc:
        logger.exception("Unexpected error analyzing image_id=%s", image_id)
        return jsonify({"error": f"Image analysis failed: {exc}"}), 500


@image_analysis_bp.post("/enhance-prompt")
@auth.login_required
def enhance_reference_prompt():
    """Deterministically combine original_prompt with image analysis without overwriting original_prompt."""
    data = request.get_json(silent=True) or {}
    original_prompt = data.get("original_prompt")
    if original_prompt is None:
        original_prompt = ""
    if not isinstance(original_prompt, str):
        return jsonify({"error": "original_prompt must be a string."}), 400
    if len(original_prompt) > 4000:
        return jsonify({"error": "original_prompt is too long. Keep it under 4000 characters."}), 400

    analysis = data.get("analysis")
    image_id = (data.get("image_id") or "").strip()

    if analysis is None and not image_id and not original_prompt.strip():
        return jsonify({"error": "Provide original_prompt, analysis, or image_id."}), 400

    if analysis is None and image_id:
        try:
            found = get_reference_image(image_id, username=g.current_user)
        except UploadValidationError as exc:
            return jsonify({"error": str(exc)}), exc.status_code
        if found is None:
            return jsonify({"error": "Reference image not found."}), 404
        _, img_path = found
        try:
            analysis = analyze_image(img_path)["analysis"]
        except JobBusyError as exc:
            return jsonify({"error": str(exc)}), 429
        except AnalyzerLoadError as exc:
            return jsonify({"error": str(exc)}), 503
        except AnalyzerTimeoutError as exc:
            return jsonify({"error": str(exc)}), 504
        except AnalyzerInferenceError as exc:
            return jsonify({"error": str(exc)}), 502

    if analysis is not None and not isinstance(analysis, dict):
        return jsonify({"error": "analysis must be a JSON object."}), 400

    result = enhance_prompt(original_prompt=original_prompt, analysis=analysis)
    return jsonify(result), 200
