"""Tests for reference image upload, SmolVLM analysis, prompt enhancement, and img2img generation."""
from io import BytesIO
import os
import time

from PIL import Image
import pytest

os.environ["MONGODB_URI"] = ""
os.environ["MONGODB_PASSWORD"] = ""

import app as web_app
import auth
import config
import db
import model_loader


def _make_image_bytes(fmt: str = "PNG", size: tuple[int, int] = (240, 160), mode: str = "RGB") -> bytes:
    buf = BytesIO()
    img = Image.new(mode, size, (180, 90, 45))
    img.save(buf, format=fmt)
    return buf.getvalue()


@pytest.fixture()
def authed_client(tmp_path, monkeypatch):
    out_dir = tmp_path / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    db_url = f"sqlite:///{(out_dir / 'test_ref.db').as_posix()}"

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
        reg = client.post("/api/register", json={"username": "refuser", "password": "secret123"})
        assert reg.status_code == 201
        yield client

    model_loader.unload_model()
    auth._tokens.clear()
    db.reset_db()


def test_phase1_upload_valid_formats_and_delete(authed_client):
    for ext, fmt, mode in [
        ("jpg", "JPEG", "RGB"),
        ("jpeg", "JPEG", "RGB"),
        ("png", "PNG", "RGBA"),
        ("webp", "WEBP", "RGB"),
    ]:
        data = _make_image_bytes(fmt=fmt, size=(320, 200), mode=mode)
        res = authed_client.post(
            "/api/image-analysis/upload",
            data={"image": (BytesIO(data), f"../../My Photo.{ext}")},
            content_type="multipart/form-data",
        )
        assert res.status_code == 201, res.get_data(as_text=True)
        payload = res.get_json()
        assert payload["width"] == 320
        assert payload["height"] == 200
        assert payload["url"].endswith(payload["image_id"])

        # Preview works and saved file is RGB without EXIF
        prev = authed_client.get(payload["url"])
        assert prev.status_code == 200
        saved = Image.open(BytesIO(prev.data))
        assert saved.mode == "RGB"
        assert len(saved.getexif()) == 0

        # Delete removes file from disk
        ref_dir = config.get_ref_upload_dir()
        files_before = list(ref_dir.glob(f"{payload['image_id']}.*"))
        assert len(files_before) == 2

        del_res = authed_client.delete(f"/api/image-analysis/{payload['image_id']}")
        assert del_res.status_code == 200
        assert list(ref_dir.glob(f"{payload['image_id']}.*")) == []
        assert authed_client.get(payload["url"]).status_code == 404


def test_phase1_invalid_and_oversized_uploads_and_cleanup(authed_client, monkeypatch):
    # Spoofed .exe renamed to .png
    res_exe = authed_client.post(
        "/api/image-analysis/upload",
        data={"image": (BytesIO(b"MZ\x90\x00\x03\x00\x00\x00PE\x00\x00"), "malware.png")},
        content_type="multipart/form-data",
    )
    assert res_exe.status_code == 400

    # Corrupt PNG bytes
    res_corrupt = authed_client.post(
        "/api/image-analysis/upload",
        data={"image": (BytesIO(b"\x89PNG\r\n\x1a\nbad"), "corrupt.png")},
        content_type="multipart/form-data",
    )
    assert res_corrupt.status_code == 400

    # Unsupported extension (BMP)
    bmp_bytes = _make_image_bytes(fmt="BMP", size=(64, 64))
    res_bmp = authed_client.post(
        "/api/image-analysis/upload",
        data={"image": (BytesIO(bmp_bytes), "photo.bmp")},
        content_type="multipart/form-data",
    )
    assert res_bmp.status_code == 400

    # Empty upload
    res_empty = authed_client.post(
        "/api/image-analysis/upload",
        data={"image": (BytesIO(b""), "empty.png")},
        content_type="multipart/form-data",
    )
    assert res_empty.status_code == 400

    # Oversized file (> MAX_REF_UPLOAD_MB)
    big_bytes = b"\x89PNG\r\n\x1a\n" + b"0" * (5 * 1024 * 1024 + 64)
    res_big = authed_client.post(
        "/api/image-analysis/upload",
        data={"image": (BytesIO(big_bytes), "huge.png")},
        content_type="multipart/form-data",
    )
    assert res_big.status_code == 413

    # Oversized dimensions (> MAX_REF_IMAGE_DIM)
    monkeypatch.setattr(config, "MAX_REF_IMAGE_DIM", 100)
    tall_bytes = _make_image_bytes(fmt="PNG", size=(150, 80))
    res_dim = authed_client.post(
        "/api/image-analysis/upload",
        data={"image": (BytesIO(tall_bytes), "tall.png")},
        content_type="multipart/form-data",
    )
    assert res_dim.status_code == 400
    assert "exceed maximum allowed" in res_dim.get_json()["error"]

    # Stale upload cleanup does not touch generated outputs
    monkeypatch.setattr(config, "MAX_REF_IMAGE_DIM", 4096)
    gen_file = config.OUTPUT_DIR / "generated_keep.png"
    gen_file.write_bytes(_make_image_bytes())
    stale_ref = config.get_ref_upload_dir() / "old_stale.png"
    stale_ref.parent.mkdir(parents=True, exist_ok=True)
    stale_ref.write_bytes(_make_image_bytes())
    old_ts = time.time() - (25 * 3600)
    os.utime(stale_ref, (old_ts, old_ts))
    os.utime(gen_file, (old_ts, old_ts))

    up = authed_client.post(
        "/api/image-analysis/upload",
        data={"image": (BytesIO(_make_image_bytes()), "fresh.png")},
        content_type="multipart/form-data",
    )
    assert up.status_code == 201
    assert not stale_ref.exists()
    assert gen_file.exists()


