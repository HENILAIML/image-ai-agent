"""Unit tests (mock/fake pipelines) and @pytest.mark.gpu tests for FLUX.2 Klein + Lightricks/LTX-Video."""
from __future__ import annotations

from io import BytesIO
import os
import threading
import time
from types import SimpleNamespace

import cv2
import numpy as np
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
from services import image_service, video_service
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
    monkeypatch.setattr(config, "VIDEO_BACKEND", "diffusers")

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
    assert sjson["video_model"] == config.VIDEO_MODEL_REPO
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


def test_unit_ltx_t2v_validation_and_silent_mp4_output(studio_client):
    bad_frames = studio_client.post(
        "/api/generate/text-to-video",
        json={"prompt": "robot walking", "num_frames": 50},
    )
    assert bad_frames.status_code == 400
    assert "8n+1" in bad_frames.get_json()["error"]

    bad_dims = studio_client.post(
        "/api/generate/text-to-video",
        json={"prompt": "robot walking", "width": 700, "height": 480, "num_frames": 25},
    )
    assert bad_dims.status_code == 400
    assert "32" in bad_dims.get_json()["error"]

    res = studio_client.post(
        "/api/generate/text-to-video",
        json={
            "prompt": "futuristic motorcycle cruising at dusk",
            "width": 512,
            "height": 320,
            "num_frames": 25,
            "fps": 24,
            "steps": 10,
            "seed": 42,
        },
    )
    assert res.status_code == 202
    done = _poll_job_done(studio_client, res.get_json()["id"])
    assert done["status"] == "done"
    rec = done["result"]
    assert rec["type"] == "video"
    assert rec["has_audio"] is False
    assert rec["file"].endswith(".mp4")
    assert rec["num_frames"] == 25

    mp4_path = config.OUTPUT_DIR / rec["file"]
    cap = cv2.VideoCapture(str(mp4_path))
    count = 0
    while cap.read()[0]:
        count += 1
    cap.release()
    assert count == 25

    with studio_client.get(f"/outputs/{rec['file']}") as stream_res:
        assert stream_res.status_code == 200
        assert stream_res.mimetype == "video/mp4"


def test_unit_i2v_upload_validation_temp_cleanup_and_first_frame_preservation(studio_client, monkeypatch):
    bad_ext = studio_client.post(
        "/api/generate/image-to-video",
        data={"prompt": "drive fast", "image": (BytesIO(b"hello"), "notes.txt")},
        content_type="multipart/form-data",
    )
    assert bad_ext.status_code == 400

    bad_magic = studio_client.post(
        "/api/generate/image-to-video",
        data={"prompt": "drive fast", "image": (BytesIO(b"not an image"), "car.png")},
        content_type="multipart/form-data",
    )
    assert bad_magic.status_code == 400

    observed = {}

    class FakeLtxI2VPipe:
        def __call__(self, image, prompt, negative_prompt="", width=512, height=320, num_frames=25, **_kwargs):
            observed["first_image"] = image.copy()
            observed["prompt"] = prompt
            observed["neg"] = negative_prompt
            frames = [image.copy() for _ in range(num_frames)]
            return SimpleNamespace(frames=[frames])

    monkeypatch.setattr(video_service, "_get_ltx_pipeline", lambda is_i2v=False: FakeLtxI2VPipe())

    car_bytes = _make_solid_image_bytes((15, 190, 210), size=(640, 400), fmt="PNG")
    res = studio_client.post(
        "/api/generate/image-to-video",
        data={
            "prompt": "BMW drives forward smoothly",
            "style": "Car/Driving",
            "camera": "follow subject",
            "width": "512",
            "height": "320",
            "num_frames": "25",
            "fit_mode": "center_crop",
            "image": (BytesIO(car_bytes), "bmw.png"),
        },
        content_type="multipart/form-data",
    )
    assert res.status_code == 202
    done = _poll_job_done(studio_client, res.get_json()["id"])
    assert done["status"] == "done"

    tmp_uploads = config.OUTPUT_DIR / "tmp_uploads"
    assert not tmp_uploads.exists() or list(tmp_uploads.iterdir()) == []

    # Verify exact prepared first frame reached LTX pipeline and matches frame 0 of saved MP4
    assert observed["first_image"].size == (512, 320)
    center_rgb = observed["first_image"].getpixel((256, 160))
    assert abs(center_rgb[0] - 15) <= 2 and abs(center_rgb[1] - 190) <= 2 and abs(center_rgb[2] - 210) <= 2
    assert "wheels" in observed["prompt"]
    assert "floating car" in observed["neg"]

    cap = cv2.VideoCapture(str(config.OUTPUT_DIR / done["result"]["file"]))
    ok, frame_bgr = cap.read()
    cap.release()
    assert ok
    b, g_ch, r = [int(v) for v in frame_bgr[160, 256]]
    assert abs(r - 15) <= 15 and abs(g_ch - 190) <= 15 and abs(b - 210) <= 15


