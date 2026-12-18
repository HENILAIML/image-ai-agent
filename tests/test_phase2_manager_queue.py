"""Unit tests (with fakes, NOT real GPU tests) for ModelManager and JobQueue."""
import threading
import time

import pytest

import config
from services import model_manager as mm_mod
from services.job_queue import JobCancelledError, JobQueue
from services.model_manager import MemoryCheckError, ModelLoadError, ModelManager


def test_unit_model_manager_exclusive_switch_and_unload(monkeypatch):
    monkeypatch.setattr(config, "MOCK_MODEL", False)
    mgr = ModelManager()
    cleanup_calls = []

    monkeypatch.setattr(
        mm_mod,
        "get_memory_snapshot",
        lambda: {
            "ram_total_gb": 16.0,
            "ram_avail_gb": 10.0,
            "cuda_available": True,
            "gpu_name": "Fake RTX 3060",
            "vram_total_gb": 12.0,
            "vram_free_gb": 10.5,
            "vram_allocated_mb": 120.0,
            "vram_reserved_mb": 256.0,
        },
    )
    monkeypatch.setattr(mm_mod, "_release_gpu_and_cpu_memory", lambda: cleanup_calls.append("cleanup"))

    img_pipe = object()
    vid_pipe = object()

    loaded_img, st1 = mgr.ensure_loaded("image", lambda: {"pipeline": img_pipe, "model_id": "flux-fake"})
    assert loaded_img is img_pipe
    assert st1["active_kind"] == "image"
    assert st1["status"] == "ready"
    assert len(cleanup_calls) == 0

    # Switching image -> video unloads image first and runs GC + CUDA cache cleanup
    loaded_vid, st2 = mgr.ensure_loaded("video", lambda: {"pipeline": vid_pipe, "model_id": "wan-fake"})
    assert loaded_vid is vid_pipe
    assert st2["active_kind"] == "video"
    assert mgr.get_active_pipeline("image") is None
    assert len(cleanup_calls) == 1
    assert st2["last_vram_log"]["event"] == "load"


def test_unit_model_manager_refuses_insufficient_vram_and_ram(monkeypatch):
    monkeypatch.setattr(config, "MOCK_MODEL", False)
    mgr = ModelManager()

    # Low free VRAM
    monkeypatch.setattr(
        mm_mod,
        "get_memory_snapshot",
        lambda: {
            "ram_total_gb": 16.0,
            "ram_avail_gb": 9.0,
            "cuda_available": True,
            "gpu_name": "Fake RTX 3060",
            "vram_total_gb": 12.0,
            "vram_free_gb": 1.2,
            "vram_allocated_mb": 10500.0,
            "vram_reserved_mb": 11000.0,
        },
    )
    with pytest.raises(MemoryCheckError) as exc_vram:
        mgr.ensure_loaded("video", lambda: object(), min_vram_gb=4.0)
    assert "need 4.0 GB free" in str(exc_vram.value)
    assert "1.20 GB available" in str(exc_vram.value)
    assert mgr.get_active_pipeline() is None

    # Low free system RAM
    monkeypatch.setattr(
        mm_mod,
        "get_memory_snapshot",
        lambda: {
            "ram_total_gb": 16.0,
            "ram_avail_gb": 1.1,
            "cuda_available": True,
            "gpu_name": "Fake RTX 3060",
            "vram_total_gb": 12.0,
            "vram_free_gb": 11.0,
            "vram_allocated_mb": 0.0,
            "vram_reserved_mb": 0.0,
        },
    )
    with pytest.raises(MemoryCheckError) as exc_ram:
        mgr.ensure_loaded("image", lambda: object(), min_ram_gb=3.5)
    assert "need 3.5 GB free" in str(exc_ram.value)
    assert "1.10 GB available" in str(exc_ram.value)


def test_unit_model_manager_load_failure_cleans_up(monkeypatch):
    monkeypatch.setattr(config, "MOCK_MODEL", False)
    mgr = ModelManager()
    cleanup_calls = []

    monkeypatch.setattr(
        mm_mod,
        "get_memory_snapshot",
        lambda: {
            "ram_total_gb": 16.0,
            "ram_avail_gb": 10.0,
            "cuda_available": True,
            "gpu_name": "Fake RTX 3060",
            "vram_total_gb": 12.0,
            "vram_free_gb": 10.0,
            "vram_allocated_mb": 0.0,
            "vram_reserved_mb": 0.0,
        },
    )
    monkeypatch.setattr(mm_mod, "_release_gpu_and_cpu_memory", lambda: cleanup_calls.append("cleanup"))

    def failing_loader():
        raise RuntimeError("CUDA out of memory while loading weights")

    with pytest.raises(ModelLoadError) as exc:
        mgr.ensure_loaded("video", failing_loader)
    assert "GPU out of memory" in str(exc.value)
    assert mgr.get_status()["status"] == "error"
    assert mgr.get_active_pipeline() is None
    assert len(cleanup_calls) == 1


