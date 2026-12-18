"""Web app: user auth, Google OAuth, Photo/Video generation queue, and Gallery."""
from io import BytesIO
from pathlib import Path
import secrets
from urllib.parse import urlencode, urlparse

from flask import Flask, g, jsonify, redirect, render_template, request, send_file, session
from PIL import Image, UnidentifiedImageError
from werkzeug.middleware.proxy_fix import ProxyFix

import auth
import config
import db
import help_agent
import model_loader
from generator import (
    delete_image,
    delete_job,
    enqueue_job,
    generate_image,
    list_user_jobs,
    read_history,
    read_prompts,
    read_video_history,
    stop_job,
    user_owns_file,
)
from services.image_service import (
    generate_image_to_image,
    generate_text_to_image,
    resolve_image_dimensions,
    resolve_image_steps,
)
from services.job_queue import job_queue
from services.model_manager import model_manager
from services.video_service import (
    generate_video,
    resolve_frames_from_duration,
    round_video_dimensions,
    validate_and_load_uploaded_image,
    validate_video_dimensions,
    validate_video_frames,
    validate_video_steps,
)
from vision_prompt import extract_embedded_image

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = config.SESSION_COOKIE_SECURE
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
app.config["TEMPLATES_AUTO_RELOAD"] = True


@app.after_request
def _no_stale_ui_cache(response):
    if response.mimetype in ("text/html", "application/javascript", "text/javascript", "text/css"):
        response.headers["Cache-Control"] = "no-store"
    return response


def _ensure_secret_key():
    if not app.secret_key:
        app.secret_key = auth.get_secret_key()


_ensure_secret_key()
db.init_db(config.DATABASE_URL)
auth.ensure_seed_accounts()
model_loader.check_preflight()


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/health")
@app.get("/api/health")
def health():
    db_ok = db.check_db_health()
    state = model_loader.get_state()
    mgr_status = model_manager.get_status()
    q_stats = job_queue.stats()
    mem = mgr_status.get("memory", {})
    code = 200 if db_ok else 503
    payload = {
        "ok": bool(db_ok),
        "status": "ok" if db_ok else "degraded",
        "db": "ok" if db_ok else "error",
        "db_backend": db.backend_name(),
        "model": state.get("status", "idle"),
        "can_run_flux": state.get("can_run_flux", True),
        "total_ram_gb": mem.get("ram_total_gb", state.get("total_ram_gb", 0.0)),
        "avail_ram_gb": mem.get("ram_avail_gb", state.get("avail_ram_gb", 0.0)),
        "loaded_model": {
            "kind": mgr_status.get("active_kind"),
            "model_id": mgr_status.get("model_id", ""),
            "status": mgr_status.get("status", "idle"),
            "dtype": mgr_status.get("dtype", ""),
            "offload": mgr_status.get("offload", ""),
        },
        "vram": {
            "cuda_available": mem.get("cuda_available", False),
            "gpu_name": mem.get("gpu_name", ""),
            "total_gb": mem.get("vram_total_gb", 0.0),
            "free_gb": mem.get("vram_free_gb", 0.0),
            "allocated_mb": mem.get("vram_allocated_mb", 0.0),
            "reserved_mb": mem.get("vram_reserved_mb", 0.0),
        },
        "ram": {
            "total_gb": mem.get("ram_total_gb", 0.0),
            "avail_gb": mem.get("ram_avail_gb", 0.0),
        },
        "disk_free_gb": mem.get("disk_free_gb", 0.0),
        "gpus": mgr_status.get("gpus", []),
        "queue_length": q_stats.get("queue_length", 0),
        "hr_notice": config.get_hr_notice(),
        "models": {
            "generator": {
                "status": state.get("status", "idle"),
                "model": state.get("model", config.MODEL_PATH),
                "mock_mode": state.get("mock_mode", config.MOCK_MODEL),
            },
            "video": {
                "model": config.VIDEO_MODEL_PATH or config.VIDEO_MODEL_REPO,
                "checkpoint": config.VIDEO_CHECKPOINT_FILE,
                "backend": config.VIDEO_BACKEND,
                "mock_mode": config.MOCK_MODEL,
            },
            "assistant": {
                "status": "ready",
                "mode": "predefined",
                "model": None,
            },
        },
    }
    note = db.get_fallback_reason()
    if note:
        payload["db_note"] = note
    return jsonify(payload), code


