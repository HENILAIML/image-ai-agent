"""Web app: user & admin auth, Google OAuth, Photo/Video queue, Admin RAG, and Help Agent."""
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
import model_loader
import rag
from generator import (
    delete_image,
    delete_job,
    enqueue_job,
    generate_image,
    list_user_jobs,
    read_history,
    read_prompts,
    stop_job,
    user_owns_file,
)
from vision_prompt import (
    analyze_images_to_prompts,
    describe_image,
    extract_embedded_image,
    get_analyzer_status,
    preload_captioner,
    start_loading as start_analyzer_loading,
)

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
def health():
    db_ok = db.check_db_health()
    state = model_loader.get_state()
    analyzer = get_analyzer_status()
    helper = rag.get_help_model_status()
    code = 200 if db_ok else 503
    payload = {
        "status": "ok" if db_ok else "degraded",
        "db": "ok" if db_ok else "error",
        "db_backend": db.backend_name(),
        "model": state.get("status", "idle"),
        "can_run_flux": state.get("can_run_flux", True),
        "total_ram_gb": state.get("total_ram_gb", 0.0),
        "avail_ram_gb": state.get("avail_ram_gb", 0.0),
        "models": {
            "generator": {
                "status": state.get("status", "idle"),
                "model": state.get("model", config.MODEL_PATH),
                "mock_mode": state.get("mock_mode", config.MOCK_MODEL),
            },
            "image_analyzer": analyzer,
            "help_agent": helper,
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
    return jsonify(model_loader.get_state())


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
        uploaded = request.files.get("image")
        if uploaded and uploaded.filename:
            ref_image = _decode_uploaded_image(uploaded)
    else:
        data = request.get_json(silent=True) or {}
        prompt = (data.get("prompt") or "").strip()
        media_type = (data.get("media_type") or default_media).strip().lower()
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

    return prompt, ref_image, media_type


@app.get("/api/analyzer/status")
@auth.login_required
def analyzer_status():
    return jsonify(get_analyzer_status())


@app.post("/api/analyzer/load")
@auth.login_required
def analyzer_load():
    status = preload_captioner(force_retry=True)
    return jsonify(status), (200 if status["status"] != "error" else 503)


@app.post("/api/analyze-image")
@auth.login_required
def analyze_image():
    ref_image = None
    if request.content_type and "multipart/form-data" in request.content_type:
        uploaded = request.files.get("image")
        if uploaded and uploaded.filename:
            try:
                ref_image = _decode_uploaded_image(uploaded)
            except ValueError as err:
                return jsonify({"error": str(err)}), 400
    else:
        data = request.get_json(silent=True) or {}
        image_data = (data.get("image_data") or "").strip()
        if image_data:
            _, ref_image = extract_embedded_image(image_data)

    if ref_image is None:
        return jsonify({"error": "Attach or drop a valid image to analyze."}), 400

    prompt_desc = describe_image(ref_image)
    st = get_analyzer_status()
    return jsonify({
        "image_prompt": prompt_desc,
        "caption_loaded": st["caption_loaded"],
        "analyzer_status": st["status"],
        "model_error": st["error"],
    })


@app.post("/api/analyze-images")
@auth.login_required
def analyze_images():
    named_images = []
    note = ""

    if request.content_type and "multipart/form-data" in request.content_type:
        note = (request.form.get("note") or "").strip()
        files = request.files.getlist("images") or request.files.getlist("image")
        if len(files) > 8:
            return jsonify({"error": "Upload at most 8 photos at once."}), 400
        for idx, uploaded in enumerate(files, start=1):
            if not uploaded or not uploaded.filename:
                continue
            try:
                img = _decode_uploaded_image(uploaded)
            except ValueError as err:
                return jsonify({"error": str(err)}), 400
            named_images.append((uploaded.filename or f"photo_{idx}.png", img))
    else:
        data = request.get_json(silent=True) or {}
        note = (data.get("note") or "").strip()
        raw_items = data.get("images")
        if raw_items is None and data.get("image_data"):
            raw_items = [data.get("image_data")]
        if isinstance(raw_items, list):
            if len(raw_items) > 8:
                return jsonify({"error": "Upload at most 8 photos at once."}), 400
            for idx, item in enumerate(raw_items, start=1):
                raw_uri = (item or "").strip() if isinstance(item, str) else ""
                if not raw_uri:
                    continue
                _, img = extract_embedded_image(raw_uri)
                if img is None:
                    return jsonify({"error": f"Photo {idx} is invalid or corrupted."}), 400
                named_images.append((f"photo_{idx}.png", img))

    if not named_images:
        return jsonify({"error": "Attach or drop at least one valid photo to analyze."}), 400

    analysis = analyze_images_to_prompts(named_images, note=note)
    analysis["count"] = len(analysis["results"])
    return jsonify(analysis)


@app.post("/api/generate")
@auth.login_required
def generate():
    try:
        prompt, ref_image, media_type = _parse_generate_request(default_media="photo")
    except ValueError as err:
        return jsonify({"error": str(err)}), 400

    if not config.MOCK_MODEL:
        ok, preflight_msg = model_loader.check_preflight()
        if not ok:
            return jsonify({"error": preflight_msg}), 503

    state = model_loader.get_state()
    if state["status"] != "ready":
        msg = state.get("error") or state.get("preflight_error") or "The model is still loading. Wait a moment and try again."
        return jsonify({"error": msg}), 503

    try:
        record = generate_image(prompt, username=g.current_user, reference_image=ref_image, media_type=media_type)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    return jsonify(record)


@app.post("/api/jobs")
@auth.login_required
def create_job():
    try:
        prompt, ref_image, media_type = _parse_generate_request(default_media="")
    except ValueError as err:
        return jsonify({"error": str(err)}), 400

    try:
        job = enqueue_job(prompt, username=g.current_user, media_type=media_type, reference_image=ref_image)
        return jsonify(job), 202
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    except RuntimeError as err:
        return jsonify({"error": str(err)}), 503


@app.get("/api/jobs")
@auth.login_required
def get_jobs():
    return jsonify(list_user_jobs(g.current_user))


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
    mime = "video/webm" if safe_name.lower().endswith(".webm") else "image/png"
    data = target.read_bytes()
    return send_file(
        BytesIO(data),
        mimetype=mime,
        as_attachment=as_attachment,
        download_name=safe_name,
    )


# ---------------- HELP AGENT (USER + ADMIN) ----------------

@app.get("/api/help/status")
@auth.login_required
def help_status():
    return jsonify(rag.get_help_model_status())


@app.post("/api/help/load")
@auth.login_required
def help_load():
    status = rag.preload_help_model(force_retry=True)
    return jsonify(status), (200 if status["status"] != "error" else 503)


@app.post("/api/help")
@auth.login_required
def help_ask():
    data = request.get_json(silent=True) or {}
    question = (data.get("question") or "").strip()
    try:
        result = rag.answer_help_question(question)
        return jsonify(result)
    except ValueError as err:
        return jsonify({"error": str(err)}), 400


# ---------------- ADMIN RAG DASHBOARD (ADMIN ONLY) ----------------

@app.get("/api/admin/rag/documents")
@auth.admin_required
def admin_list_docs():
    docs = db.list_rag_documents()
    total_chunks = sum(d.get("chunk_count", 0) for d in docs)
    return jsonify({"documents": docs, "total_documents": len(docs), "total_chunks": total_chunks})


@app.post("/api/admin/rag/documents")
@auth.admin_required
def admin_upload_doc():
    title = ""
    filename = ""
    content_text = ""

    if request.content_type and "multipart/form-data" in request.content_type:
        title = (request.form.get("title") or "").strip()
        pasted = (request.form.get("content") or "").strip()
        uploaded = request.files.get("file")
        if uploaded and uploaded.filename:
            filename = uploaded.filename
            try:
                content_text = rag.extract_text_from_file(filename, uploaded.read())
            except ValueError as err:
                return jsonify({"error": str(err)}), 400
        elif pasted:
            content_text = pasted
    else:
        data = request.get_json(silent=True) or {}
        title = (data.get("title") or "").strip()
        content_text = (data.get("content") or "").strip()
        filename = (data.get("filename") or "").strip()

    try:
        doc = rag.add_document(title=title, content_text=content_text, filename=filename, uploaded_by=g.current_user)
        return jsonify(doc), 201
    except ValueError as err:
        return jsonify({"error": str(err)}), 400


@app.delete("/api/admin/rag/documents/<doc_id>")
@auth.admin_required
def admin_delete_doc(doc_id):
    if not db.delete_rag_document(doc_id):
        return jsonify({"error": "Document not found."}), 404
    return jsonify({"ok": True, "doc_id": doc_id})


if __name__ == "__main__":
    print(
        f"[Startup] Generator={config.MODEL_PATH} (MOCK_MODEL={int(config.MOCK_MODEL)}) | "
        f"ImageAnalyzer={config.CAPTION_MODEL} | HelpAgent={config.RAG_EMBEDDING_MODEL}",
        flush=True,
    )
    model_loader.start_loading()
    start_analyzer_loading()
    rag.start_loading()
    app.run(host=config.HOST, port=config.PORT, threaded=True, load_dotenv=False)