def test_unit_job_queue_sequential_progress_cancel_and_recovery():
    mgr = ModelManager()
    queue = JobQueue(manager=mgr)

    started_1 = threading.Event()
    release_1 = threading.Event()
    active_count = {"n": 0, "max": 0}

    def run_1(ctx):
        active_count["n"] += 1
        active_count["max"] = max(active_count["max"], active_count["n"])
        ctx.set_stage("generating", 40, "Generating step 1...", cancellable=True)
        started_1.set()
        release_1.wait(timeout=3)
        ctx.raise_if_cancelled()
        ctx.set_stage("saving", 90, "Saving file...", cancellable=False)
        active_count["n"] -= 1
        return {"output_path": "outputs/test_1.png"}

    def run_2(ctx):
        raise RuntimeError("Simulated pipeline error")

    def run_3(ctx):
        ctx.set_stage("generating", 50, "Generating job 3...", cancellable=True)
        return {"output_path": "outputs/test_3.png"}

    j1 = queue.enqueue("text-to-image", "alice", "first", run_1)
    assert started_1.wait(timeout=2)

    j_queued = queue.enqueue("text-to-video", "alice", "cancel while queued", run_3)
    assert j_queued["status"] == "queued"
    cancelled_q = queue.cancel_job(j_queued["id"], "alice")
    assert cancelled_q["status"] == "cancelled"

    # Cross-user cancel blocked
    assert queue.cancel_job(j1["id"], "bob") is None

    # Enqueue failing job 2 and recovering job 3
    j2 = queue.enqueue("text-to-image", "alice", "will fail", run_2)
    j3 = queue.enqueue("image-to-video", "alice", "will succeed", run_3)

    release_1.set()

    for _ in range(60):
        s1 = queue.get_job(j1["id"], "alice")
        s2 = queue.get_job(j2["id"], "alice")
        s3 = queue.get_job(j3["id"], "alice")
        if s1["status"] == "done" and s2["status"] == "failed" and s3["status"] == "done":
            break
        time.sleep(0.05)

    assert active_count["max"] == 1
    assert queue.get_job(j1["id"], "alice")["output_path"] == "outputs/test_1.png"
    assert queue.get_job(j2["id"], "alice")["status"] == "failed"
    assert "Simulated pipeline error" in queue.get_job(j2["id"], "alice")["error"]
    assert queue.get_job(j3["id"], "alice")["status"] == "done"
    assert queue.get_job(j3["id"], "alice")["output_path"] == "outputs/test_3.png"


def test_unit_job_queue_running_cancel_honest_checkpoint():
    mgr = ModelManager()
    queue = JobQueue(manager=mgr)

    in_uncancellable = threading.Event()
    release = threading.Event()

    def run_uncancellable(ctx):
        ctx.set_stage("loading_model", 15, "Loading weights...", cancellable=False)
        in_uncancellable.set()
        release.wait(timeout=3)
        ctx.raise_if_cancelled()
        return {"output_path": "outputs/never.png"}

    j = queue.enqueue("text-to-video", "alice", "cancel during load", run_uncancellable)
    assert in_uncancellable.wait(timeout=2)

    resp = queue.cancel_job(j["id"], "alice")
    assert resp["cancel_requested"] is True
    assert "cannot be interrupted mid-step" in resp["cancel_note"]

    release.set()
    for _ in range(40):
        cur = queue.get_job(j["id"], "alice")
        if cur["status"] == "cancelled":
            break
        time.sleep(0.05)
    assert queue.get_job(j["id"], "alice")["status"] == "cancelled"


def test_unit_dual_gpu_slots_and_lanes_stay_separate(monkeypatch):
    monkeypatch.setattr(config, "MOCK_MODEL", False)
    mgr = ModelManager()
    monkeypatch.setattr(
        mm_mod,
        "get_memory_snapshot",
        lambda gpu_id=0: {
            "ram_total_gb": 16.0,
            "ram_avail_gb": 10.0,
            "disk_free_gb": 40.0,
            "cuda_available": True,
            "cuda_count": 2,
            "gpu_id": gpu_id,
            "gpu_name": f"Fake Tesla T4 #{gpu_id}",
            "compute_capability": "7.5",
            "vram_total_gb": 14.5,
            "vram_free_gb": 14.0,
            "vram_allocated_mb": 0.0,
            "vram_reserved_mb": 0.0,
            "vram_peak_mb": 0.0,
        },
    )

    flux_pipe = object()
    ltx_pipe = object()
    _, st_img = mgr.ensure_loaded("image", lambda: {"pipeline": flux_pipe, "model_id": "flux", "device": "cuda:0"})
    _, st_vid = mgr.ensure_loaded("video", lambda: {"pipeline": ltx_pipe, "model_id": "ltx", "device": "cuda:1"})

    assert st_img["gpu_id"] == 0
    assert st_vid["gpu_id"] == 1
    assert mgr.get_active_pipeline("image") is flux_pipe
    assert mgr.get_active_pipeline("video") is ltx_pipe
    mgr.unload_active("done")