def test_phase2_analyze_singleton_and_robust_json_parsing(authed_client, monkeypatch):
    from services import image_analyzer

    image_analyzer.unload_analyzer()
    load_calls = {"count": 0}

    class _FakeProcessor:
        def apply_chat_template(self, messages, add_generation_prompt=True):
            return "<image>prompt"

        def __call__(self, text=None, images=None, return_tensors="pt"):
            import torch
            assert images and max(images[0].size) <= config.SMOLVLM_MAX_IMAGE_SIDE
            return {"input_ids": torch.tensor([[1, 2, 3]])}

        def batch_decode(self, tokens, skip_special_tokens=True):
            return [
                '```json\n'
                '{\n'
                '  "description": "Sleek matte black wireless headphones on marble",\n'
                '  "objects": ["headphones", "stand"],\n'
                '  "products": ["wireless over-ear headphones"],\n'
                '  "main_colors": ["matte black", "warm white", "silver"],\n'
                '  "background": "minimalist light marble tabletop",\n'
                '  "product_characteristics": ["brushed aluminum hinge", "leather earcups"],\n'
                '  "visual_composition": "three-quarter studio angle, soft diffused lighting",\n'
                '}\n'
                '```'
            ]

    class _FakeModel:
        def to(self, device):
            return self

        def eval(self):
            return self

        def generate(self, **kwargs):
            import torch
            return torch.tensor([[1, 2, 3, 10, 11]])

    def _fake_load(model_id, local_files_only=True, device=None, dtype=None):
        load_calls["count"] += 1
        return _FakeProcessor(), _FakeModel()

    monkeypatch.setattr(image_analyzer, "_load_from_pretrained", _fake_load)

    big_img = _make_image_bytes(fmt="PNG", size=(1400, 700))
    up = authed_client.post(
        "/api/image-analysis/upload",
        data={"image": (BytesIO(big_img), "product.png")},
        content_type="multipart/form-data",
    )
    assert up.status_code == 201
    image_id = up.get_json()["image_id"]

    # Missing / unknown image_id
    assert authed_client.post("/api/image-analysis/analyze", json={}).status_code == 400
    assert authed_client.post("/api/image-analysis/analyze", json={"image_id": "a" * 32}).status_code == 404

    # First call loads once and returns normalized JSON (even with trailing comma + code fences)
    r1 = authed_client.post("/api/image-analysis/analyze", json={"image_id": image_id})
    assert r1.status_code == 200
    p1 = r1.get_json()
    assert load_calls["count"] == 1
    assert p1["analysis"]["products"] == ["wireless over-ear headphones"]
    assert p1["analysis"]["main_colors"] == ["matte black", "warm white", "silver"]
    assert isinstance(p1["elapsed_seconds"], float)

    # Second call reuses singleton without reloading
    r2 = authed_client.post("/api/image-analysis/analyze", json={"image_id": image_id})
    assert r2.status_code == 200
    assert load_calls["count"] == 1

    # Non-JSON garbage still returns structured fallback, never 500
    fallback = image_analyzer.parse_analysis_response("A warm ceramic mug sitting near a window.")
    assert fallback["description"] == "A warm ceramic mug sitting near a window."
    for key in image_analyzer.ANALYSIS_KEYS:
        assert key in fallback

    # Timeout & load failure mapping
    monkeypatch.setattr(image_analyzer, "_run_smolvlm_inference", lambda _img, force_cpu=False: (_ for _ in ()).throw(image_analyzer.AnalyzerTimeoutError("timed out")))
    assert authed_client.post("/api/image-analysis/analyze", json={"image_id": image_id}).status_code == 504
    monkeypatch.setattr(image_analyzer, "_run_smolvlm_inference", lambda _img, force_cpu=False: (_ for _ in ()).throw(image_analyzer.AnalyzerLoadError("missing offline")))
    assert authed_client.post("/api/image-analysis/analyze", json={"image_id": image_id}).status_code == 503
    image_analyzer.unload_analyzer()


