"""Per-GPU FIFO job queue executing one job per GPU at a time with progress tracking and safe cancel."""
from __future__ import annotations

from collections import deque
import logging
import threading
import time
import uuid
from typing import Any, Callable

import config
from services.model_manager import (
    MemoryCheckError,
    ModelLoadError,
    model_manager,
    resolve_target_gpu_id,
)

logger = logging.getLogger(__name__)

VALID_JOB_TYPES = ("text-to-image", "image-to-image", "text-to-video", "image-to-video")


class JobCancelledError(Exception):
    """Raised when a running job is cancelled at a safe checkpoint or step callback."""


class JobContext:
    """Passed to job runner callables to report progress and check cancellation."""

    def __init__(self, queue: JobQueue, job_id: str, cancel_event: threading.Event) -> None:
        self._queue = queue
        self.job_id = job_id
        self.cancel_event = cancel_event

    def is_cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def raise_if_cancelled(self) -> None:
        if self.cancel_event.is_set():
            raise JobCancelledError("Job cancelled by user.")

    def set_stage(
        self,
        status: str,
        progress: int,
        status_text: str = "",
        cancellable: bool = True,
    ) -> None:
        self._queue._update_job_progress(
            self.job_id,
            status=status,
            progress=progress,
            status_text=status_text,
            cancellable=cancellable,
        )