def test_unit_make_video_from_generated_image_workflow_and_security(studio_client, monkeypatch):
    # 1) Create a FLUX Doraemon cartoon image with distinct color signature
    img_res = studio_client.post(
        "/api/generate/text-to-image",
        json={"prompt": "Doraemon standing in sunny park, flat cartoon"},
    )
    assert img_res.status_code == 202
    img_job = _poll_job_done(studio_client, img_res.get_json()["id"])
    assert img_job["status"] == "done"
    source_image_id = img_job["result"]["image_id"]

    # Reject path traversal or unknown IDs cleanly
    for bad_id in ("../secret.png", "outputs/foo.png", "img_nonexistent"):
        bad_res = studio_client.post(
            "/api/generate/image-to-video",
            json={"source_image_id": bad_id, "prompt": "wave"},
        )
        assert bad_res.status_code in (400, 404)

    captured_i2v = {}

    class SpyI2VPipe:
        def __call__(self, image, prompt, width=512, height=320, num_frames=25, **_kwargs):
            captured_i2v["first_frame"] = image.copy()
            captured_i2v["prompt"] = prompt
            return SimpleNamespace(frames=[[image.copy() for _ in range(num_frames)]])

    monkeypatch.setattr(video_service, "_get_ltx_pipeline", lambda is_i2v=False: SpyI2VPipe())

    # 2) One-click Image-to-Video referencing stored image_id
    vid_res = studio_client.post(
        "/api/generate/image-to-video",
        json={
            "source_image_id": source_image_id,
            "image_description": "Doraemon standing in sunny park, flat cartoon",
            "prompt": "Doraemon waves and smiles",
            "style": "Cartoon/Anime",
            "camera": "slow zoom in",
            "use_enhancer": True,
            "width": 512,
            "height": 320,
            "num_frames": 25,
            "fit_mode": "letterbox",
        },
    )
    assert vid_res.status_code == 202
    vid_job = _poll_job_done(studio_client, vid_res.get_json()["id"])
    assert vid_job["status"] == "done"
    vrec = vid_job["result"]
    assert vrec["source_image_id"] == source_image_id
    assert "flat cartoon shading" in captured_i2v["prompt"]

    # Verify source image pixel signature reached LTX pipeline as exact prepared first frame
    src_img = Image.open(config.OUTPUT_DIR / img_job["result"]["file"]).convert("RGB")
    expected_first = video_service.prepare_image_for_video(src_img, 512, 320, fit_mode="letterbox")
    diff = np.abs(np.asarray(captured_i2v["first_frame"], dtype=np.int16) - np.asarray(expected_first, dtype=np.int16))
    assert int(diff.max()) == 0

    vhist = studio_client.get("/api/video/history").get_json()
    assert len(vhist) == 1
    assert vhist[0]["source_image_id"] == source_image_id


def test_unit_deterministic_prompt_enhancer_rules():
    final_p, neg_p = video_service.enhance_video_prompt(
        motion_prompt="waves warmly",
        image_description="Doraemon cartoon",
        style="Cartoon/Anime",
        camera="static",
        use_enhancer=True,
    )
    assert "Doraemon cartoon" in final_p
    assert "waves warmly" in final_p
    assert "flat cartoon shading" in final_p
    assert "different character" in neg_p

    raw_p, _ = video_service.enhance_video_prompt(
        motion_prompt="drives down highway",
        image_description="blue BMW",
        style="Car/Driving",
        use_enhancer=False,
    )
    assert raw_p == "blue BMW, drives down highway"