def test_phase3_enhance_prompt_preserves_original_and_word_budget(authed_client):
    original = "Place this product on a sunlit oak table for an editorial ad"
    analysis = {
        "description": "Matte black wireless headphones resting on a stone stand",
        "objects": ["headphones", "stand"],
        "products": ["wireless headphones"],
        "main_colors": ["matte black", "silver", "warm gray"],
        "background": "minimalist concrete studio backdrop",
        "product_characteristics": ["brushed metal headband", "plush leather earpads"],
        "visual_composition": "three-quarter product shot, soft diffused key light",
    }

    res = authed_client.post(
        "/api/image-analysis/enhance-prompt",
        json={"original_prompt": original, "analysis": analysis},
    )
    assert res.status_code == 200
    data = res.get_json()
    assert data["original_prompt"] == original
    enhanced = data["enhanced_prompt"]
    assert enhanced.startswith(original)
    assert "wireless headphones" in enhanced
    assert "matte black" in enhanced
    assert len(enhanced.split()) <= 70

    # Empty request rejected
    assert authed_client.post("/api/image-analysis/enhance-prompt", json={}).status_code == 400


def test_phase4_generate_with_reference_and_flux2_reuse(authed_client, monkeypatch):
    # Upload a reference image
    up = authed_client.post(
        "/api/image-analysis/upload",
        data={"image": (BytesIO(_make_image_bytes(fmt="PNG", size=(400, 300))), "chair.png")},
        content_type="multipart/form-data",
    )
    assert up.status_code == 201
    image_id = up.get_json()["image_id"]

    # Missing image_id / unknown image_id / invalid dimensions
    assert authed_client.post("/api/image-generation/generate-with-reference", json={"final_prompt": "x"}).status_code == 400
    assert authed_client.post("/api/image-generation/generate-with-reference", json={"image_id": "b" * 32, "final_prompt": "x"}).status_code == 404
    assert authed_client.post("/api/image-generation/generate-with-reference", json={"image_id": image_id, "final_prompt": "x", "width": 64}).status_code == 400

    # Mock Flux.2 reference generation stores metadata and appears in history & /outputs/
    gen = authed_client.post(
        "/api/image-generation/generate-with-reference",
        json={
            "image_id": image_id,
            "original_prompt": "Put this chair in a Nordic loft",
            "final_prompt": "Put this chair in a Nordic loft, oak wood, warm light, high detail",
            "width": 512,
            "height": 512,
            "steps": 4,
        },
    )
    assert gen.status_code == 200, gen.get_data(as_text=True)
    rec = gen.get_json()
    assert rec["mode"] == "reference"
    assert rec["reference_image_id"] == image_id
    assert rec["original_prompt"] == "Put this chair in a Nordic loft"
    assert rec["enhanced_prompt"] == "Put this chair in a Nordic loft, oak wood, warm light, high detail"
    assert (rec["width"], rec["height"]) == (512, 512)
    assert (config.OUTPUT_DIR / rec["file"]).is_file()
    assert authed_client.get(f"/outputs/{rec['file']}").status_code == 200

    history = authed_client.get("/api/history").get_json()
    assert len(history) == 1
    assert history[0]["reference_image_id"] == image_id

    # Verify non-mock reference generation reuses the existing loaded Flux.2 Klein pipeline with image=
    from types import SimpleNamespace

    pipe_calls = []

    class _FakeFlux2Pipe:
        def __call__(self, **kwargs):
            pipe_calls.append(kwargs)
            assert kwargs["image"].size == (512, 512)
            assert kwargs["width"] == 512 and kwargs["height"] == 512
            return SimpleNamespace(images=[Image.new("RGB", (512, 512), (42, 42, 42))])

    fake_flux_pipe = _FakeFlux2Pipe()
    monkeypatch.setattr(config, "MOCK_MODEL", False)
    monkeypatch.setitem(model_loader._state, "pipe", fake_flux_pipe)
    monkeypatch.setitem(model_loader._state, "status", "ready")

    r_flux_1 = authed_client.post(
        "/api/image-generation/generate-with-reference",
        json={
            "image_id": image_id,
            "original_prompt": "chair",
            "final_prompt": "chair in studio",
            "width": 512,
            "height": 512,
            "steps": 4,
        },
    )
    assert r_flux_1.status_code == 200
    assert len(pipe_calls) == 1
    assert pipe_calls[0]["prompt"] == "chair in studio"


