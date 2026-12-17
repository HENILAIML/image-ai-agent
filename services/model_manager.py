"""Single-GPU-model manager with pre-load VRAM/RAM checks, safe unloading, and telemetry."""
from __future__ import annotations

import ctypes
import gc
import logging
import os
import threading
import time
from typing import Any, Callable

import config

logger = logging.getLogger(__name__)


class ModelManagerError(RuntimeError):
    """Base error raised by ModelManager."""


class MemoryCheckError(ModelManagerError):
    """Raised when free RAM or GPU VRAM is below the minimum required to load a model."""


class ModelLoadError(ModelManagerError):
    """Raised when loading a model fails (including CUDA OOM)."""


def _get_ram_gb() -> tuple[float, float]:
    """Return (total_ram_gb, available_ram_gb)."""
    try:
        import psutil

        vm = psutil.virtual_memory()
        return round(vm.total / 1024**3, 2), round(vm.available / 1024**3, 2)
    except Exception:
        pass

    if os.name == "nt":
        class _MEM(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        try:
            mem = _MEM()
            mem.dwLength = ctypes.sizeof(mem)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))
            return round(mem.ullTotalPhys / 1024**3, 2), round(mem.ullAvailPhys / 1024**3, 2)
        except Exception:
            return 0.0, 0.0
    return 0.0, 0.0


def get_memory_snapshot() -> dict[str, Any]:
    """Capture current system RAM and CUDA VRAM metrics safely."""
    ram_total_gb, ram_avail_gb = _get_ram_gb()
    snap: dict[str, Any] = {
        "ram_total_gb": ram_total_gb,
        "ram_avail_gb": ram_avail_gb,
        "cuda_available": False,
        "gpu_name": "",
        "vram_total_gb": 0.0,
        "vram_free_gb": 0.0,
        "vram_allocated_mb": 0.0,
        "vram_reserved_mb": 0.0,
    }
    try:
        import torch

        if torch.cuda.is_available():
            snap["cuda_available"] = True
            props = torch.cuda.get_device_properties(0)
            snap["gpu_name"] = getattr(props, "name", "")
            snap["vram_total_gb"] = round(props.total_memory / 1024**3, 2)
            try:
                free_bytes, total_bytes = torch.cuda.mem_get_info(0)
                snap["vram_free_gb"] = round(free_bytes / 1024**3, 2)
                if total_bytes:
                    snap["vram_total_gb"] = round(total_bytes / 1024**3, 2)
            except Exception:
                allocated_gb = torch.cuda.memory_allocated(0) / 1024**3
                snap["vram_free_gb"] = round(max(0.0, snap["vram_total_gb"] - allocated_gb), 2)
            snap["vram_allocated_mb"] = round(torch.cuda.memory_allocated(0) / 1024**2, 2)
            snap["vram_reserved_mb"] = round(torch.cuda.memory_reserved(0) / 1024**2, 2)
    except Exception:
        pass
    return snap


def _release_gpu_and_cpu_memory() -> None:
    """Force Python GC and release cached CUDA allocations."""
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            if hasattr(torch.cuda, "ipc_collect"):
                torch.cuda.ipc_collect()
    except Exception:
        pass