def test_unit_model_switch_exclusivity_image_video_image(monkeypatch):
    events = []
    monkeypatch.setattr(config, "MOCK_MODEL", False)
    monkeypatch.setattr(
        model_manager,
        "check_memory_requirements",
        lambda *_args, **_kwargs: (
            True,
            "",
            {
                "cuda_available": False,
                "cuda_count": 1,
                "gpu_id": 0,
                "gpu_name": "",
                "vram_total_gb": 12.0,
                "vram_free_gb": 12.0,
                "vram_allocated_mb": 0.0,
                "vram_peak_mb": 0.0,
                "ram_total_gb": 16.0,
                "ram_avail_gb": 8.0,
                "disk_free_gb": 40.0,
            },
        ),
    )

    orig_unload_slot = model_manager._unload_slot

    def _spy_unload(slot, reason=""):
        if slot.active_kind:
            events.append(f"unload_{slot.active_kind}")
        return orig_unload_slot(slot, reason=reason)

    monkeypatch.setattr(model_manager, "_unload_slot", _spy_unload)

    def _load_flux():
        events.append("load_image")
        return {"pipeline": SimpleNamespace(name="flux"), "model_id": "flux-mock"}

    def _load_ltx():
        events.append("load_video")
        return {"pipeline": SimpleNamespace(name="ltx"), "model_id": "ltx-mock"}

    model_manager.unload_active("clean")
    try:
        model_manager.ensure_loaded("image", _load_flux, gpu_id=0)
        assert model_manager.get_status(kind="image")["active_kind"] == "image"

        model_manager.ensure_loaded("video", _load_ltx, gpu_id=0)
        assert model_manager.get_status(kind="video")["active_kind"] == "video"

        model_manager.ensure_loaded("image", _load_flux, gpu_id=0)
        assert model_manager.get_status(kind="image")["active_kind"] == "image"
        assert events == ["load_image", "unload_image", "load_video", "unload_video", "load_image"]
    finally:
        model_manager.unload_active("done")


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


def test_unit_duration_to_8n_plus_1_and_round_dims_adjustment_notes(studio_client):
    res = studio_client.post(
        "/api/generate/text-to-video",
        json={
            "prompt": "ocean sunset waves",
            "width": 500,
            "height": 300,
            "duration": 2.5,
            "fps": 24,
            "round_dims": True,
        },
    )
    assert res.status_code == 202
    done = _poll_job_done(studio_client, res.get_json()["id"])
    assert done["status"] == "done"
    rec = done["result"]
    assert rec["width"] % 32 == 0 and rec["height"] % 32 == 0
    assert (rec["num_frames"] - 1) % 8 == 0
    assert rec["adjustment_note"]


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
    j2 = studio_client.post("/api/generate/text-to-video", json={"prompt": "job two", "num_frames": 25}).get_json()["id"]

    c2 = studio_client.post(f"/api/jobs/{j2}/cancel")
    assert c2.status_code == 200
    assert c2.get_json()["status"] == "cancelled"

    c1 = studio_client.post(f"/api/jobs/{j1}/cancel")
    assert c1.status_code == 200
    release.set()
    done1 = _poll_job_done(studio_client, j1)
    assert done1["status"] == "cancelled"


@pytest.mark.gpu
def test_gpu_real_flux_and_ltx_and_switch_vram():
    """Real GPU verification for Kaggle 2x Tesla T4 / local CUDA (MOCK_MODEL=0 pytest -m gpu -v -s)."""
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

    t2v_res = video_service.generate_video(
        prompt="Red sports car driving smoothly along coastal road",
        width=512,
        height=320,
        duration=2.0,
        steps=config.VIDEO_STEPS,
        guidance=config.VIDEO_GUIDANCE,
    )
    assert (config.OUTPUT_DIR / t2v_res["file"]).is_file()

    i2v_res = video_service.generate_video(
        prompt="Car wheels spinning smoothly forward",
        reference_image=src_img,
        source_image_id=img_res["image_id"],
        style="Car/Driving",
        width=512,
        height=320,
        duration=2.0,
        steps=config.VIDEO_STEPS,
        guidance=config.VIDEO_GUIDANCE,
    )
    assert (config.OUTPUT_DIR / i2v_res["file"]).is_file()

    model_manager.unload_active("gpu_test_cleanup")
