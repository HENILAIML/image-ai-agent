"""Unit tests (mock/fake pipelines) and @pytest.mark.gpu tests for FLUX.2 Klein image studio."""
from __future__ import annotations

from io import BytesIO
import os
import threading
import time
from types import SimpleNamespace

from PIL import Image
import pytest
import torch

os.environ["MONGODB_URI"] = ""
os.environ["MONGODB_PASSWORD"] = ""
os.environ["LOAD_AUX_MODELS"] = "0"
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "admin1234"
os.environ["USER_USERNAME"] = "user1"
os.environ["USER_PASSWORD"] = "user1234"

import app as web_app
import auth
import config
import db
import model_loader
from services import image_service
from services.job_queue import job_queue
from services.model_manager import model_manager


def _make_solid_image_bytes(color: tuple[int, int, int], size=(320, 240), fmt="PNG") -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, color).save(buf, format=fmt)
    return buf.getvalue()


def _poll_job_done(client, job_id: str, timeout: float = 10.0) -> dict:
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        res = client.get(f"/api/jobs/{job_id}")
        assert res.status_code == 200
        last = res.get_json()
        if last["status"] in ("done", "failed", "cancelled"):
            return last
        time.sleep(0.05)
    raise AssertionError(f"Job {job_id} did not finish within {timeout}s; last={last}")


@pytest.fixture()
def studio_client(tmp_path, monkeypatch):
    """Isolated Flask client with temp SQLite DB and temp OUTPUT_DIR (unit/mock mode)."""
    out_dir = tmp_path / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    db_url = f"sqlite:///{(out_dir / 'studio_unit.db').as_posix()}"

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
    job_queue.reset()
    model_manager.unload_active("test_setup")
    model_loader.unload_model()
    model_loader.load_model()

    web_app.app.config["TESTING"] = True
    web_app.app.secret_key = auth.get_secret_key()
    with web_app.app.test_client() as client:
        reg = client.post("/api/register", json={"username": "ltxuser", "password": "pass123"})
        assert reg.status_code in (200, 201)
        yield client

    job_queue.reset()
    model_manager.unload_active("test_teardown")
    model_loader.unload_model()
    auth._tokens.clear()
    db.reset_db()


def test_unit_health_and_status_telemetry(studio_client):
    h = studio_client.get("/api/health")
    assert h.status_code == 200
    hjson = h.get_json()
    assert hjson["ok"] is True
    assert "loaded_model" in hjson
    assert "vram" in hjson
    assert "ram" in hjson
    assert "queue_length" in hjson
    assert "HR" in hjson["hr_notice"]

    st = studio_client.get("/api/status")
    assert st.status_code == 200
    sjson = st.get_json()
    assert "video_model" not in sjson
    assert "ram" in sjson and "vram" in sjson


def test_unit_flux_text_to_image_and_signature_safety(studio_client, monkeypatch):
    captured = {}

    class StrictFluxKleinPipe:
        """Accepts no negative_prompt parameter, matching real Flux2KleinPipeline signature."""

        def __call__(self, prompt, height=1024, width=1024, num_inference_steps=4, guidance_scale=1.0, generator=None, **_kwargs):
            captured["prompt"] = prompt
            captured["size"] = (width, height)
            captured["steps"] = num_inference_steps
            return SimpleNamespace(images=[Image.new("RGB", (width, height), (35, 110, 200))])

    monkeypatch.setattr(model_loader, "get_pipeline", lambda: StrictFluxKleinPipe())
    monkeypatch.setattr(config, "MOCK_MODEL", True)

    res = studio_client.post(
        "/api/generate/text-to-image",
        json={
            "prompt": "Doraemon waving at the camera, flat anime art",
            "aspect_ratio": "16:9",
            "steps": 4,
            "negative_prompt": "blurry",
            "seed": 1234,
        },
    )
    assert res.status_code == 202
    job_id = res.get_json()["id"]

    done = _poll_job_done(studio_client, job_id)
    assert done["status"] == "done"
    assert done["progress"] == 100
    rec = done["result"]
    assert rec["type"] == "image"
    assert rec["image_id"].startswith("img_")
    assert rec["file"].endswith(".png")
    assert (config.OUTPUT_DIR / rec["file"]).is_file()
    assert captured["steps"] == 4
    assert captured["size"] == (1344, 768)

    hist = studio_client.get("/api/history").get_json()
    assert len(hist) == 1
    assert hist[0]["image_id"] == rec["image_id"]