def test_phase6_live_http_reference_workflow_and_regressions(tmp_path):
    """End-to-end live Flask server test: upload -> replace -> enhance -> generate-with-reference -> history/gallery."""
    import http.cookiejar
    import json
    import socket
    import subprocess
    import sys
    import urllib.request

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    out_dir = tmp_path / "live_ref_outputs"
    out_dir.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["MOCK_MODEL"] = "1"
    env["HOST"] = "127.0.0.1"
    env["PORT"] = str(port)
    env["OUTPUT_DIR"] = str(out_dir)
    env["MONGODB_URI"] = ""
    env["MONGODB_PASSWORD"] = ""
    env["DATABASE_URL"] = f"sqlite:///{(out_dir / 'live_ref.db').as_posix()}"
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

        for _ in range(80):
            if proc.poll() is not None:
                raise RuntimeError("Server exited early: " + proc.stdout.read())
            try:
                with opener.open(base + "/", timeout=1) as resp:
                    html = resp.read().decode("utf-8")
                    assert resp.status == 200
                    assert "analyze-btn" in html
                    assert "enhance-prompt-btn" in html
                    assert "ref-generate-btn" in html
                    break
            except Exception:
                time.sleep(0.25)
        else:
            proc.terminate()
            raise RuntimeError("Live server did not respond in time.")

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
                return resp.status, json.loads(resp.read().decode())

        def upload_file(filename, raw_bytes, mime="image/png"):
            boundary = "----RefLiveBoundary"
            body = (
                f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="{filename}"\r\nContent-Type: {mime}\r\n\r\n'.encode()
                + raw_bytes
                + f"\r\n--{boundary}--\r\n".encode()
            )
            req = urllib.request.Request(
                base + "/api/image-analysis/upload",
                data=body,
                headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
                method="POST",
            )
            with opener.open(req, timeout=15) as resp:
                return resp.status, json.loads(resp.read().decode())

        st_code, _ = call_json("/api/register", {"username": "live_ref", "password": "password123"})
        assert st_code == 201

        for _ in range(30):
            _, status = call_json("/api/status")
            if status["status"] == "ready":
                break
            time.sleep(0.1)
        assert status["status"] == "ready"

        # 1. Upload first image, then replace (delete old + upload new)
        up1_code, up1 = upload_file("first.png", _make_image_bytes("PNG", (300, 200)))
        assert up1_code == 201
        del_code, del_body = call_json(f"/api/image-analysis/{up1['image_id']}", method="DELETE")
        assert del_code == 200 and del_body["ok"] is True

        up2_code, up2 = upload_file("second.webp", _make_image_bytes("WEBP", (640, 480)), mime="image/webp")
        assert up2_code == 201 and up2["width"] == 640 and up2["height"] == 480

        # 2. Enhance prompt deterministically using analysis payload
        enh_code, enh = call_json(
            "/api/image-analysis/enhance-prompt",
            {
                "original_prompt": "Place on brushed steel desk",
                "analysis": {
                    "description": "Minimalist desk lamp",
                    "objects": ["lamp"],
                    "products": ["desk lamp"],
                    "main_colors": ["matte black", "brass"],
                    "background": "warm concrete wall",
                    "product_characteristics": ["angled arm"],
                    "visual_composition": "side profile studio lighting",
                },
            },
        )
        assert enh_code == 200
        assert enh["original_prompt"] == "Place on brushed steel desk"
        assert "desk lamp" in enh["enhanced_prompt"]

        # 3. Generate with reference
        gen_code, gen = call_json(
            "/api/image-generation/generate-with-reference",
            {
                "image_id": up2["image_id"],
                "original_prompt": enh["original_prompt"],
                "final_prompt": enh["enhanced_prompt"],
                "width": 512,
                "height": 512,
            },
        )
        assert gen_code == 200
        assert gen["mode"] == "reference"
        assert gen["reference_image_id"] == up2["image_id"]

        # 4. Verify history & /outputs/ & regression on /api/generate
        _, hist = call_json("/api/history")
        assert len(hist) == 1 and hist[0]["file"] == gen["file"]
        with opener.open(base + f"/outputs/{gen['file']}", timeout=10) as img_resp:
            assert img_resp.status == 200 and len(img_resp.read()) > 100

        txt_code, txt_gen = call_json("/api/generate", {"prompt": "minimalist glass sculpture"})
        assert txt_code == 200 and txt_gen["mode"] == "text"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


