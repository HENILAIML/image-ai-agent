"""Web app: local & Google login, prompt/reference-image generation, SQL gallery & prompts. Run: python app.py"""
from io import BytesIO
import logging
from pathlib import Path
import secrets
from urllib.parse import urlencode, urlparse

from flask import Flask, g, jsonify, redirect, render_template, request, send_file, session
from PIL import Image, UnidentifiedImageError
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.middleware.proxy_fix import ProxyFix

import auth
import config
import db
import model_loader
from generator import delete_image, generate_image, read_history, read_prompts, user_owns_file
from routes.image_analysis import image_analysis_bp
from routes.image_generation import image_generation_bp
from routes.rag import rag_bp
from services import image_analyzer, rag_index
from services.inference_lock import INFERENCE_LOCK, JobBusyError
from services.upload_store import cleanup_stale_uploads
from utils.device import get_device_and_dtype, get_vram_gb
from vision_prompt import extract_embedded_image

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = config.SESSION_COOKIE_SECURE
app.config["MAX_CONTENT_LENGTH"] = max(config.MAX_REF_UPLOAD_MB, config.MAX_RAG_UPLOAD_MB) * 1024 * 1024


@app.errorhandler(RequestEntityTooLarge)
def handle_file_too_large(_exc):
    limit_mb = max(config.MAX_REF_UPLOAD_MB, config.MAX_RAG_UPLOAD_MB)
    return jsonify({"error": f"Uploaded file exceeds maximum size of {limit_mb} MB."}), 413


app.register_blueprint(image_analysis_bp)
app.register_blueprint(image_generation_bp)
app.register_blueprint(rag_bp)


def _ensure_secret_key():
    if not app.secret_key:
        app.secret_key = auth.get_secret_key()


_ensure_secret_key()
db.init_db(config.DATABASE_URL)
auth.ensure_admin_user()
cleanup_stale_uploads()


@app.get("/")
def index():
    return render_template("index.html", initial_view="")


@app.get(config.ADMIN_DASHBOARD_PATH)
def admin_dashboard_page():
    return render_template("index.html", initial_view="rag-admin")


@app.get(config.MEMBER_DASHBOARD_PATH)
def member_dashboard_page():
    return render_template("index.html", initial_view="help")


@app.get("/health")
def health():
    db_ok = db.check_db_health()
    model_status = model_loader.get_state().get("status", "idle")
    code = 200 if db_ok else 503
    return jsonify({
        "status": "ok" if db_ok else "degraded",
        "db": "ok" if db_ok else "error",
        "db_backend": db.backend_name(),
        "model": model_status,
    }), code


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
    return jsonify({"username": username, "token": token, "is_admin": False}), 201


@app.post("/api/login")
def login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    canonical = auth.authenticate_user(username, password)
    if not canonical:
        return jsonify({"error": "Invalid username or password."}), 401
    session["username"] = canonical
    token = auth.issue_token(canonical)
    return jsonify({
        "username": canonical,
        "token": token,
        "is_admin": auth.is_admin_user(canonical),
    })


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
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(24)
    return jsonify({
        "username": g.current_user,
        "is_admin": auth.is_admin_user(g.current_user),
        "csrf_token": session["csrf_token"],
        "dashboards": {
            "admin": config.ADMIN_DASHBOARD_PATH,
            "member": config.MEMBER_DASHBOARD_PATH,
        },
    })


@app.get("/api/status")
@auth.login_required
def status():
    return jsonify(model_loader.get_state())


@app.get("/api/system/overview")
@auth.login_required
def system_overview():
    """Read-only system and module availability snapshot; never triggers model loading."""
    device, _, dtype_name = get_device_and_dtype()
    return jsonify({
        "db_backend": db.backend_name(),
        "generation": model_loader.get_state(),
        "analysis": {
            "model": config.SMOLVLM_MODEL_ID,
            "loaded": image_analyzer.is_loaded(),
            "device": device,
            "dtype": dtype_name,
        },
        "rag": rag_index.get_index_status(),
        "lock_busy": INFERENCE_LOCK.locked(),
        "vram_gb": get_vram_gb(),
    })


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


@app.post("/api/generate")
@auth.login_required
def generate():
    ref_image = None
    if request.content_type and "multipart/form-data" in request.content_type:
        prompt = (request.form.get("prompt") or "").strip()
        uploaded = request.files.get("image")
        if uploaded and uploaded.filename:
            try:
                ref_image = _decode_uploaded_image(uploaded)
            except ValueError as err:
                return jsonify({"error": str(err)}), 400
    else:
        data = request.get_json(silent=True) or {}
        prompt = (data.get("prompt") or "").strip()
        image_data = (data.get("image_data") or "").strip()
        if image_data:
            _, ref_image = extract_embedded_image(image_data)
            if ref_image is None:
                return jsonify({"error": "Invalid reference image data."}), 400

    if ref_image is None and prompt:
        prompt, ref_image = extract_embedded_image(prompt)

    if not prompt and ref_image is None:
        return jsonify({"error": "Write a prompt or attach a reference image first."}), 400
    if len(prompt) > 4000:
        return jsonify({"error": "The prompt is too long. Keep it under 4000 characters."}), 400
    if model_loader.get_state()["status"] != "ready":
        return jsonify({"error": "The model is still loading. Wait a moment and try again."}), 503
    try:
        record = generate_image(prompt, username=g.current_user, reference_image=ref_image)
    except JobBusyError as e:
        return jsonify({"error": str(e)}), 429
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    return jsonify(record)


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
        return jsonify({"error": "Image not found."}), 404
    return jsonify({"ok": True, "file": safe_name})


@app.get("/outputs/<path:filename>")
@auth.login_required
def outputs(filename):
    safe_name = Path(filename).name
    if safe_name != filename or not user_owns_file(safe_name, g.current_user):
        return jsonify({"error": "Image not found."}), 404
    target = (config.OUTPUT_DIR / safe_name).resolve()
    if config.OUTPUT_DIR.resolve() not in target.parents or not target.is_file():
        return jsonify({"error": "Image not found."}), 404
    as_attachment = request.args.get("download") == "1"
    data = target.read_bytes()
    return send_file(
        BytesIO(data),
        mimetype="image/png",
        as_attachment=as_attachment,
        download_name=safe_name,
    )


if __name__ == "__main__":
    model_loader.start_loading()
    app.run(host=config.HOST, port=config.PORT, threaded=True, load_dotenv=False)