@app.get("/api/auth/providers")
def auth_providers():
    return jsonify({
        "local": True,
        "google": auth.google_is_configured(),
    })


@app.post("/api/register")
def register():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    ok, error = auth.register_user(username, password)
    if not ok:
        return jsonify({"error": error}), 400
    session["username"] = username
    token = auth.issue_token(username)
    return jsonify({"username": username, "role": "user", "token": token}), 201


@app.post("/api/login")
def login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    info = auth.authenticate_user_info(username, password)
    if not info:
        return jsonify({"error": "Invalid username or password."}), 401
    session["username"] = info["username"]
    token = auth.issue_token(info["username"])
    return jsonify({"username": info["username"], "role": info["role"], "token": token})


@app.get("/auth/google")
def google_login():
    if not auth.google_is_configured():
        msg = urlencode({"auth_error": "Google login is not configured yet. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET."})
        return redirect(f"/?{msg}#login")
    redirect_uri = auth.resolve_google_redirect_uri(request.url_root)
    target_host = urlparse(redirect_uri).netloc
    if target_host and request.host != target_host and target_host.startswith("localhost"):
        scheme = urlparse(redirect_uri).scheme or request.scheme
        return redirect(f"{scheme}://{target_host}/auth/google")
    oauth_state = secrets.token_urlsafe(24)
    session["oauth_state"] = oauth_state
    return redirect(auth.build_google_auth_url(redirect_uri, oauth_state))


@app.get("/auth/google/callback")
def google_callback():
    if not auth.google_is_configured():
        msg = urlencode({"auth_error": "Google login is not configured."})
        return redirect(f"/?{msg}#login")

    err = request.args.get("error")
    if err:
        msg = urlencode({"auth_error": f"Google sign-in cancelled ({err})."})
        return redirect(f"/?{msg}#login")

    expected_state = session.pop("oauth_state", None)
    got_state = request.args.get("state")
    code = request.args.get("code")
    if not expected_state or expected_state != got_state or not code:
        msg = urlencode({"auth_error": "Invalid Google login state. Please try again."})
        return redirect(f"/?{msg}#login")

    try:
        redirect_uri = auth.resolve_google_redirect_uri(request.url_root)
        userinfo = auth.fetch_google_userinfo(code, redirect_uri)
        username = auth.get_or_create_google_user(userinfo)
        session["username"] = username
        return redirect("/#/create")
    except Exception as exc:
        msg = urlencode({"auth_error": f"Google sign-in failed: {exc}"})
        return redirect(f"/?{msg}#login")


@app.post("/api/logout")
def logout():
    header = request.headers.get("Authorization", "")
    if header.startswith("Bearer "):
        auth.revoke_token(header[7:].strip())
    session.pop("username", None)
    return jsonify({"ok": True})


@app.get("/api/me")
@auth.login_required
def me():
    return jsonify({"username": g.current_user, "role": g.current_role})


@app.get("/api/status")
@auth.login_required
def status():
    if not config.MOCK_MODEL:
        model_loader.check_preflight()
    payload = model_loader.get_state()
    mgr_status = model_manager.get_status()
    mem = mgr_status.get("memory", {})
    payload["loaded_model"] = {
        "kind": mgr_status.get("active_kind"),
        "model_id": mgr_status.get("model_id", ""),
        "status": mgr_status.get("status", "idle"),
    }
    payload["vram"] = {
        "cuda_available": mem.get("cuda_available", False),
        "gpu_name": mem.get("gpu_name", ""),
        "total_gb": mem.get("vram_total_gb", 0.0),
        "free_gb": mem.get("vram_free_gb", 0.0),
        "allocated_mb": mem.get("vram_allocated_mb", 0.0),
    }
    payload["ram"] = {
        "total_gb": mem.get("ram_total_gb", 0.0),
        "avail_gb": mem.get("ram_avail_gb", 0.0),
    }
    payload["disk_free_gb"] = mem.get("disk_free_gb", 0.0)
    payload["gpus"] = mgr_status.get("gpus", [])
    payload["queue_length"] = job_queue.stats().get("queue_length", 0)
    payload["video_model"] = config.VIDEO_MODEL_REPO
    payload["video_checkpoint"] = config.VIDEO_CHECKPOINT_FILE
    payload["video_backend"] = config.VIDEO_BACKEND
    payload["hr_notice"] = config.get_hr_notice()
    return jsonify(payload)