def test_module_a_cross_user_isolation_and_nonblocking_busy_lock(authed_client, monkeypatch):
    from services.inference_lock import INFERENCE_LOCK

    # User A uploads an image
    up = authed_client.post(
        "/api/image-analysis/upload",
        data={"image": (BytesIO(_make_image_bytes("PNG", (200, 150))), "private.png")},
        content_type="multipart/form-data",
    )
    assert up.status_code == 201
    image_id = up.get_json()["image_id"]

    # Busy lock returns 429 immediately (non-blocking) for generate, analyze, and generate-with-reference
    assert INFERENCE_LOCK.acquire(blocking=False)
    try:
        t0 = time.perf_counter()
        r_gen = authed_client.post("/api/generate", json={"prompt": "studio cube"})
        r_ana = authed_client.post("/api/image-analysis/analyze", json={"image_id": image_id})
        r_ref = authed_client.post(
            "/api/image-generation/generate-with-reference",
            json={"image_id": image_id, "final_prompt": "studio cube"},
        )
        elapsed = time.perf_counter() - t0
        assert r_gen.status_code == 429
        assert r_ana.status_code == 429
        assert r_ref.status_code == 429
        assert "Another job is running" in r_gen.get_json()["error"]
        assert elapsed < 1.0
    finally:
        INFERENCE_LOCK.release()

    # Log out and register User B; User B must be denied access to User A's image_id
    authed_client.post("/api/logout")
    assert authed_client.post("/api/register", json={"username": "otheruser", "password": "secret123"}).status_code == 201

    assert authed_client.get(f"/api/image-analysis/uploads/{image_id}").status_code == 404
    assert authed_client.post("/api/image-analysis/analyze", json={"image_id": image_id}).status_code == 404
    assert authed_client.post("/api/image-generation/generate-with-reference", json={"image_id": image_id, "final_prompt": "steal"}).status_code == 404
    assert authed_client.delete(f"/api/image-analysis/{image_id}").status_code == 404

    # Decompression bomb guard check
    monkeypatch.setattr(config, "MAX_IMAGE_PIXELS", 10_000)
    bomb_bytes = _make_image_bytes("PNG", (200, 200))  # 40,000 pixels > 10,000
    r_bomb = authed_client.post(
        "/api/image-analysis/upload",
        data={"image": (BytesIO(bomb_bytes), "bomb.png")},
        content_type="multipart/form-data",
    )
    assert r_bomb.status_code == 400
    assert "decompression limit" in r_bomb.get_json()["error"].lower()