class JobQueue:
    """Executes one heavy job per GPU lane concurrently across separate GPUs (e.g., T4 GPU 0 + GPU 1)."""

    def __init__(self, manager=None) -> None:
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._jobs: dict[str, dict[str, Any]] = {}
        self._lanes: dict[str, deque[str]] = {}
        self._workers: dict[str, bool] = {}
        self._active_by_lane: dict[str, str | None] = {}
        self._manager = manager or model_manager

    @staticmethod
    def _lane_for_job_type(job_type: str, gpu_id: int | None = None) -> tuple[str, int]:
        if gpu_id is not None:
            idx = max(0, int(gpu_id))
            return f"gpu:{idx}", idx
        kind = "video" if "video" in (job_type or "") else "image"
        idx = resolve_target_gpu_id(kind)
        return f"gpu:{idx}", idx

    def _ensure_worker_locked(self, lane: str) -> None:
        if lane not in self._lanes:
            self._lanes[lane] = deque()
        if not self._workers.get(lane):
            t = threading.Thread(target=self._worker_loop, args=(lane,), name=f"gpu-worker-{lane}", daemon=True)
            t.start()
            self._workers[lane] = True

    def _update_job_progress(
        self,
        job_id: str,
        status: str,
        progress: int,
        status_text: str = "",
        cancellable: bool = True,
    ) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            job["status"] = status
            job["progress"] = max(0, min(100, int(progress)))
            if status_text:
                job["status_text"] = status_text
            job["cancellable"] = bool(cancellable)

    def _worker_loop(self, lane: str) -> None:
        while True:
            with self._cond:
                pending = self._lanes.setdefault(lane, deque())
                while not pending:
                    self._cond.wait()
                job_id = pending.popleft()
                job = self._jobs.get(job_id)
                if job is None or job["status"] != "queued":
                    continue
                if job["cancel_event"].is_set():
                    job["status"] = "cancelled"
                    job["status_text"] = "Cancelled before execution."
                    job["finished_at"] = int(time.time())
                    continue
                self._active_by_lane[lane] = job_id
                job["status"] = "loading_model"
                job["progress"] = 5
                job["status_text"] = f"Loading model on cuda:{job['gpu_id']}..."
                job["cancellable"] = False
                job["started_at"] = time.time()
                runner = job["runner"]
                cancel_event = job["cancel_event"]
                target_gpu = job["gpu_id"]

            ctx = JobContext(self, job_id, cancel_event)
            try:
                result = runner(ctx)
                if cancel_event.is_set():
                    raise JobCancelledError("Job cancelled by user.")
                output_path = ""
                if isinstance(result, dict):
                    output_path = str(result.get("output_path") or result.get("file") or "")
                with self._cond:
                    job["status"] = "done"
                    job["progress"] = 100
                    job["status_text"] = "Done"
                    job["cancellable"] = False
                    job["result"] = result
                    job["output_path"] = output_path
                    job["finished_at"] = int(time.time())
                    self._active_by_lane[lane] = None
            except JobCancelledError as exc:
                with self._cond:
                    job["status"] = "cancelled"
                    job["status_text"] = str(exc) or "Cancelled by user."
                    job["cancellable"] = False
                    job["error"] = ""
                    job["finished_at"] = int(time.time())
                    self._active_by_lane[lane] = None
            except (MemoryCheckError, ModelLoadError) as exc:
                logger.warning("[JobQueue %s] Job %s failed on model/memory: %s", lane, job_id, exc)
                with self._cond:
                    job["status"] = "failed"
                    job["status_text"] = "Failed"
                    job["cancellable"] = False
                    job["error"] = str(exc)
                    job["finished_at"] = int(time.time())
                    self._active_by_lane[lane] = None
            except Exception as exc:
                logger.exception("[JobQueue %s] Job %s failed", lane, job_id)
                err_text = f"{type(exc).__name__}: {exc}"
                if "out of memory" in err_text.lower() or "OutOfMemoryError" in type(exc).__name__:
                    try:
                        self._manager.unload_active(reason="job_oom_cleanup", gpu_id=target_gpu)
                    except Exception:
                        pass
                with self._cond:
                    job["status"] = "failed"
                    job["status_text"] = "Failed"
                    job["cancellable"] = False
                    job["error"] = str(exc)
                    job["finished_at"] = int(time.time())
                    self._active_by_lane[lane] = None

    @staticmethod
    def _serialize_locked(job: dict[str, Any], queue_pos: int = 0) -> dict[str, Any]:
        elapsed = 0
        if job["status"] in ("loading_model", "generating", "saving") and job.get("started_at"):
            elapsed = int(time.time() - job["started_at"])
        return {
            "id": job["id"],
            "job_type": job["job_type"],
            "gpu_id": job["gpu_id"],
            "status": job["status"],
            "progress": job["progress"],
            "status_text": job["status_text"],
            "prompt": job["display_prompt"],
            "output_path": job.get("output_path", ""),
            "error": job.get("error", ""),
            "cancellable": job.get("cancellable", False),
            "cancel_requested": job.get("cancel_requested", False),
            "cancel_note": job.get("cancel_note", ""),
            "queue_position": queue_pos,
            "created_at": job["created_at"],
            "elapsed_sec": elapsed,
            "finished_at": job.get("finished_at"),
            "result": job.get("result"),
        }

    def enqueue(
        self,
        job_type: str,
        username: str,
        prompt: str,
        runner: Callable[[JobContext], Any],
        gpu_id: int | None = None,
    ) -> dict[str, Any]:
        jtype = (job_type or "").strip().lower()
        if jtype not in VALID_JOB_TYPES:
            raise ValueError(f"Unsupported job_type {job_type!r}.")

        lane, resolved_gpu = self._lane_for_job_type(jtype, gpu_id=gpu_id)
        job_id = f"job_{int(time.time())}_{uuid.uuid4().hex[:8]}"
        display = (prompt or "").strip() or jtype
        if len(display) > 120:
            display = display[:117] + "..."

        job = {
            "id": job_id,
            "job_type": jtype,
            "lane": lane,
            "gpu_id": resolved_gpu,
            "username": username,
            "user_key": (username or "default").strip().lower(),
            "display_prompt": display,
            "status": "queued",
            "progress": 0,
            "status_text": "Queued",
            "output_path": "",
            "error": "",
            "cancellable": True,
            "cancel_requested": False,
            "cancel_note": "",
            "created_at": int(time.time()),
            "started_at": None,
            "finished_at": None,
            "result": None,
            "cancel_event": threading.Event(),
            "runner": runner,
        }

        with self._cond:
            self._ensure_worker_locked(lane)
            self._jobs[job_id] = job
            self._lanes[lane].append(job_id)
            pos = len(self._lanes[lane])
            self._cond.notify_all()
            return self._serialize_locked(job, queue_pos=pos)

    def get_job(self, job_id: str, username: str | None = None) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            if username is not None and job["user_key"] != username.strip().lower():
                return None
            pos = 0
            if job["status"] == "queued":
                for idx, jid in enumerate(self._lanes.get(job["lane"], ())):
                    if jid == job_id:
                        pos = idx + 1
                        break
            return self._serialize_locked(job, queue_pos=pos)

    def list_jobs(self, username: str, limit: int | None = None) -> list[dict[str, Any]]:
        user_key = (username or "").strip().lower()
        cap = max(1, int(limit or getattr(config, "MAX_JOB_HISTORY", 50)))
        with self._lock:
            positions: dict[str, int] = {}
            for dq in self._lanes.values():
                for idx, jid in enumerate(dq):
                    positions[jid] = idx + 1
            rows = [j for j in self._jobs.values() if j["user_key"] == user_key]
            rows.sort(key=lambda j: j["created_at"], reverse=True)
            return [self._serialize_locked(j, positions.get(j["id"], 0)) for j in rows[:cap]]

    def cancel_job(self, job_id: str, username: str) -> dict[str, Any] | None:
        user_key = (username or "").strip().lower()
        with self._cond:
            job = self._jobs.get(job_id)
            if job is None or job["user_key"] != user_key:
                return None
            if job["status"] in ("done", "failed", "cancelled"):
                return self._serialize_locked(job, 0)

            job["cancel_event"].set()
            job["cancel_requested"] = True

            if job["status"] == "queued":
                job["status"] = "cancelled"
                job["progress"] = 0
                job["status_text"] = "Cancelled before execution."
                job["cancel_note"] = "Cancelled immediately while queued."
                job["cancellable"] = False
                job["finished_at"] = int(time.time())
                try:
                    self._lanes.get(job["lane"], deque()).remove(job_id)
                except ValueError:
                    pass
            elif job.get("cancellable"):
                job["cancel_note"] = "Cancellation requested; stopping at the next safe diffusion step."
                job["status_text"] = "Cancelling..."
            else:
                job["cancel_note"] = (
                    "Cancellation requested; current model load or file save step cannot be interrupted mid-step "
                    "and will stop immediately afterward."
                )

            return self._serialize_locked(job, 0)

    def delete_job(self, job_id: str, username: str) -> bool:
        user_key = (username or "").strip().lower()
        with self._cond:
            job = self._jobs.get(job_id)
            if job is None or job["user_key"] != user_key:
                return False
            job["cancel_event"].set()
            try:
                self._lanes.get(job["lane"], deque()).remove(job_id)
            except ValueError:
                pass
            self._jobs.pop(job_id, None)
            return True

    def stats(self) -> dict[str, Any]:
        with self._lock:
            queued_total = sum(len(dq) for dq in self._lanes.values())
            active_lanes = {lane: jid for lane, jid in self._active_by_lane.items() if jid}
            return {
                "queue_length": queued_total,
                "active_job_id": next(iter(active_lanes.values()), None),
                "active_by_lane": active_lanes,
                "total_jobs": len(self._jobs),
            }

    def reset(self) -> None:
        with self._cond:
            for job in self._jobs.values():
                job["cancel_event"].set()
            for dq in self._lanes.values():
                dq.clear()
            self._jobs.clear()
            self._active_by_lane.clear()


job_queue = JobQueue()