@app.get("/api/assistant/faqs")
@auth.login_required
def assistant_faqs():
    return jsonify(help_agent.list_faqs())


@app.post("/api/assistant/ask")
@auth.login_required
def assistant_ask():
    data = request.get_json(silent=True) or {}
    qid = (data.get("id") or "").strip()
    query = (data.get("question") or "").strip()
    return jsonify(help_agent.answer_question(question_id=qid, query=query))


def _decode_uploaded_image(file_storage):
    """Read and validate an uploaded reference image file."""
    raw = file_storage.read()
    max_bytes = config.MAX_UPLOAD_MB * 1024 * 1024
    if not raw:
        raise ValueError("Uploaded reference image is empty.")
    if len(raw) > max_bytes:
        raise ValueError(f"Reference image exceeds {config.MAX_UPLOAD_MB} MB limit.")
    try:
        img = Image.open(BytesIO(raw))
        img.load()
        return img.convert("RGB")
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Unsupported or corrupted image file.") from exc


def _parse_generate_request(default_media: str = "photo"):
    ref_image = None
    if request.content_type and "multipart/form-data" in request.content_type:
        prompt = (request.form.get("prompt") or "").strip()
        media_type = (request.form.get("media_type") or default_media).strip().lower()
        duration_raw = request.form.get("duration_sec")
        if duration_raw is None:
            duration_raw = request.form.get("duration")
        uploaded = request.files.get("image")
        if uploaded and uploaded.filename:
            ref_image = _decode_uploaded_image(uploaded)
    else:
        data = request.get_json(silent=True) or {}
        prompt = (data.get("prompt") or "").strip()
        media_type = (data.get("media_type") or default_media).strip().lower()
        duration_raw = data.get("duration_sec") if "duration_sec" in data else data.get("duration")
        image_data = (data.get("image_data") or "").strip()
        if image_data:
            _, ref_image = extract_embedded_image(image_data)
            if ref_image is None:
                raise ValueError("Invalid reference image data.")

    if ref_image is None and prompt:
        prompt, ref_image = extract_embedded_image(prompt)

    if media_type not in ("photo", "video"):
        raise ValueError("Choose either Photo or Video before generating.")
    if not prompt and ref_image is None:
        raise ValueError("Write a prompt or attach a reference image first.")
    if len(prompt) > 4000:
        raise ValueError("The prompt is too long. Keep it under 4000 characters.")

    return prompt, ref_image, media_type, duration_raw


@app.post("/api/generate")
@auth.login_required
def generate():
    try:
        prompt, ref_image, media_type, duration_raw = _parse_generate_request(default_media="photo")
    except ValueError as err:
        return jsonify({"error": str(err)}), 400

    if media_type == "photo":
        if not config.MOCK_MODEL:
            ok, preflight_msg = model_loader.check_preflight()
            if not ok:
                return jsonify({"error": preflight_msg}), 503

        state = model_loader.get_state()
        if state["status"] != "ready":
            msg = state.get("error") or state.get("preflight_error") or "The model is still loading. Wait a moment and try again."
            return jsonify({"error": msg}), 503

    try:
        record = generate_image(
            prompt,
            username=g.current_user,
            reference_image=ref_image,
            media_type=media_type,
            duration_sec=duration_raw,
        )
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    return jsonify(record)