def test_unit_image_oom_marks_job_failed_without_crashing_flask(studio_client, monkeypatch):
    class FailingOOMPipe:
        def __call__(self, **kwargs):
            raise torch.cuda.OutOfMemoryError("CUDA out of memory simulated")

    monkeypatch.setattr(model_loader, "get_pipeline", lambda: FailingOOMPipe())

    res = studio_client.post("/api/generate/text-to-image", json={"prompt": "test oom recovery"})
    assert res.status_code == 202
    done = _poll_job_done(studio_client, res.get_json()["id"])
    assert done["status"] == "failed"
    assert "out of memory" in done["error"].lower()
    assert studio_client.get("/api/health").status_code == 200


def test_unit_video_routes_and_buttons_removed(studio_client):
    home = studio_client.get("/")
    assert home.status_code == 200
    html = home.get_data(as_text=True)
    for removed_id in (
        "image-options-controls",
        "image-ratio-select",
        "image-steps-select",
        "media-video-btn",
        "media-i2v-btn",
        "video-length-controls",
        "i2v-extra-panel",
        "modal-video",
        "modal-make-video-btn",
        "sharp-video-prompt-btn",
    ):
        assert removed_id not in html

    # Default size without prompt hint is 1024x1024; prompt hint sizes dynamically
    def_res = studio_client.post("/api/generate/text-to-image", json={"prompt": "minimalist glass sculpture"})
    assert def_res.status_code == 202
    def_done = _poll_job_done(studio_client, def_res.get_json()["id"])
    assert def_done["status"] == "done"
    assert (def_done["result"]["width"], def_done["result"]["height"]) == (1024, 1024)

    dyn_res = studio_client.post("/api/generate/text-to-image", json={"prompt": "wide desert highway 16:9"})
    assert dyn_res.status_code == 202
    dyn_done = _poll_job_done(studio_client, dyn_res.get_json()["id"])
    assert dyn_done["status"] == "done"
    assert dyn_done["result"]["width"] > dyn_done["result"]["height"]

    for post_path in (
        "/api/generate/text-to-video",
        "/api/video/text-to-video",
        "/api/generate/image-to-video",
        "/api/video/image-to-video",
    ):
        assert studio_client.post(post_path, json={"prompt": "test"}).status_code == 404

    for get_path in (
        "/api/video/status/job_1",
        "/api/video/history",
    ):
        assert studio_client.get(get_path).status_code == 404

    bad_gen = studio_client.post("/api/generate", json={"prompt": "test", "media_type": "video"})
    assert bad_gen.status_code == 400
    bad_job = studio_client.post("/api/jobs", json={"prompt": "test", "media_type": "video"})
    assert bad_job.status_code == 400


def test_unit_legacy_video_records_hidden_safely_without_deleting(studio_client):
    # Create one normal PNG image record
    img_res = studio_client.post("/api/generate/text-to-image", json={"prompt": "valid photo"})
    assert img_res.status_code == 202
    img_job = _poll_job_done(studio_client, img_res.get_json()["id"])
    assert img_job["status"] == "done"

    # Seed a legacy video DB row + .mp4 file on disk (must NEVER crash or be deleted)
    legacy_file = "vid_legacy_123.mp4"
    legacy_path = config.OUTPUT_DIR / legacy_file
    legacy_path.write_bytes(b"legacy-mp4-bytes")
    db.save_image_and_prompt(
        {
            "id": "vid_legacy_123",
            "image_id": "vid_legacy_123",
            "file": legacy_file,
            "prompt": "old video prompt",
            "mode": "text-to-video",
            "media_type": "video",
            "type": "video",
            "duration_sec": 2.0,
            "width": 512,
            "height": 320,
            "seed": 1,
            "time": int(time.time()) + 5,
            "user": "ltxuser",
            "user_key": "ltxuser",
        },
        config.PROMPT_LIMIT,
    )

    hist = studio_client.get("/api/history").get_json()
    assert len(hist) == 1
    assert hist[0]["file"] == img_job["result"]["file"]

    prompts = studio_client.get("/api/prompts").get_json()
    assert len(prompts) == 1
    assert prompts[0]["prompt"] == "valid photo"

    # Old video URL returns 404 while DB row and file stay preserved
    assert studio_client.get(f"/outputs/{legacy_file}").status_code == 404
    assert legacy_path.is_file()
    assert db.get_image_by_id("vid_legacy_123", "ltxuser") is not None


