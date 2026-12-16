"""10 distinct end-to-end mock tests covering UI, auth, auto-sizing, 20-prompt cap, gallery, reference images, and live HTTP server."""
import base64
import http.cookiejar
from io import BytesIO
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import cv2
from PIL import Image
import pytest

# Keep test imports isolated from production .env MongoDB credentials & aux model preload
os.environ["MONGODB_URI"] = ""
os.environ["MONGODB_PASSWORD"] = ""
os.environ["LOAD_AUX_MODELS"] = "0"
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "admin1234"
os.environ["USER_USERNAME"] = "user1"
os.environ["USER_PASSWORD"] = "user1234"

import auth
import config
import db
import generator
import model_loader
import app as web_app


def _make_png_bytes(color=(30, 30, 30), size=(256, 160)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """Isolated temp workspace, SQLite DB, and MOCK_MODEL=1 for fast end-to-end tests."""
    out_dir = tmp_path / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    db_url = f"sqlite:///{(out_dir / 'test_studio.db').as_posix()}"

    monkeypatch.setattr(config, "OUTPUT_DIR", out_dir)
    monkeypatch.setattr(config, "DATABASE_URL", db_url)
    monkeypatch.setenv("MONGODB_URI", "")
    monkeypatch.setenv("MONGODB_PASSWORD", "")
    monkeypatch.setattr(config, "MONGODB_URI", "")
    monkeypatch.setattr(config, "MONGODB_PASSWORD", "")
    monkeypatch.setattr(config, "USERS_FILE", out_dir / "users.json")
    monkeypatch.setattr(config, "PROMPTS_FILE", out_dir / "prompts.json")
    monkeypatch.setattr(config, "SECRET_KEY_FILE", out_dir / ".secret_key")
    monkeypatch.setattr(config, "MOCK_MODEL", True)
    monkeypatch.setattr(config, "PROMPT_LIMIT", 20)

    db.reset_db()
    db.init_db(db_url)
    auth.ensure_seed_accounts()
    auth._tokens.clear()
    generator._jobs.clear()
    generator._job_order.clear()
    model_loader.unload_model()
    model_loader.load_model()

    web_app.app.config["TESTING"] = True
    web_app.app.secret_key = auth.get_secret_key()
    with web_app.app.test_client() as test_client:
        yield test_client

    model_loader.unload_model()
    auth._tokens.clear()
    db.reset_db()
    db.reset_db()


def test_01_ui_markup_no_size_controls_monochrome_theme(client):
    res = client.get("/")
    assert res.status_code == 200
    html = res.get_data(as_text=True)

    # Zero size inputs/presets, includes custom logo & prompt-bar photo upload
    assert "preset-select" not in html
    assert "width-input" not in html
    assert "height-input" not in html
    assert 'type="number"' not in html
    assert "studio-logo" in html
    assert "HK DigiVerse AI Studio" in html
    assert "/static/logo.png" in html
    assert "attach-btn" in html
    assert "ref-file-input" in html
    assert "toggle-password-btn" in html
    assert "media-photo-btn" in html
    assert "media-video-btn" in html
    assert 'id="media-photo-btn" data-media="photo" aria-pressed="true"' in html
    assert "clear-prompt-btn" in html
    assert "analyzer-status-bar" in html
    assert "analyzer-load-btn" in html
    assert "help-status-bar" in html
    assert "help-load-btn" in html
    assert "queue-strip" in html
    assert "nav-admin" in html
    assert "nav-help" in html
    assert "page-admin" in html
    assert "page-help" in html
    assert "theme-toggle-btn" in html
    assert "auth-theme-btn" in html
    assert "ref-use-prompt-btn" in html
    assert "ref-copy-prompt-btn" in html
    assert "nav-analyzer" in html
    assert "page-analyzer" in html
    assert "analyzer-file-input" in html
    assert "analyzer-send-btn" in html
    assert "sidebar-toggle-btn" in html
    assert "rag-dropzone" in html
    assert "help-quick-btns" in html
    assert "rag-doc-title" not in html
    assert "rag-doc-content" not in html
    assert "analyzer-empty-upload-btn" not in html
    assert "analyzer-paste-btn" not in html
    assert "google-login-btn" in html
    assert "/auth/google" in html
    assert "status-pill" not in html
    assert "modal-copy-btn" in html

    health = client.get("/health")
    assert health.status_code == 200
    hjson = health.get_json()
    assert hjson["db"] == "ok"
    assert "models" in hjson
    assert "image_analyzer" in hjson["models"]
    assert "help_agent" in hjson["models"]

    css = client.get("/static/style.css").get_data(as_text=True)
    assert "--bg: #000000" in css
    assert "--text: #ffffff" in css
    assert '[data-theme="white"]' in css
    assert "overflow-y: hidden;" in css

    js_res = client.get("/static/app.js")
    assert js_res.status_code == 200
    js_text = js_res.get_data(as_text=True)
    assert "autoResizeTextarea" in js_text
    assert "copyPromptText" in js_text
    assert "buildPromptBar" in js_text
    assert "submitAnalyzer" in js_text
    assert "downloadMediaFile" in js_text
    assert "deleteJobById" in js_text
    assert "createEyeSvg" in js_text
    assert "ai-loader-stage" in js_text
    assert "feed-media-badge" in js_text
    assert "feed-media-badge" in css

    logo_res = client.get("/static/logo.png")
    assert logo_res.status_code == 200
    assert len(logo_res.get_data()) > 100


def test_02_auth_register_login_logout_and_route_protection(client):
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/status").status_code == 401
    assert client.get("/api/history").status_code == 401
    assert client.get("/api/prompts").status_code == 401
    assert client.post("/api/generate", json={"prompt": "cat"}).status_code == 401

    reg = client.post("/api/register", json={"username": "alice", "password": "secret"})
    assert reg.status_code == 201
    assert reg.get_json()["username"] == "alice"

    assert client.post("/api/register", json={"username": "alice", "password": "secret"}).status_code == 400
    assert client.post("/api/register", json={"username": "x", "password": "12"}).status_code == 400

    assert client.get("/api/me").get_json()["username"] == "alice"

    assert client.post("/api/logout").status_code == 200
    assert client.get("/api/me").status_code == 401

    assert client.post("/api/login", json={"username": "alice", "password": "wrong"}).status_code == 401
    good = client.post("/api/login", json={"username": "alice", "password": "secret"})
    assert good.status_code == 200
    assert good.get_json()["username"] == "alice"


def test_03_bearer_token_authentication_and_revocation(tmp_path, monkeypatch):
    out_dir = tmp_path / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    db_url = f"sqlite:///{(out_dir / 'tok.db').as_posix()}"
    monkeypatch.setattr(config, "OUTPUT_DIR", out_dir)
    monkeypatch.setattr(config, "DATABASE_URL", db_url)
    monkeypatch.setenv("MONGODB_URI", "")
    monkeypatch.setenv("MONGODB_PASSWORD", "")
    monkeypatch.setattr(config, "MONGODB_URI", "")
    monkeypatch.setattr(config, "MONGODB_PASSWORD", "")
    monkeypatch.setattr(config, "USERS_FILE", out_dir / "users.json")
    monkeypatch.setattr(config, "PROMPTS_FILE", out_dir / "prompts.json")
    monkeypatch.setattr(config, "SECRET_KEY_FILE", out_dir / ".secret_key")
    monkeypatch.setattr(config, "MOCK_MODEL", True)

    db.reset_db()
    db.init_db(db_url)
    auth.ensure_seed_accounts()
    auth._tokens.clear()
    generator._jobs.clear()
    generator._job_order.clear()
    model_loader.unload_model()
    model_loader.load_model()
    web_app.app.config["TESTING"] = True
    web_app.app.secret_key = auth.get_secret_key()

    with web_app.app.test_client() as reg_client:
        reg = reg_client.post("/api/register", json={"username": "tokuser", "password": "pass123"})
        token = reg.get_json()["token"]

    # Fresh client without cookies verifies pure Bearer token auth & revocation
    with web_app.app.test_client() as api_client:
        headers = {"Authorization": f"Bearer {token}"}
        assert api_client.get("/api/me").status_code == 401
        assert api_client.get("/api/me", headers=headers).get_json()["username"] == "tokuser"
        assert api_client.get("/api/status", headers=headers).get_json()["status"] == "ready"

        gen = api_client.post("/api/generate", headers=headers, json={"prompt": "monochrome chair"})
        assert gen.status_code == 200
        assert len(api_client.get("/api/prompts", headers=headers).get_json()) == 1

        api_client.post("/api/logout", headers=headers)
        assert api_client.get("/api/me", headers=headers).status_code == 401

    model_loader.unload_model()
    auth._tokens.clear()
    db.reset_db()


def test_04_prompt_auto_sizing_and_default_1024(client):
    client.post("/api/register", json={"username": "sizer", "password": "pass123"})

    d1 = client.post("/api/generate", json={"prompt": "minimalist glass bottle"}).get_json()
    assert (d1["width"], d1["height"]) == (1024, 1024)
    assert Image.open(config.OUTPUT_DIR / d1["file"]).size == (1024, 1024)

    d2 = client.post("/api/generate", json={"prompt": "cinematic desert highway 16:9"}).get_json()
    assert d2["width"] > d2["height"]

    d3 = client.post("/api/generate", json={"prompt": "editorial cover 512x1024"}).get_json()
    assert (d3["width"], d3["height"]) == (512, 1024)

    d4 = client.post("/api/generate", json={"prompt": "vertical poster of a brutalist tower"}).get_json()
    assert d4["height"] > d4["width"]


def test_05_validation_empty_oversized_and_model_loading(client, monkeypatch):
    client.post("/api/register", json={"username": "validator", "password": "pass123"})

    assert client.post("/api/generate", json={"prompt": ""}).status_code == 400
    assert client.post("/api/generate", json={"prompt": "    "}).status_code == 400
    assert client.post("/api/generate", json={"prompt": "a" * 4001}).status_code == 400

    monkeypatch.setattr(model_loader, "get_state", lambda: {"status": "loading", "message": "Loading..."})
    assert client.post("/api/generate", json={"prompt": "valid prompt"}).status_code == 503


def test_06_20_prompt_cap_and_newest_first_order(client):
    client.post("/api/register", json={"username": "prolific", "password": "pass123"})

    for i in range(25):
        r = client.post("/api/generate", json={"prompt": f"concept artwork {i}"})
        assert r.status_code == 200

    prompts = client.get("/api/prompts").get_json()
    assert len(prompts) == 20
    assert prompts[0]["prompt"] == "concept artwork 24"
    assert prompts[-1]["prompt"] == "concept artwork 5"

    history = client.get("/api/history").get_json()
    assert len(history) == 25


def test_07_gallery_download_delete_and_prompt_persistence(client):
    client.post("/api/register", json={"username": "collector", "password": "pass123"})
    created = client.post("/api/generate", json={"prompt": "monochrome ceramic vase"}).get_json()
    fname = created["file"]

    with client.get(f"/outputs/{fname}") as view_res:
        assert view_res.status_code == 200
        assert view_res.mimetype == "image/png"

    with client.get(f"/outputs/{fname}?download=1") as dl_res:
        assert dl_res.status_code == 200
        assert "attachment" in dl_res.headers.get("Content-Disposition", "")
        assert len(dl_res.data) > 100

    del_res = client.delete(f"/api/image/{fname}")
    assert del_res.status_code == 200
    assert not (config.OUTPUT_DIR / fname).exists()
    assert client.get(f"/outputs/{fname}").status_code == 404
    assert client.get("/api/history").get_json() == []

    prompts = client.get("/api/prompts").get_json()
    assert len(prompts) == 1
    assert prompts[0]["prompt"] == "monochrome ceramic vase"
    assert prompts[0]["image_exists"] is False


def test_08_multi_user_isolation_and_path_traversal_guard(client):
    client.post("/api/register", json={"username": "user_one", "password": "pass123"})
    f1 = client.post("/api/generate", json={"prompt": "user one secret sketch"}).get_json()["file"]
    client.post("/api/logout")

    client.post("/api/register", json={"username": "user_two", "password": "pass123"})
    assert client.get("/api/history").get_json() == []
    assert client.get("/api/prompts").get_json() == []
    assert client.get(f"/outputs/{f1}").status_code == 404
    assert client.delete(f"/api/image/{f1}").status_code == 404
    assert client.get("/outputs/../users.json").status_code == 404
    assert client.delete("/api/image/..%2Fusers.json").status_code == 404


def test_09_reference_image_only_and_combined_prompt_organizer(client):
    client.post("/api/register", json={"username": "designer", "password": "pass123"})
    img_bytes = _make_png_bytes(color=(210, 120, 45), size=(320, 180))

    # Reference image only
    r1 = client.post(
        "/api/generate",
        data={"prompt": "", "image": (BytesIO(img_bytes), "ref.png")},
        content_type="multipart/form-data",
    )
    assert r1.status_code == 200
    d1 = r1.get_json()
    assert d1["mode"] == "image"
    assert d1["image_prompt"] in d1["prompt"]
    assert (d1["width"], d1["height"]) == (1024, 1024)

    # Reference image + text + size hint
    r2 = client.post(
        "/api/generate",
        data={"prompt": "futuristic showroom 16:9", "image": (BytesIO(img_bytes), "ref.png")},
        content_type="multipart/form-data",
    )
    assert r2.status_code == 200
    d2 = r2.get_json()
    assert d2["mode"] == "image+text"
    assert "futuristic showroom 16:9" in d2["prompt"]
    assert d2["image_prompt"] in d2["prompt"]
    assert d2["width"] > d2["height"]

    # Inline data:image URI inside prompt
    b64 = base64.b64encode(_make_png_bytes(color=(20, 20, 20), size=(128, 128))).decode("ascii")
    r3 = client.post("/api/generate", json={"prompt": f"concrete hall data:image/png;base64,{b64} in mist"})
    assert r3.status_code == 200
    d3 = r3.get_json()
    assert d3["mode"] == "image+text"
    assert "data:image" not in d3["prompt"]
    assert "concrete hall in mist" in d3["prompt"]

    # Invalid image upload rejected
    r4 = client.post(
        "/api/generate",
        data={"prompt": "", "image": (BytesIO(b"bad-bytes"), "broken.png")},
        content_type="multipart/form-data",
    )
    assert r4.status_code == 400


def test_10_live_http_server_full_user_journey(tmp_path):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    out_dir = tmp_path / "live_outputs"
    out_dir.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["MOCK_MODEL"] = "1"
    env["HOST"] = "127.0.0.1"
    env["PORT"] = str(port)
    env["OUTPUT_DIR"] = str(out_dir)
    env["MONGODB_URI"] = ""
    env["MONGODB_PASSWORD"] = ""
    env["DATABASE_URL"] = f"sqlite:///{(out_dir / 'live_studio.db').as_posix()}"
    env["USERS_FILE"] = str(out_dir / "users.json")
    env["PROMPTS_FILE"] = str(out_dir / "prompts.json")
    env["SECRET_KEY_FILE"] = str(out_dir / ".secret_key")

    proc = subprocess.Popen(
        [sys.executable, "app.py"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        cj = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
        base = f"http://127.0.0.1:{port}"

        for _ in range(100):
            if proc.poll() is not None:
                raise RuntimeError("Server exited early: " + proc.stdout.read())
            try:
                with opener.open(base + "/", timeout=1) as resp:
                    assert resp.status == 200
                    break
            except Exception:
                time.sleep(0.25)
        else:
            proc.terminate()
            out, _ = proc.communicate(timeout=5)
            raise RuntimeError("Live server did not respond in time. Output: " + out)

        def call_json(path, body=None, method=None):
            data = json.dumps(body).encode() if body is not None else None
            headers = {"Content-Type": "application/json"} if body is not None else {}
            req = urllib.request.Request(
                base + path,
                data=data,
                headers=headers,
                method=method or ("POST" if body is not None else "GET"),
            )
            with opener.open(req, timeout=15) as resp:
                return resp.status, dict(resp.headers), json.loads(resp.read().decode())

        status_code, _, reg = call_json("/api/register", {"username": "live_emp", "password": "password123"})
        assert status_code == 201 and reg["username"] == "live_emp"

        for _ in range(30):
            _, _, st = call_json("/api/status")
            if st["status"] == "ready":
                break
            time.sleep(0.1)
        assert st["status"] == "ready"

        # Text prompt generation (default 1024x1024)
        _, _, g1 = call_json("/api/generate", {"prompt": "minimalist monochrome lamp"})
        assert (g1["width"], g1["height"]) == (1024, 1024)

        # Multipart reference image + prompt generation
        boundary = "----LiveTestBoundary"
        png = _make_png_bytes((180, 180, 180), (120, 120))
        multipart_body = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="prompt"\r\n\r\nchrome finish\r\n'.encode()
            + f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="lamp.png"\r\nContent-Type: image/png\r\n\r\n'.encode()
            + png
            + f"\r\n--{boundary}--\r\n".encode()
        )
        req = urllib.request.Request(
            base + "/api/generate",
            data=multipart_body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        with opener.open(req, timeout=15) as resp:
            g2 = json.loads(resp.read().decode())
        assert g2["mode"] == "image+text"
        assert "chrome finish" in g2["prompt"]

        # Verify prompts & gallery, download, delete, logout
        _, _, prompts = call_json("/api/prompts")
        assert len(prompts) == 2

        _, _, history = call_json("/api/history")
        assert len(history) == 2

        with opener.open(base + f"/outputs/{g1['file']}?download=1", timeout=10) as dl:
            assert "attachment" in dl.headers.get("Content-Disposition", "")
            assert len(dl.read()) > 100

        _, _, deleted = call_json(f"/api/image/{g1['file']}", method="DELETE")
        assert deleted["ok"] is True

        _, _, history_after = call_json("/api/history")
        assert len(history_after) == 1

        _, _, out = call_json("/api/logout", {})
        assert out["ok"] is True

        with pytest.raises(urllib.error.HTTPError) as exc_info:
            call_json("/api/me")
        assert exc_info.value.code == 401
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


def test_11_models_folder_resolution_and_google_oauth(client, tmp_path, monkeypatch):
    # 1. Local models/<sub_dir> and single .safetensors auto-detection
    base_dir = tmp_path / "proj"
    models_dir = base_dir / "models"
    models_dir.mkdir(parents=True)
    sf_root = base_dir / "flux-2-klein-4b.safetensors"
    sf_root.write_bytes(b"fake-safetensors")

    monkeypatch.delenv("MODEL_PATH", raising=False)
    monkeypatch.setattr(config, "BASE_DIR", base_dir)
    monkeypatch.setattr(config, "MODELS_DIR", models_dir)
    assert config.resolve_model_path() == str(sf_root)

    # Single .safetensors inside models/ takes priority over BASE_DIR
    sf_in_models = models_dir / "custom.safetensors"
    sf_in_models.write_bytes(b"fake-safetensors")
    assert config.resolve_model_path() == str(sf_in_models)

    # Diffusers directory inside models/ takes priority over loose .safetensors
    custom_model = models_dir / "my-flux-model"
    custom_model.mkdir(parents=True)
    (custom_model / "model_index.json").write_text("{}", encoding="utf-8")
    assert config.resolve_model_path() == str(custom_model)

    monkeypatch.setenv("MODEL_PATH", "D:/explicit/model")
    assert config.resolve_model_path() == "D:/explicit/model"
    monkeypatch.delenv("MODEL_PATH", raising=False)

    # Verify model_loader single-file .safetensors branch routing
    calls = []
    class _FakeVAE:
        def enable_tiling(self): pass
        def enable_slicing(self): pass
    class _FakePipe:
        vae = _FakeVAE()
    class _FakeTransformer:
        @classmethod
        def from_single_file(cls, path, **kw):
            calls.append(("transformer", path, kw))
            return "fake-transformer"
    class _FakePipeline:
        @classmethod
        def from_pretrained(cls, path, **kw):
            calls.append(("pipeline", path, kw))
            return _FakePipe()

    import diffusers
    monkeypatch.setattr(config, "MOCK_MODEL", False)
    monkeypatch.setattr(model_loader, "check_preflight", lambda: (True, ""))
    monkeypatch.setenv("MODEL_PATH", str(sf_root))
    monkeypatch.setattr(model_loader, "_download_hf_repo", lambda repo: "C:/fake_base_cache")
    monkeypatch.setattr(diffusers, "Flux2Transformer2DModel", _FakeTransformer)
    monkeypatch.setattr(diffusers, "Flux2KleinPipeline", _FakePipeline)
    model_loader.unload_model()
    model_loader.load_model()
    assert model_loader.get_state()["status"] == "ready"
    assert calls[0][0] == "transformer" and calls[0][1] == str(sf_root)
    assert calls[1][0] == "pipeline" and calls[1][2]["transformer"] == "fake-transformer"
    monkeypatch.delenv("MODEL_PATH", raising=False)
    monkeypatch.setattr(config, "MOCK_MODEL", True)
    model_loader.unload_model()
    model_loader.load_model()

    # 2. Google OAuth disabled fallback
    monkeypatch.setattr(config, "GOOGLE_CLIENT_ID", "")
    monkeypatch.setattr(config, "GOOGLE_CLIENT_SECRET", "")
    assert client.get("/api/auth/providers").get_json()["google"] is False
    unconf = client.get("/auth/google")
    assert unconf.status_code == 302
    assert "auth_error=" in unconf.headers["Location"]

    # 3. Google OAuth enabled flow (redirect -> callback -> SQL user created & signed in)
    monkeypatch.setattr(config, "GOOGLE_CLIENT_ID", "test-client-id")
    monkeypatch.setattr(config, "GOOGLE_CLIENT_SECRET", "test-client-secret")
    monkeypatch.setattr(config, "GOOGLE_REDIRECT_URI", "http://localhost:5000/auth/google/callback")
    assert client.get("/api/auth/providers").get_json()["google"] is True

    # Accessing via 127.0.0.1 aligns host to localhost before setting OAuth state cookie
    host_align = client.get("/auth/google", base_url="http://127.0.0.1:5000")
    assert host_align.status_code == 302
    assert host_align.headers["Location"] == "http://localhost:5000/auth/google"

    start_res = client.get("/auth/google", base_url="http://localhost:5000")
    assert start_res.status_code == 302
    loc = start_res.headers["Location"]
    assert "accounts.google.com/o/oauth2/v2/auth" in loc
    from urllib.parse import parse_qs, urlparse
    state_val = parse_qs(urlparse(loc).query)["state"][0]

    # Invalid state rejected
    bad_cb = client.get("/auth/google/callback?state=wrong&code=abc")
    assert bad_cb.status_code == 302
    assert "auth_error=" in bad_cb.headers["Location"]

    # Valid callback creates SQL user and authenticates session
    start_res2 = client.get("/auth/google", base_url="http://localhost:5000")
    state2 = parse_qs(urlparse(start_res2.headers["Location"]).query)["state"][0]
    monkeypatch.setattr(
        auth,
        "fetch_google_userinfo",
        lambda code, uri: {"sub": "google-12345", "email": "ada@company.com", "name": "Ada Lovelace", "email_verified": True},
    )
    ok_cb = client.get(f"/auth/google/callback?state={state2}&code=valid-code")
    assert ok_cb.status_code == 302
    assert ok_cb.headers["Location"].endswith("/#/create")

    me_res = client.get("/api/me")
    assert me_res.status_code == 200
    assert me_res.get_json()["username"] == "Ada_Lovelace"

    # Google user can generate and persist in DB
    gen = client.post("/api/generate", json={"prompt": "studio portrait lighting"})
    assert gen.status_code == 200
    assert len(client.get("/api/history").get_json()) == 1


def test_12_mongodb_backend_and_uri_password_resolution(client, monkeypatch):
    # 1. Placeholder YOUR_PASSWORD without MONGODB_PASSWORD stays disabled (falls back to SQL)
    monkeypatch.setenv("MONGODB_URI", "mongodb+srv://lastline03_db_user:YOUR_PASSWORD@cluster0.27tey6o.mongodb.net/multimind")
    monkeypatch.setenv("MONGODB_PASSWORD", "")
    assert config.resolve_mongodb_uri() == ""
    assert db.backend_name() == "sql"

    # 2. Setting MONGODB_PASSWORD URL-encodes special chars cleanly
    monkeypatch.setenv("MONGODB_PASSWORD", "p@ss#1/word")
    resolved = config.resolve_mongodb_uri()
    assert resolved == "mongodb+srv://lastline03_db_user:p%40ss%231%2Fword@cluster0.27tey6o.mongodb.net/multimind"
    assert db.backend_name() == "mongodb"

    # 3. Exercise full MongoDB backend path in db.py with an in-memory collection mock
    class _FakeCursor:
        def __init__(self, docs):
            self._docs = list(docs)
        def sort(self, keys):
            for field, direction in reversed(keys):
                self._docs.sort(key=lambda d: d.get(field, 0), reverse=(direction < 0))
            return self
        def limit(self, n):
            self._docs = self._docs[:n]
            return self
        def __iter__(self):
            return iter(self._docs)

    class _FakeCollection:
        def __init__(self):
            self._docs = []
            self._seq = 0
        def create_index(self, *args, **kwargs):
            pass
        def insert_one(self, doc):
            self._seq += 1
            copy = dict(doc)
            copy.setdefault("_id", self._seq)
            self._docs.append(copy)
        def _match(self, doc, q):
            for k, v in q.items():
                if isinstance(v, dict) and "$nin" in v:
                    if doc.get(k) in v["$nin"]:
                        return False
                elif doc.get(k) != v:
                    return False
            return True
        def find_one(self, q, proj=None):
            for d in self._docs:
                if self._match(d, q):
                    return dict(d)
            return None
        def find(self, q, proj=None):
            return _FakeCursor([dict(d) for d in self._docs if self._match(d, q)])
        def update_one(self, q, upd):
            for d in self._docs:
                if self._match(d, q):
                    d.update(upd.get("$set", {}))
                    break
        def delete_one(self, q):
            for idx, d in enumerate(self._docs):
                if self._match(d, q):
                    self._docs.pop(idx)
                    return type("Res", (), {"deleted_count": 1})()
            return type("Res", (), {"deleted_count": 0})()
        def delete_many(self, q):
            before = len(self._docs)
            self._docs = [d for d in self._docs if not self._match(d, q)]
            return type("Res", (), {"deleted_count": before - len(self._docs)})()

    class _FakeMongoDB:
        def __init__(self):
            self.users = _FakeCollection()
            self.images = _FakeCollection()
            self.prompt_history = _FakeCollection()
        def command(self, name):
            return {"ok": 1}

    fake_mdb = _FakeMongoDB()
    monkeypatch.setattr(db, "_mongo_db", fake_mdb)
    monkeypatch.setattr(db, "_active_mongo_uri", resolved)

    h = client.get("/health")
    assert h.status_code == 200
    assert h.get_json()["db_backend"] == "mongodb"

    assert client.post("/api/register", json={"username": "mongo_user", "password": "pass123"}).status_code == 201
    g = client.post("/api/generate", json={"prompt": "monochrome mongo test"})
    assert g.status_code == 200
    fname = g.get_json()["file"]

    assert len(client.get("/api/history").get_json()) == 1
    assert len(client.get("/api/prompts").get_json()) == 1
    assert client.delete(f"/api/image/{fname}").status_code == 200
    assert client.get("/api/history").get_json() == []


def test_13_video_generation_recording_and_gallery_playback(client):
    client.post("/api/register", json={"username": "videomaker", "password": "pass123"})

    # /api/jobs requires explicit Photo or Video selection
    missing_media = client.post("/api/jobs", json={"prompt": "kinetic monochrome spheres"})
    assert missing_media.status_code == 400
    assert "Photo or Video" in missing_media.get_json()["error"]

    # Generate recorded WebM video
    res = client.post("/api/generate", json={"prompt": "kinetic monochrome spheres", "media_type": "video"})
    assert res.status_code == 200
    rec = res.get_json()
    assert rec["media_type"] == "video"
    assert rec["file"].endswith(".webm")
    assert rec["duration_sec"] >= 1.0

    vid_path = config.OUTPUT_DIR / rec["file"]
    assert vid_path.is_file()

    cap = cv2.VideoCapture(str(vid_path))
    frame_count = 0
    while True:
        ok, _ = cap.read()
        if not ok:
            break
        frame_count += 1
    cap.release()
    assert frame_count >= 12

    with client.get(f"/outputs/{rec['file']}") as stream_res:
        assert stream_res.status_code == 200
        assert stream_res.mimetype == "video/webm"

    with client.get(f"/outputs/{rec['file']}?download=1") as dl_res:
        assert dl_res.status_code == 200
        assert "attachment" in dl_res.headers.get("Content-Disposition", "")

    hist = client.get("/api/history").get_json()
    assert len(hist) == 1 and hist[0]["media_type"] == "video"
    prompts = client.get("/api/prompts").get_json()
    assert len(prompts) == 1 and prompts[0]["media_type"] == "video"

    assert client.delete(f"/api/image/{rec['file']}").status_code == 200
    assert not vid_path.exists()


def test_14_run_queue_stop_and_edit_cancel(client, monkeypatch):
    client.post("/api/register", json={"username": "queueuser", "password": "pass123"})

    started = threading.Event()
    release = threading.Event()

    def slow_mock_pipe(prompt="", width=1024, height=1024, **_kwargs):
        started.set()
        release.wait(timeout=3)
        from types import SimpleNamespace
        return SimpleNamespace(images=[Image.new("RGB", (width, height), (20, 20, 20))])

    monkeypatch.setattr(model_loader, "get_pipeline", lambda: slow_mock_pipe)

    j1_res = client.post("/api/jobs", json={"prompt": "first running prompt", "media_type": "photo"})
    assert j1_res.status_code == 202
    j1 = j1_res.get_json()
    assert started.wait(timeout=2)

    j2_res = client.post("/api/jobs", json={"prompt": "second queued prompt", "media_type": "video"})
    assert j2_res.status_code == 202
    j2 = j2_res.get_json()
    assert j2["status"] == "queued"

    # Stop queued job #2 immediately
    stop2 = client.post(f"/api/jobs/{j2['id']}/stop")
    assert stop2.status_code == 200
    assert stop2.get_json()["status"] == "stopped"

    # Stop running job #1 and release slow pipe
    stop1 = client.post(f"/api/jobs/{j1['id']}/stop")
    assert stop1.status_code == 200
    release.set()

    for _ in range(30):
        jobs = client.get("/api/jobs").get_json()
        by_id = {j["id"]: j for j in jobs}
        if by_id[j1["id"]]["status"] == "stopped":
            break
        time.sleep(0.05)

    by_id = {j["id"]: j for j in client.get("/api/jobs").get_json()}
    assert by_id[j1["id"]]["status"] == "stopped"
    assert by_id[j2["id"]]["status"] == "stopped"
    assert client.get("/api/history").get_json() == []


def test_15_ram_preflight_and_flux_error_messages(client, monkeypatch):
    client.post("/api/register", json={"username": "ramtester", "password": "pass123"})

    # Simulate an 8 GB CPU-only PC with MOCK_MODEL=0 BEFORE generating
    monkeypatch.setattr(config, "MOCK_MODEL", False)
    monkeypatch.setattr(model_loader, "get_system_memory_gb", lambda: (7.9, 1.0))

    import torch
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)

    model_loader.unload_model()
    model_loader.load_model()

    st = client.get("/api/status").get_json()
    assert st["status"] == "error"
    assert st["can_run_flux"] is False
    assert "out of RAM memory" in st["preflight_error"]

    # Pre-generation check blocks before trying to generate
    gen_err = client.post("/api/generate", json={"prompt": "a cat", "media_type": "photo"})
    assert gen_err.status_code == 503
    assert "out of RAM memory" in gen_err.get_json()["error"]

    job_err = client.post("/api/jobs", json={"prompt": "a cat", "media_type": "photo"})
    assert job_err.status_code == 503
    assert "out of RAM memory" in job_err.get_json()["error"]

    # Simulate FLUX returning no images when model IS marked ready
    monkeypatch.setattr(config, "MOCK_MODEL", True)
    model_loader.unload_model()
    model_loader.load_model()
    monkeypatch.setattr(model_loader, "get_pipeline", lambda: (lambda **_kw: type("Out", (), {"images": []})()))
    empty_err = client.post("/api/generate", json={"prompt": "a cat", "media_type": "photo"})
    assert empty_err.status_code == 500
    assert "did not return an image" in empty_err.get_json()["error"]


def test_16_admin_rag_dashboard_user_permissions_and_grounded_help(client):
    # 1. Seeded user1 has role 'user' and CANNOT access Admin RAG routes
    u_login = client.post("/api/login", json={"username": "user1", "password": "user1234"})
    assert u_login.status_code == 200
    assert u_login.get_json()["role"] == "user"
    assert client.get("/api/me").get_json()["role"] == "user"

    assert client.get("/api/admin/rag/documents").status_code == 403
    assert client.post("/api/admin/rag/documents", json={"title": "Hack", "content": "Nope"}).status_code == 403

    # Help Agent refuses to hallucinate when RAG store has no docs
    no_docs_help = client.post("/api/help", json={"question": "What is the logo policy?"}).get_json()
    assert no_docs_help["grounded"] is False
    assert no_docs_help["sources"] == []

    # 2. Seeded admin logs in and uploads documentation to RAG
    client.post("/api/logout")
    a_login = client.post("/api/login", json={"username": "admin", "password": "admin1234"})
    assert a_login.status_code == 200
    assert a_login.get_json()["role"] == "admin"

    doc_res = client.post(
        "/api/admin/rag/documents",
        data={
            "title": "Studio Guidelines",
            "file": (BytesIO(b"All company banners must use monochrome lighting and include the studio emblem in the top corner."), "guide.md"),
        },
        content_type="multipart/form-data",
    )
    assert doc_res.status_code == 201
    doc_id = doc_res.get_json()["doc_id"]

    docs_list = client.get("/api/admin/rag/documents").get_json()
    assert docs_list["total_documents"] == 1
    assert docs_list["total_chunks"] >= 1

    # 3. Normal user queries Help Agent -> gets grounded answer with source, refuses unrelated topic
    client.post("/api/logout")
    client.post("/api/login", json={"username": "user1", "password": "user1234"})

    grounded = client.post("/api/help", json={"question": "How should company banners be styled?"}).get_json()
    assert grounded["grounded"] is True
    assert "Studio Guidelines" in grounded["sources"]
    assert "monochrome lighting" in grounded["answer"]

    ungrounded = client.post("/api/help", json={"question": "How do I configure Kubernetes quantum rockets?"}).get_json()
    assert ungrounded["grounded"] is False
    assert ungrounded["sources"] == []

    # 4. Admin verifies file upload without explicit title and deletes docs -> Help Agent no longer answers from deleted doc
    client.post("/api/logout")
    client.post("/api/login", json={"username": "admin", "password": "admin1234"})

    auto_res = client.post(
        "/api/admin/rag/documents",
        data={"file": (BytesIO(b"Prompt lengths support up to 4000 characters."), "prompt_rules.txt")},
        content_type="multipart/form-data",
    )
    assert auto_res.status_code == 201
    assert auto_res.get_json()["title"] == "prompt_rules"
    auto_id = auto_res.get_json()["doc_id"]
    assert client.delete(f"/api/admin/rag/documents/{auto_id}").status_code == 200

    assert client.delete(f"/api/admin/rag/documents/{doc_id}").status_code == 200
    assert client.get("/api/admin/rag/documents").get_json()["total_documents"] == 0


def test_17_analyze_image_endpoint_and_dedup(client):
    img_bytes = _make_png_bytes(color=(15, 15, 15), size=(200, 200))

    # Unauthenticated blocked
    assert client.post("/api/analyze-image").status_code == 401

    client.post("/api/register", json={"username": "analyzer", "password": "pass123"})

    # Multipart image upload returns converted prompt immediately
    res = client.post(
        "/api/analyze-image",
        data={"image": (BytesIO(img_bytes), "drop.png")},
        content_type="multipart/form-data",
    )
    assert res.status_code == 200
    analyzed = res.get_json()["image_prompt"]
    assert "monochrome" in analyzed

    # Invalid image rejected
    assert client.post(
        "/api/analyze-image",
        data={"image": (BytesIO(b"bad"), "bad.png")},
        content_type="multipart/form-data",
    ).status_code == 400

    # When user keeps/uses the analyzed prompt directly with the image attached, it does not duplicate
    gen = client.post(
        "/api/generate",
        data={"prompt": analyzed, "image": (BytesIO(img_bytes), "drop.png"), "media_type": "photo"},
        content_type="multipart/form-data",
    )
    assert gen.status_code == 200
    data = gen.get_json()
    assert data["prompt"] == analyzed


def test_18_multi_photo_analyzer_page_and_api(client):
    img_dark = _make_png_bytes(color=(15, 15, 15), size=(160, 160))
    img_bright = _make_png_bytes(color=(230, 180, 90), size=(160, 160))

    assert client.post("/api/analyze-images").status_code == 401
    client.post("/api/register", json={"username": "multianalyze", "password": "pass123"})

    # Reject empty request
    assert client.post("/api/analyze-images", data={}, content_type="multipart/form-data").status_code == 400

    # Reject >8 photos
    too_many = [("images", (BytesIO(img_dark), f"p{i}.png")) for i in range(9)]
    assert client.post(
        "/api/analyze-images",
        data=dict(images=[item[1] for item in too_many]),
        content_type="multipart/form-data",
    ).status_code == 400

    # Multi-photo analysis returns per-photo prompts + combined prompt incorporating optional note
    res = client.post(
        "/api/analyze-images",
        data={
            "note": "cinematic product shot",
            "images": [
                (BytesIO(img_dark), "dark.png"),
                (BytesIO(img_bright), "warm.png"),
            ],
        },
        content_type="multipart/form-data",
    )
    assert res.status_code == 200
    payload = res.get_json()
    assert payload["count"] == 2
    assert len(payload["results"]) == 2
    assert payload["results"][0]["filename"] == "dark.png"
    assert payload["results"][1]["filename"] == "warm.png"
    assert "monochrome" in payload["results"][0]["image_prompt"]
    assert "cinematic product shot" in payload["combined_prompt"]
    assert "Photo 1" in payload["combined_prompt"]
    assert "Photo 2" in payload["combined_prompt"]


def test_19_delete_job_and_analyzer_status(client):
    assert client.get("/api/analyzer/status").status_code == 401
    assert client.post("/api/analyzer/load").status_code == 401
    assert client.get("/api/help/status").status_code == 401
    assert client.post("/api/help/load").status_code == 401

    client.post("/api/register", json={"username": "jobdel", "password": "pass123"})

    st = client.get("/api/analyzer/status")
    assert st.status_code == 200
    assert st.get_json()["status"] == "mock"

    load_res = client.post("/api/analyzer/load")
    assert load_res.status_code == 200
    assert load_res.get_json()["mock_mode"] is True

    hst = client.get("/api/help/status")
    assert hst.status_code == 200
    assert hst.get_json()["status"] == "mock"

    hload_res = client.post("/api/help/load")
    assert hload_res.status_code == 200
    assert hload_res.get_json()["mock_mode"] is True

    j_res = client.post("/api/jobs", json={"prompt": "delete me", "media_type": "photo"})
    assert j_res.status_code == 202
    jid = j_res.get_json()["id"]

    del_res = client.delete(f"/api/jobs/{jid}")
    assert del_res.status_code == 200
    assert del_res.get_json()["ok"] is True
    assert client.delete(f"/api/jobs/{jid}").status_code == 404




