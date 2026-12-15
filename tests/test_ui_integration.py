"""Tests for unified UI shell, read-only system overview, static assets, offline safety, and XSS/auth guards."""
from io import BytesIO
import os

from PIL import Image
import pytest

os.environ["MONGODB_URI"] = ""
os.environ["MONGODB_PASSWORD"] = ""

import app as web_app
import auth
import config
import db
import model_loader


@pytest.fixture()
def ui_client(tmp_path, monkeypatch):
    out_dir = tmp_path / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    db_url = f"sqlite:///{(out_dir / 'ui_test.db').as_posix()}"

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
    auth._tokens.clear()
    model_loader.unload_model()
    model_loader.load_model()

    web_app.app.config["TESTING"] = True
    web_app.app.secret_key = auth.get_secret_key()
    with web_app.app.test_client() as client:
        yield client

    model_loader.unload_model()
    auth._tokens.clear()
    db.reset_db()


def test_ui_shell_assets_no_cdns_and_no_fake_modules(ui_client):
    res = ui_client.get("/")
    assert res.status_code == 200
    html = res.get_data(as_text=True)

    # All real navigation & page containers exist
    for expected_id in (
        "sidebar-toggle-btn",
        "theme-toggle-btn",
        "nav-dashboard",
        "nav-create",
        "nav-analyze",
        "nav-help",
        "nav-gallery",
        "nav-rag-admin",
        "page-dashboard",
        "page-create",
        "page-analyze",
        "page-help",
        "page-gallery",
        "page-rag-admin",
        "toast-region",
        "shared.css",
        "shared.js",
    ):
        assert expected_id in html

    assert "id=\"page-heading\"" not in html
    assert "https://cdn" not in html.lower()
    assert "http://cdn" not in html.lower()
    assert "video-gen" not in html.lower()

    # Dedicated Admin & Member portal entry paths render cleanly
    assert ui_client.get(config.ADMIN_DASHBOARD_PATH).status_code == 200
    assert ui_client.get(config.MEMBER_DASHBOARD_PATH).status_code == 200

    # Static assets load cleanly with 200
    for asset in ("/static/style.css", "/static/shared.css", "/static/shared.js", "/static/app.js"):
        r = ui_client.get(asset)
        assert r.status_code == 200
        if asset.endswith(".js"):
            assert "innerHTML" not in r.get_data(as_text=True)


def test_system_overview_readonly_never_loads_smolvlm_and_requires_auth(ui_client, monkeypatch):
    from services import image_analyzer

    assert ui_client.get("/api/system/overview").status_code == 401
    image_analyzer.unload_analyzer()

    called = {"loaded": False}
    monkeypatch.setattr(
        image_analyzer,
        "_get_or_load_model",
        lambda *a, **kw: called.__setitem__("loaded", True),
    )

    reg = ui_client.post("/api/register", json={"username": "uicheck", "password": "secret123"})
    assert reg.status_code == 201

    me = ui_client.get("/api/me").get_json()
    assert me["username"] == "uicheck"
    assert me.get("csrf_token")

    ov = ui_client.get("/api/system/overview")
    assert ov.status_code == 200
    data = ov.get_json()
    assert data["db_backend"] == "sql"
    assert data["generation"]["status"] == "ready"
    assert data["analysis"]["loaded"] is False
    assert data["lock_busy"] is False
    assert called["loaded"] is False


def test_xss_prompt_and_offline_analyze_safety(ui_client, monkeypatch):
    from services import image_analyzer

    ui_client.post("/api/register", json={"username": "xssuser", "password": "secret123"})

    xss_prompt = '<script>alert("xss")</script><img src=x onerror=alert(1)>'
    gen = ui_client.post("/api/generate", json={"prompt": xss_prompt})
    assert gen.status_code == 200
    assert gen.get_json()["prompt"] == xss_prompt

    # Offline uncached SmolVLM returns 503 cleanly without crashing
    image_analyzer.unload_analyzer()
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setattr(config, "SMOLVLM_OFFLINE_ONLY", True)

    buf = BytesIO()
    Image.new("RGB", (128, 128), (50, 90, 130)).save(buf, format="PNG")
    up = ui_client.post(
        "/api/image-analysis/upload",
        data={"image": (BytesIO(buf.getvalue()), "<img src=x>.png")},
        content_type="multipart/form-data",
    )
    assert up.status_code == 201
    img_id = up.get_json()["image_id"]

    ana = ui_client.post("/api/image-analysis/analyze", json={"image_id": img_id})
    assert ana.status_code == 503
    assert "error" in ana.get_json()