class ModelManager:
    """Manages lazy loading and exclusive GPU residency for one heavy model at a time."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._loaders: dict[str, Callable[[], Any]] = {}
        self._unload_hooks: list[Callable[[], None]] = []
        self._active_kind: str | None = None
        self._pipeline: Any = None
        self._model_id: str = ""
        self._status: str = "idle"
        self._error: str = ""
        self._device: str = ""
        self._dtype: str = ""
        self._offload: str = ""
        self._load_seconds: float = 0.0
        self._last_vram_log: dict[str, Any] = {}

    def register_loader(self, kind: str, loader_fn: Callable[[], Any]) -> None:
        """Register a default loader callable for a model kind ('image' or 'video')."""
        norm = self._normalize_kind(kind)
        with self._lock:
            self._loaders[norm] = loader_fn

    def register_unload_hook(self, hook: Callable[[], None]) -> None:
        """Register a lightweight callback invoked whenever the active model is unloaded."""
        with self._lock:
            if hook not in self._unload_hooks:
                self._unload_hooks.append(hook)

    @staticmethod
    def _normalize_kind(kind: str) -> str:
        norm = (kind or "").strip().lower()
        if norm not in ("image", "video"):
            raise ValueError(f"Unsupported model kind: {kind!r}. Expected 'image' or 'video'.")
        return norm

    def check_memory_requirements(
        self,
        kind: str,
        min_ram_gb: float | None = None,
        min_vram_gb: float | None = None,
        snapshot: dict[str, Any] | None = None,
    ) -> tuple[bool, str, dict[str, Any]]:
        """Check whether free RAM and GPU VRAM meet minimums before loading a model."""
        norm = self._normalize_kind(kind)
        snap = snapshot if snapshot is not None else get_memory_snapshot()

        if config.MOCK_MODEL:
            return True, "", snap

        req_ram = float(config.MIN_FREE_RAM_GB if min_ram_gb is None else min_ram_gb)
        req_vram = float(
            (config.MIN_FREE_VRAM_VIDEO_GB if norm == "video" else config.MIN_FREE_VRAM_IMAGE_GB)
            if min_vram_gb is None
            else min_vram_gb
        )

        avail_ram = snap.get("ram_avail_gb", 0.0)
        total_ram = snap.get("ram_total_gb", 0.0)

        if not snap.get("cuda_available"):
            min_total = float(getattr(config, "MIN_CPU_RAM_GB", 16.0))
            if total_ram > 0 and total_ram < min_total:
                msg = (
                    f"Insufficient RAM for {norm} model: need >= {min_total:.1f} GB total RAM "
                    f"(only {total_ram:.2f} GB total / {avail_ram:.2f} GB available, CPU-only)."
                )
                return False, msg, snap

        if req_ram > 0 and avail_ram > 0 and avail_ram < req_ram:
            msg = (
                f"Insufficient free RAM for {norm} model: need {req_ram:.1f} GB free, "
                f"only {avail_ram:.2f} GB available."
            )
            return False, msg, snap

        if snap.get("cuda_available") and req_vram > 0:
            avail_vram = snap.get("vram_free_gb", 0.0)
            if avail_vram < req_vram:
                msg = (
                    f"Insufficient free GPU VRAM for {norm} model: need {req_vram:.1f} GB free, "
                    f"only {avail_vram:.2f} GB available on {snap.get('gpu_name') or 'GPU'}."
                )
                return False, msg, snap

        return True, "", snap

    def unload_active(self, reason: str = "") -> dict[str, Any]:
        """Unload any active model, run GC, clear CUDA cache, and log before/after memory."""
        with self._lock:
            before = get_memory_snapshot()
            prev_kind = self._active_kind
            prev_model = self._model_id

            pipe = self._pipeline
            self._pipeline = None
            del pipe

            for hook in list(self._unload_hooks):
                try:
                    hook()
                except Exception:
                    pass

            self._active_kind = None
            self._model_id = ""
            self._status = "idle"
            self._device = ""
            self._dtype = ""
            self._offload = ""
            self._load_seconds = 0.0

            _release_gpu_and_cpu_memory()
            after = get_memory_snapshot()

            log_entry = {
                "event": "unload",
                "reason": reason or "manual",
                "previous_kind": prev_kind,
                "previous_model": prev_model,
                "before": before,
                "after": after,
                "timestamp": int(time.time()),
            }
            self._last_vram_log = log_entry
            logger.info(
                "[ModelManager] Unloaded %s (%s) reason=%s | VRAM alloc %.1fMB -> %.1fMB | RAM avail %.2fGB -> %.2fGB",
                prev_kind or "none",
                prev_model or "-",
                log_entry["reason"],
                before["vram_allocated_mb"],
                after["vram_allocated_mb"],
                before["ram_avail_gb"],
                after["ram_avail_gb"],
            )
            return log_entry

    def ensure_loaded(
        self,
        kind: str,
        loader_fn: Callable[[], Any] | None = None,
        min_ram_gb: float | None = None,
        min_vram_gb: float | None = None,
    ) -> tuple[Any, dict[str, Any]]:
        """Return loaded pipeline for `kind`, unloading any other model and verifying memory first."""
        norm = self._normalize_kind(kind)
        with self._lock:
            if self._active_kind == norm and self._pipeline is not None and self._status == "ready":
                return self._pipeline, self.get_status()

            resolved_loader = loader_fn or self._loaders.get(norm)
            if resolved_loader is None:
                raise ModelLoadError(f"No model loader registered for '{norm}'.")

            if self._pipeline is not None or (self._active_kind is not None and self._active_kind != norm):
                self.unload_active(reason=f"switch_to_{norm}")

            ok, mem_msg, snap_before = self.check_memory_requirements(
                norm,
                min_ram_gb=min_ram_gb,
                min_vram_gb=min_vram_gb,
            )
            if not ok:
                self._status = "error"
                self._error = mem_msg
                raise MemoryCheckError(mem_msg)

            self._status = "loading"
            self._error = ""
            started = time.time()
            try:
                loaded = resolved_loader()
                if isinstance(loaded, dict):
                    pipe = loaded.get("pipeline")
                    model_id = str(loaded.get("model_id") or "")
                    device = str(loaded.get("device") or "")
                    dtype = str(loaded.get("dtype") or "")
                    offload = str(loaded.get("offload") or "")
                else:
                    pipe = loaded
                    model_id = getattr(loaded, "name_or_path", "") or norm
                    device = ""
                    dtype = ""
                    offload = ""

                if pipe is None:
                    raise ModelLoadError(f"Loader for '{norm}' returned no pipeline.")

                self._pipeline = pipe
                self._active_kind = norm
                self._model_id = model_id
                self._device = device
                self._dtype = dtype
                self._offload = offload
                self._status = "ready"
                self._error = ""
                self._load_seconds = round(time.time() - started, 2)

                snap_after = get_memory_snapshot()
                self._last_vram_log = {
                    "event": "load",
                    "kind": norm,
                    "model_id": model_id,
                    "before": snap_before,
                    "after": snap_after,
                    "load_seconds": self._load_seconds,
                    "timestamp": int(time.time()),
                }
                logger.info(
                    "[ModelManager] Loaded %s (%s) in %.2fs | VRAM alloc %.1fMB -> %.1fMB | VRAM free %.2fGB",
                    norm,
                    model_id,
                    self._load_seconds,
                    snap_before["vram_allocated_mb"],
                    snap_after["vram_allocated_mb"],
                    snap_after["vram_free_gb"],
                )
                return self._pipeline, self.get_status()
            except MemoryCheckError:
                raise
            except MemoryError as exc:
                self.unload_active(reason="cpu_memory_error")
                msg = f"Out of system RAM while loading {norm} model: {exc}"
                self._status = "error"
                self._error = msg
                raise ModelLoadError(msg) from exc
            except Exception as exc:
                self.unload_active(reason="load_error")
                err_name = type(exc).__name__
                if "OutOfMemoryError" in err_name or "out of memory" in str(exc).lower():
                    msg = f"GPU out of memory while loading {norm} model: {exc}"
                else:
                    msg = f"Failed to load {norm} model ({err_name}): {exc}"
                self._status = "error"
                self._error = msg
                raise ModelLoadError(msg) from exc

    def set_loaded_state(
        self,
        kind: str,
        pipeline: Any,
        model_id: str = "",
        device: str = "",
        dtype: str = "",
        offload: str = "",
        load_seconds: float = 0.0,
    ) -> None:
        """Record an already-loaded pipeline (e.g. from legacy model_loader.load_model)."""
        norm = self._normalize_kind(kind)
        with self._lock:
            if self._active_kind is not None and self._active_kind != norm:
                self.unload_active(reason=f"switch_to_{norm}")
            self._active_kind = norm
            self._pipeline = pipeline
            self._model_id = model_id
            self._device = device
            self._dtype = dtype
            self._offload = offload
            self._load_seconds = load_seconds
            self._status = "ready" if pipeline is not None else "idle"
            self._error = ""

    def set_error(self, message: str) -> None:
        """Record a load/preflight error and clear any partial pipeline safely."""
        with self._lock:
            if self._pipeline is not None or self._active_kind is not None:
                self.unload_active(reason="error_cleanup")
            self._status = "error"
            self._error = str(message)

    def get_active_pipeline(self, kind: str | None = None) -> Any:
        with self._lock:
            if kind is not None and self._active_kind != self._normalize_kind(kind):
                return None
            return self._pipeline

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "active_kind": self._active_kind,
                "model_id": self._model_id,
                "status": self._status,
                "error": self._error,
                "device": self._device,
                "dtype": self._dtype,
                "offload": self._offload,
                "load_seconds": self._load_seconds,
                "memory": get_memory_snapshot(),
                "last_vram_log": self._last_vram_log,
            }


model_manager = ModelManager()
