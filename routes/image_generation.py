"""Blueprint for reference-conditioned generation via the loaded Flux.2 Klein pipeline."""
from __future__ import annotations

import logging

from flask import Blueprint, g, jsonify, request

import auth
import model_loader
from generator import generate_image_with_reference
from services.inference_lock import JobBusyError
from services.upload_store import UploadValidationError, get_reference_image

logger = logging.getLogger(__name__)

image_generation_bp = Blueprint("image_generation", __name__, url_prefix="/api/image-generation")


@image_generation_bp.post("/generate-with-reference")
@auth.login_required
def generate_with_reference_route():
    """Generate an image conditioned on an uploaded reference image using Flux.2 Klein."""
    data = request.get_json(silent=True) or {}
    image_id = (data.get("image_id") or "").strip()
    if not image_id:
        return jsonify({"error": "image_id is required."}), 400

    final_prompt = data.get("final_prompt")
    original_prompt = data.get("original_prompt")
    final_prompt = final_prompt.strip() if isinstance(final_prompt, str) else ""
    original_prompt = original_prompt.strip() if isinstance(original_prompt, str) else ""

    effective_prompt = final_prompt or original_prompt
    if not effective_prompt:
        return jsonify({"error": "final_prompt or original_prompt is required."}), 400
    if len(effective_prompt) > 4000 or len(original_prompt) > 4000:
        return jsonify({"error": "The prompt is too long. Keep it under 4000 characters."}), 400

    raw_strength = data.get("strength")
    strength = None
    if raw_strength is not None and raw_strength != "":
        try:
            strength = float(raw_strength)
        except (TypeError, ValueError):
            return jsonify({"error": "strength must be a number between 0.05 and 1.0."}), 400

    def _parse_opt_int(val, name: str):
        if val is None or val == "":
            return None
        try:
            return int(val)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{name} must be an integer.") from exc

    try:
        width = _parse_opt_int(data.get("width"), "width")
        height = _parse_opt_int(data.get("height"), "height")
        steps = _parse_opt_int(data.get("steps"), "steps")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    try:
        found = get_reference_image(image_id, username=g.current_user)
    except UploadValidationError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    if found is None:
        return jsonify({"error": "Reference image not found."}), 404

    if model_loader.get_state()["status"] != "ready":
        return jsonify({"error": "The model is still loading. Wait a moment and try again."}), 503

    _, img_path = found
    try:
        record = generate_image_with_reference(
            image_path=img_path,
            image_id=image_id,
            final_prompt=effective_prompt,
            original_prompt=original_prompt,
            strength=strength,
            width=width,
            height=height,
            steps=steps,
            username=g.current_user,
        )
        return jsonify(record), 200
    except JobBusyError as exc:
        return jsonify({"error": str(exc)}), 429
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except RuntimeError as exc:
        logger.warning("Reference generation failed: %s", exc)
        return jsonify({"error": str(exc)}), 500
    except Exception as exc:
        logger.exception("Unexpected error during generate-with-reference")
        return jsonify({"error": f"Generation failed: {exc}"}), 500