def test_unit_t4_dtype_picks_fp16_on_turing_and_bf16_on_ampere(monkeypatch):
    from services.model_manager import select_torch_dtype

    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(torch.cuda, "is_bf16_supported", lambda: True)

    monkeypatch.setattr(torch.cuda, "get_device_capability", lambda _idx=0: (7, 5))
    dt_t4, name_t4 = select_torch_dtype(0, "auto")
    assert dt_t4 is torch.float16 and name_t4 == "float16"

    monkeypatch.setattr(torch.cuda, "get_device_capability", lambda _idx=0: (8, 6))
    dt_amp, name_amp = select_torch_dtype(0, "auto")
    assert dt_amp is torch.bfloat16 and name_amp == "bfloat16"


def test_unit_image_to_image_route_forwards_image_and_cleans_upload(studio_client, monkeypatch):
    seen = {}

    class SpyFluxI2IPipe:
        def __call__(self, prompt, image=None, width=512, height=512, num_inference_steps=4, guidance_scale=1.0, **_kwargs):
            seen["prompt"] = prompt
            seen["has_image"] = image is not None
            seen["size"] = (width, height)
            return SimpleNamespace(images=[Image.new("RGB", (width, height), (90, 40, 200))])

    monkeypatch.setattr(model_loader, "get_pipeline", lambda: SpyFluxI2IPipe())

    in_bytes = _make_solid_image_bytes((220, 40, 40), size=(512, 512), fmt="PNG")
    res = studio_client.post(
        "/api/generate/image-to-image",
        data={
            "prompt": "Turn this car silver at sunset",
            "width": "512",
            "height": "512",
            "steps": "4",
            "image": (BytesIO(in_bytes), "input.png"),
        },
        content_type="multipart/form-data",
    )
    assert res.status_code == 202
    done = _poll_job_done(studio_client, res.get_json()["id"])
    assert done["status"] == "done"
    assert seen["has_image"] is True
    assert seen["size"] == (512, 512)
    tmp_uploads = config.OUTPUT_DIR / "tmp_uploads"
    assert not tmp_uploads.exists() or list(tmp_uploads.iterdir()) == []


def test_unit_cancel_queued_and_running_job_via_routes(studio_client, monkeypatch):
    started = threading.Event()
    release = threading.Event()

    def slow_pipe(**kwargs):
        started.set()
        release.wait(timeout=3)
        return SimpleNamespace(images=[Image.new("RGB", (512, 512), (10, 10, 10))])

    monkeypatch.setattr(model_loader, "get_pipeline", lambda: slow_pipe)

    j1 = studio_client.post("/api/generate/text-to-image", json={"prompt": "job one"}).get_json()["id"]
    assert started.wait(timeout=2)
    j2 = studio_client.post("/api/generate/text-to-image", json={"prompt": "job two"}).get_json()["id"]

    c2 = studio_client.post(f"/api/jobs/{j2}/cancel")
    assert c2.status_code == 200
    assert c2.get_json()["status"] == "cancelled"

    c1 = studio_client.post(f"/api/jobs/{j1}/cancel")
    assert c1.status_code == 200
    release.set()
    done1 = _poll_job_done(studio_client, j1)
    assert done1["status"] == "cancelled"


@pytest.mark.gpu
def test_gpu_real_flux_t2i_and_i2i():
    """Real GPU verification for Kaggle T4 / local CUDA (MOCK_MODEL=0 pytest -m gpu -v -s)."""
    if not torch.cuda.is_available() or config.MOCK_MODEL:
        pytest.skip("Requires real CUDA GPU and MOCK_MODEL=0")

    img_res = image_service.generate_text_to_image(
        prompt="Studio photo of a red sports car, crisp lighting", width=512, height=512, steps=4
    )
    assert (config.OUTPUT_DIR / img_res["file"]).is_file()

    src_img = Image.open(config.OUTPUT_DIR / img_res["file"]).convert("RGB")
    i2i_res = image_service.generate_image_to_image(
        prompt="Silver sports car at sunset", reference_image=src_img, width=512, height=512, steps=4
    )
    assert (config.OUTPUT_DIR / i2i_res["file"]).is_file()

    model_manager.unload_active("gpu_test_cleanup")