def _opt_int(val, name: str) -> int | None:
    if val is None or val == "":
        return None
    try:
        return int(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be an integer.") from exc


def _opt_float(val, name: str) -> float | None:
    if val is None or val == "":
        return None
    try:
        return float(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a number.") from exc


@app.post("/api/generate/text-to-image")
@auth.login_required
def generate_t2i_route():
    data = request.get_json(silent=True) or {}
    prompt = (data.get("prompt") or "").strip()
    if not prompt:
        return jsonify({"error": "Write a prompt first."}), 400
    if len(prompt) > 4000:
        return jsonify({"error": "The prompt is too long. Keep it under 4000 characters."}), 400

    try:
        width = _opt_int(data.get("width"), "width")
        height = _opt_int(data.get("height"), "height")
        steps = _opt_int(data.get("steps"), "steps")
        guidance = _opt_float(data.get("guidance"), "guidance")
        seed = _opt_int(data.get("seed"), "seed")
        aspect_ratio = (data.get("aspect_ratio") or "").strip() or None
        negative_prompt = (data.get("negative_prompt") or "").strip()
        req_w, req_h = resolve_image_dimensions(prompt, width=width, height=height, aspect_ratio=aspect_ratio)
        req_steps = resolve_image_steps(steps)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    username = g.current_user

    def _runner(ctx):
        return generate_text_to_image(
            prompt=prompt,
            username=username,
            width=req_w,
            height=req_h,
            aspect_ratio=aspect_ratio,
            steps=req_steps,
            guidance=guidance,
            negative_prompt=negative_prompt,
            seed=seed,
            cancel_event=ctx.cancel_event,
            ctx=ctx,
        )

    job = job_queue.enqueue("text-to-image", username=username, prompt=prompt, runner=_runner)
    return jsonify(job), 202


def _load_image_from_id(source_image_id: str, username: str) -> tuple[Image.Image, str]:
    """Validate ownership and read a previously generated image from OUTPUT_DIR by id."""
    if any(sep in source_image_id for sep in ("/", "\\", "..")):
        raise ValueError("Invalid source_image_id.")
    rec = db.get_image_by_id(source_image_id, (username or "default").strip().lower())
    if rec is None:
        raise FileNotFoundError("Source image not found.")
    fname = Path(rec["filename"]).name
    img_file = (config.OUTPUT_DIR / fname).resolve()
    if config.OUTPUT_DIR.resolve() not in img_file.parents or not img_file.is_file():
        raise FileNotFoundError("Source image file is missing on disk.")
    try:
        with Image.open(img_file) as im:
            rgb = im.convert("RGB")
    except Exception as exc:
        raise ValueError("Could not open source image.") from exc
    desc = (rec.get("user_prompt") or rec.get("prompt") or "").strip()
    return rgb, desc


@app.post("/api/generate/image-to-image")
@auth.login_required
def generate_i2i_route():
    is_multipart = bool(request.content_type and "multipart/form-data" in request.content_type)
    src = request.form if is_multipart else (request.get_json(silent=True) or {})

    prompt = (src.get("prompt") or "").strip()
    if len(prompt) > 4000:
        return jsonify({"error": "The prompt is too long. Keep it under 4000 characters."}), 400

    try:
        width = _opt_int(src.get("width"), "width")
        height = _opt_int(src.get("height"), "height")
        steps = _opt_int(src.get("steps"), "steps")
        guidance = _opt_float(src.get("guidance"), "guidance")
        seed = _opt_int(src.get("seed"), "seed")
        aspect_ratio = (src.get("aspect_ratio") or "").strip() or None
        negative_prompt = (src.get("negative_prompt") or "").strip()
        req_w, req_h = resolve_image_dimensions(prompt or "edit image", width=width, height=height, aspect_ratio=aspect_ratio)
        req_steps = resolve_image_steps(steps)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    ref_img = None
    tmp_path: Path | None = None
    uploaded = request.files.get("image") if is_multipart else None
    source_image_id = (src.get("source_image_id") or "").strip()

    if uploaded and uploaded.filename:
        try:
            ref_img, tmp_path = validate_and_load_uploaded_image(uploaded)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    elif source_image_id:
        try:
            ref_img, src_desc = _load_image_from_id(source_image_id, g.current_user)
            if not prompt:
                prompt = src_desc
        except FileNotFoundError as exc:
            return jsonify({"error": str(exc)}), 404
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    else:
        return jsonify({"error": "Attach an input image or select a generated image."}), 400

    if not prompt and ref_img is None:
        if tmp_path is not None and tmp_path.is_file():
            tmp_path.unlink(missing_ok=True)
        return jsonify({"error": "Write a prompt first."}), 400

    username = g.current_user

    def _runner(ctx):
        try:
            return generate_image_to_image(
                prompt=prompt,
                reference_image=ref_img,
                username=username,
                width=req_w,
                height=req_h,
                aspect_ratio=aspect_ratio,
                steps=req_steps,
                guidance=guidance,
                negative_prompt=negative_prompt,
                seed=seed,
                cancel_event=ctx.cancel_event,
                ctx=ctx,
            )
        finally:
            if tmp_path is not None and tmp_path.is_file():
                tmp_path.unlink(missing_ok=True)

    try:
        job = job_queue.enqueue("image-to-image", username=username, prompt=prompt or "Image-to-Image", runner=_runner)
        return jsonify(job), 202
    except Exception:
        if tmp_path is not None and tmp_path.is_file():
            tmp_path.unlink(missing_ok=True)
        raise


@app.post("/api/generate/text-to-video")
@app.post("/api/video/text-to-video")
@auth.login_required
def generate_t2v_route():
    data = request.get_json(silent=True) or {}
    prompt = (data.get("prompt") or "").strip()
    if not prompt:
        return jsonify({"error": "Write a video prompt first."}), 400
    if len(prompt) > 4000:
        return jsonify({"error": "The prompt is too long. Keep it under 4000 characters."}), 400

    try:
        round_dims = str(data.get("round_dims", "")).strip().lower() in ("1", "true", "yes")
        fps = _opt_int(data.get("fps"), "fps")
        eff_fps = max(8, min(30, int(fps or getattr(config, "VIDEO_FPS", 24))))
        if round_dims:
            raw_w = _opt_int(data.get("width"), "width")
            raw_h = _opt_int(data.get("height"), "height")
            round_video_dimensions(raw_w, raw_h)
            width, height = raw_w, raw_h
        else:
            width, height = validate_video_dimensions(data.get("width"), data.get("height"))

        duration_raw = data.get("duration") if "duration" in data else data.get("duration_sec")
        if data.get("num_frames") not in (None, ""):
            num_frames = validate_video_frames(data.get("num_frames"))
            duration_val = None
        elif duration_raw not in (None, ""):
            duration_val = float(duration_raw)
            resolve_frames_from_duration(duration_val, fps=eff_fps)
            num_frames = None
        else:
            num_frames = None
            duration_val = float(getattr(config, "VIDEO_DEFAULT_DURATION", 2.0))

        steps = validate_video_steps(data.get("steps"))
        guidance = _opt_float(data.get("guidance"), "guidance")
        seed = _opt_int(data.get("seed"), "seed")
        style = (data.get("style") or "Realistic").strip()
        camera = (data.get("camera") or "static").strip()
        negative_prompt = (data.get("negative_prompt") or "").strip()
        use_enhancer = bool(data.get("use_enhancer", True))
    except (TypeError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400

    username = g.current_user

    def _runner(ctx):
        return generate_video(
            prompt=prompt,
            username=username,
            reference_image=None,
            style=style,
            camera=camera,
            use_enhancer=use_enhancer,
            negative_prompt=negative_prompt,
            width=width,
            height=height,
            num_frames=num_frames,
            duration=duration_val,
            fps=fps,
            steps=steps,
            guidance=guidance,
            seed=seed,
            round_dims=round_dims,
            cancel_event=ctx.cancel_event,
            ctx=ctx,
        )

    job = job_queue.enqueue("text-to-video", username=username, prompt=prompt, runner=_runner)
    return jsonify(job), 202


@app.post("/api/generate/image-to-video")
@app.post("/api/video/image-to-video")
@auth.login_required
def generate_i2v_route():
    is_multipart = bool(request.content_type and "multipart/form-data" in request.content_type)
    src = request.form if is_multipart else (request.get_json(silent=True) or {})

    prompt = (src.get("prompt") or "").strip()
    if len(prompt) > 4000:
        return jsonify({"error": "The prompt is too long. Keep it under 4000 characters."}), 400

    source_image_id = (src.get("source_image_id") or "").strip()
    image_description = (src.get("image_description") or "").strip()
    fit_mode = (src.get("fit_mode") or "center_crop").strip().lower()
    style = (src.get("style") or "Realistic").strip()
    camera = (src.get("camera") or "static").strip()
    negative_prompt = (src.get("negative_prompt") or "").strip()
    raw_enh = src.get("use_enhancer")
    if raw_enh is None:
        use_enhancer = True
    elif isinstance(raw_enh, bool):
        use_enhancer = raw_enh
    else:
        use_enhancer = str(raw_enh).strip().lower() not in ("0", "false", "no")

    try:
        round_dims = str(src.get("round_dims", "")).strip().lower() in ("1", "true", "yes")
        fps = _opt_int(src.get("fps"), "fps")
        eff_fps = max(8, min(30, int(fps or getattr(config, "VIDEO_FPS", 24))))
        if round_dims:
            raw_w = _opt_int(src.get("width"), "width")
            raw_h = _opt_int(src.get("height"), "height")
            round_video_dimensions(raw_w, raw_h)
            width, height = raw_w, raw_h
        else:
            width, height = validate_video_dimensions(src.get("width"), src.get("height"))

        duration_raw = src.get("duration") if src.get("duration") not in (None, "") else src.get("duration_sec")
        if src.get("num_frames") not in (None, ""):
            num_frames = validate_video_frames(src.get("num_frames"))
            duration_val = None
        elif duration_raw not in (None, ""):
            duration_val = float(duration_raw)
            resolve_frames_from_duration(duration_val, fps=eff_fps)
            num_frames = None
        else:
            num_frames = None
            duration_val = float(getattr(config, "VIDEO_DEFAULT_DURATION", 2.0))

        steps = validate_video_steps(src.get("steps"))
        guidance = _opt_float(src.get("guidance"), "guidance")
        seed = _opt_int(src.get("seed"), "seed")
        if fit_mode not in ("center_crop", "letterbox"):
            raise ValueError("fit_mode must be 'center_crop' or 'letterbox'.")
    except (TypeError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400

    ref_img = None
    tmp_path: Path | None = None
    uploaded = request.files.get("image") if is_multipart else None

    if uploaded and uploaded.filename:
        try:
            ref_img, tmp_path = validate_and_load_uploaded_image(uploaded)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    elif source_image_id:
        try:
            ref_img, found_desc = _load_image_from_id(source_image_id, g.current_user)
            if not image_description:
                image_description = found_desc
        except FileNotFoundError as exc:
            return jsonify({"error": str(exc)}), 404
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    else:
        return jsonify({"error": "Upload an image or provide source_image_id."}), 400

    if not prompt and not image_description:
        if tmp_path is not None and tmp_path.is_file():
            tmp_path.unlink(missing_ok=True)
        return jsonify({"error": "Write a motion prompt first."}), 400

    username = g.current_user

    def _runner(ctx):
        try:
            return generate_video(
                prompt=prompt,
                username=username,
                reference_image=ref_img,
                source_image_id=source_image_id,
                image_description=image_description,
                style=style,
                camera=camera,
                use_enhancer=use_enhancer,
                negative_prompt=negative_prompt,
                fit_mode=fit_mode,
                width=width,
                height=height,
                num_frames=num_frames,
                duration=duration_val,
                fps=fps,
                steps=steps,
                guidance=guidance,
                seed=seed,
                round_dims=round_dims,
                cancel_event=ctx.cancel_event,
                ctx=ctx,
            )
        finally:
            if tmp_path is not None and tmp_path.is_file():
                tmp_path.unlink(missing_ok=True)

    try:
        job = job_queue.enqueue("image-to-video", username=username, prompt=prompt or image_description, runner=_runner)
        return jsonify(job), 202
    except Exception:
        if tmp_path is not None and tmp_path.is_file():
            tmp_path.unlink(missing_ok=True)
        raise


@app.post("/api/jobs")
@auth.login_required
def create_job():
    try:
        prompt, ref_image, media_type, duration_raw = _parse_generate_request(default_media="")
    except ValueError as err:
        return jsonify({"error": str(err)}), 400

    try:
        job = enqueue_job(
            prompt,
            username=g.current_user,
            media_type=media_type,
            reference_image=ref_image,
            duration_sec=duration_raw,
        )
        return jsonify(job), 202
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    except RuntimeError as err:
        return jsonify({"error": str(err)}), 503


@app.get("/api/jobs")
@auth.login_required
def get_jobs():
    return jsonify(list_user_jobs(g.current_user))


@app.get("/api/jobs/<job_id>")
@app.get("/api/video/status/<job_id>")
@auth.login_required
def get_job_status(job_id):
    job = job_queue.get_job(job_id, g.current_user)
    if job is None:
        return jsonify({"error": "Job not found."}), 404
    return jsonify(job)


@app.post("/api/jobs/<job_id>/cancel")
@auth.login_required
def cancel_job_v2(job_id):
    job = job_queue.cancel_job(job_id, g.current_user)
    if job is None:
        return jsonify({"error": "Job not found."}), 404
    return jsonify(job)


@app.post("/api/jobs/<job_id>/stop")
@auth.login_required
def cancel_job(job_id):
    job = stop_job(job_id, g.current_user)
    if job is None:
        return jsonify({"error": "Job not found."}), 404
    return jsonify(job)


@app.delete("/api/jobs/<job_id>")
@auth.login_required
def remove_job(job_id):
    if not delete_job(job_id, g.current_user):
        return jsonify({"error": "Job not found."}), 404
    return jsonify({"ok": True, "id": job_id})


@app.get("/api/history")
@auth.login_required
def history():
    return jsonify(read_history(username=g.current_user))


@app.get("/api/video/history")
@auth.login_required
def video_history():
    return jsonify(read_video_history(username=g.current_user))


@app.get("/api/prompts")
@auth.login_required
def prompts():
    return jsonify(read_prompts(username=g.current_user, limit=config.PROMPT_LIMIT))


@app.delete("/api/image/<filename>")
@auth.login_required
def remove_image(filename):
    safe_name = Path(filename).name
    if safe_name != filename or not delete_image(safe_name, username=g.current_user):
        return jsonify({"error": "Media file not found."}), 404
    return jsonify({"ok": True, "file": safe_name})


@app.get("/outputs/<path:filename>")
@auth.login_required
def outputs(filename):
    safe_name = Path(filename).name
    if safe_name != filename or not user_owns_file(safe_name, g.current_user):
        return jsonify({"error": "Media file not found."}), 404
    target = (config.OUTPUT_DIR / safe_name).resolve()
    if config.OUTPUT_DIR.resolve() not in target.parents or not target.is_file():
        return jsonify({"error": "Media file not found."}), 404
    as_attachment = request.args.get("download") == "1"
    lower = safe_name.lower()
    mime = "video/mp4" if lower.endswith(".mp4") else ("video/webm" if lower.endswith(".webm") else "image/png")
    return send_file(
        target,
        mimetype=mime,
        as_attachment=as_attachment,
        download_name=safe_name,
        conditional=True,
    )


if __name__ == "__main__":
    print(
        f"[Startup] Image={config.MODEL_PATH} | Video={config.VIDEO_MODEL_PATH or config.VIDEO_MODEL_REPO} (MOCK_MODEL={int(config.MOCK_MODEL)})",
        flush=True,
    )
    model_loader.start_loading()
    app.run(host=config.HOST, port=config.PORT, threaded=True, use_reloader=False, load_dotenv=False)
