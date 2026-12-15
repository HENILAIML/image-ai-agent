"""Shared non-blocking job lock so image generation, SmolVLM analysis, and OCR never overlap."""
from __future__ import annotations

from contextlib import contextmanager
import threading

INFERENCE_LOCK = threading.Lock()


class JobBusyError(RuntimeError):
    """Raised immediately when another heavy AI job already holds INFERENCE_LOCK."""


@contextmanager
def acquire_job_lock():
    """Acquire INFERENCE_LOCK without blocking; raise JobBusyError if another job is active."""
    if not INFERENCE_LOCK.acquire(blocking=False):
        raise JobBusyError("Another job is running, please retry shortly.")
    try:
        yield
    finally:
        INFERENCE_LOCK.release()
