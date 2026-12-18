"""Multi-GPU / Single-GPU model manager with per-GPU locks, lazy loading, T4 dtype check, disk check, and safe cleanup."""
from __future__ import annotations

import ctypes
import gc
import logging
import os
from pathlib import Path
import shutil
import threading
import time
from typing import Any, Callable

import config

logger = logging.getLogger(__name__)


class ModelManagerError(RuntimeError):
    """Base error raised by ModelManager."""


class MemoryCheckError(ModelManagerError):
    """Raised when free disk, RAM, or GPU VRAM is below the minimum required to load a model."""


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


def get_disk_free_gb(path: Path | str | None = None) -> float:
    """Return free disk space in GB for cache/output storage."""
    target = Path(path or getattr(config, "HF_CACHE_DIR", config.OUTPUT_DIR))
    while not target.exists() and target.parent != target:
        target = target.parent
    try:
        usage = shutil.disk_usage(str(target))
        return round(usage.free / 1024**3, 2)
    except Exception:
        return 0.0


def get_cuda_device_count() -> int:
    try:
        import torch

        if torch.cuda.is_available():
            return int(torch.cuda.device_count())
    except Exception:
        pass
    return 0


def resolve_target_gpu_id(kind: str, cuda_count: int | None = None) -> int:
    """Assign GPU 0 to FLUX.2 Klein and GPU 1 to LTX-Video when >=2 GPUs are present; otherwise GPU 0."""
    norm = (kind or "image").strip().lower()
    count = get_cuda_device_count() if cuda_count is None else int(cuda_count)
    if count <= 1:
        return 0
    if norm == "video":
        vid_id = int(getattr(config, "VIDEO_GPU_ID", 1))
        img_id = int(getattr(config, "IMAGE_GPU_ID", 0))
        if vid_id == img_id:
            vid_id = 1 if img_id != 1 else 0
        return max(0, min(count - 1, vid_id))
    img_id = int(getattr(config, "IMAGE_GPU_ID", 0))
    return max(0, min(count - 1, img_id))


def select_torch_dtype(gpu_id: int = 0, dtype_pref: str = "auto"):
    """Select torch dtype safely for GPU hardware.

    Tesla T4 (Turing SM 7.5) lacks hardware BF16 Tensor Cores (emulated slowly in software),
    so 'auto' selects torch.float16 on SM < 8.0 GPUs and torch.bfloat16 on Ampere/Hopper (SM >= 8.0).
    """
    import torch

    if not torch.cuda.is_available():
        return torch.float32, "float32"

    pref = str(dtype_pref or "auto").strip().lower()
    if pref in ("fp16", "float16"):
        return torch.float16, "float16"
    if pref in ("bf16", "bfloat16"):
        major, _ = torch.cuda.get_device_capability(gpu_id)
        if major < 8:
            logger.warning(
                "[ModelManager] Requested bfloat16 on SM %d GPU cuda:%d (no fast BF16 Tensor Cores); "
                "using float16 instead.",
                major,
                gpu_id,
            )
            return torch.float16, "float16"
        return torch.bfloat16, "bfloat16"

    major, _ = torch.cuda.get_device_capability(gpu_id)
    if major >= 8 and hasattr(torch.cuda, "is_bf16_supported") and torch.cuda.is_bf16_supported():
        return torch.bfloat16, "bfloat16"
    return torch.float16, "float16"


def get_memory_snapshot(gpu_id: int = 0) -> dict[str, Any]:
    """Capture system RAM, disk free, and per-GPU CUDA VRAM metrics safely."""
    ram_total_gb, ram_avail_gb = _get_ram_gb()
    snap: dict[str, Any] = {
        "ram_total_gb": ram_total_gb,
        "ram_avail_gb": ram_avail_gb,
        "disk_free_gb": get_disk_free_gb(),
        "cuda_available": False,
        "cuda_count": 0,
        "gpu_id": int(gpu_id),
        "gpu_name": "",
        "compute_capability": "",
        "vram_total_gb": 0.0,
        "vram_free_gb": 0.0,
        "vram_allocated_mb": 0.0,
        "vram_reserved_mb": 0.0,
        "vram_peak_mb": 0.0,
    }
    try:
        import torch

        if torch.cuda.is_available():
            count = int(torch.cuda.device_count())
            idx = max(0, min(count - 1, int(gpu_id)))
            snap["cuda_available"] = True
            snap["cuda_count"] = count
            snap["gpu_id"] = idx
            props = torch.cuda.get_device_properties(idx)
            snap["gpu_name"] = getattr(props, "name", "")
            snap["compute_capability"] = f"{props.major}.{props.minor}"
            snap["vram_total_gb"] = round(props.total_memory / 1024**3, 2)
            try:
                free_bytes, total_bytes = torch.cuda.mem_get_info(idx)
                snap["vram_free_gb"] = round(free_bytes / 1024**3, 2)
                if total_bytes:
                    snap["vram_total_gb"] = round(total_bytes / 1024**3, 2)
            except Exception:
                allocated_gb = torch.cuda.memory_allocated(idx) / 1024**3
                snap["vram_free_gb"] = round(max(0.0, snap["vram_total_gb"] - allocated_gb), 2)
            snap["vram_allocated_mb"] = round(torch.cuda.memory_allocated(idx) / 1024**2, 2)
            snap["vram_reserved_mb"] = round(torch.cuda.memory_reserved(idx) / 1024**2, 2)
            snap["vram_peak_mb"] = round(torch.cuda.max_memory_allocated(idx) / 1024**2, 2)
    except Exception:
        pass
    return snap


def _release_gpu_and_cpu_memory(gpu_id: int | None = None) -> None:
    """Force Python GC and release cached CUDA allocations cleanly."""
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            if gpu_id is not None and 0 <= int(gpu_id) < torch.cuda.device_count():
                with torch.cuda.device(int(gpu_id)):
                    torch.cuda.empty_cache()
                    if hasattr(torch.cuda, "ipc_collect"):
                        torch.cuda.ipc_collect()
            else:
                torch.cuda.empty_cache()
                if hasattr(torch.cuda, "ipc_collect"):
                    torch.cuda.ipc_collect()
    except Exception:
        pass


def _call_snapshot(gpu_id: int = 0) -> dict[str, Any]:
    """Call get_memory_snapshot accepting legacy 0-arg test monkeypatches cleanly."""
    try:
        return get_memory_snapshot(gpu_id)
    except TypeError:
        return get_memory_snapshot()


def _call_release(gpu_id: int | None = None) -> None:
    """Call _release_gpu_and_cpu_memory accepting legacy 0-arg test monkeypatches cleanly."""
    try:
        _release_gpu_and_cpu_memory(gpu_id)
    except TypeError:
        _release_gpu_and_cpu_memory()


class _GpuSlot:
    """State container holding at most one loaded model pipeline on a single GPU slot."""

    def __init__(self, gpu_id: int) -> None:
        self.gpu_id = gpu_id
        self.lock = threading.RLock()
        self.active_kind: str | None = None
        self.pipeline: Any = None
        self.model_id: str = ""
        self.status: str = "idle"
        self.error: str = ""
        self.device: str = ""
        self.dtype: str = ""
        self.offload: str = ""
        self.load_seconds: float = 0.0
        self.last_vram_log: dict[str, Any] = {}


class ModelManager:
    """Manages lazy loading, per-GPU locks, and at-most-one-model-per-GPU residency."""

    def __init__(self) -> None:
        self._meta_lock = threading.RLock()
        self._slots: dict[int, _GpuSlot] = {}
        self._loaders: dict[str, Callable[[], Any]] = {}
        self._unload_hooks: list[Callable[[], None]] = []

    def _get_slot(self, gpu_id: int = 0) -> _GpuSlot:
        with self._meta_lock:
            idx = max(0, int(gpu_id))
            if idx not in self._slots:
                self._slots[idx] = _GpuSlot(idx)
            return self._slots[idx]

    @staticmethod
    def _normalize_kind(kind: str) -> str:
        norm = (kind or "").strip().lower()
        if norm not in ("image", "video"):
            raise ValueError(f"Unsupported model kind: {kind!r}. Expected 'image' or 'video'.")
        return norm

    def register_loader(self, kind: str, loader_fn: Callable[[], Any]) -> None:
        norm = self._normalize_kind(kind)
        with self._meta_lock:
            self._loaders[norm] = loader_fn

    def register_unload_hook(self, hook: Callable[[], None]) -> None:
        with self._meta_lock:
            if hook not in self._unload_hooks:
                self._unload_hooks.append(hook)

    def resolve_slot_for_kind(self, kind: str, gpu_id: int | None = None) -> int:
        if gpu_id is not None:
            return max(0, int(gpu_id))
        snap = _call_snapshot(0)
        cuda_count = int(snap.get("cuda_count") or (1 if snap.get("cuda_available") else 0))
        return resolve_target_gpu_id(kind, cuda_count=cuda_count)

    def check_memory_requirements(
        self,
        kind: str,
        min_ram_gb: float | None = None,
        min_vram_gb: float | None = None,
        snapshot: dict[str, Any] | None = None,
        gpu_id: int | None = None,
    ) -> tuple[bool, str, dict[str, Any]]:
        norm = self._normalize_kind(kind)
        resolved_gpu = self.resolve_slot_for_kind(norm, gpu_id=gpu_id)
        snap = snapshot if snapshot is not None else _call_snapshot(resolved_gpu)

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
                    f"Insufficient free GPU VRAM for {norm} model on cuda:{resolved_gpu}: need {req_vram:.1f} GB free, "
                    f"only {avail_vram:.2f} GB available on {snap.get('gpu_name') or 'GPU'}."
                )
                return False, msg, snap

        return True, "", snap

    def check_disk_before_download(self, required_gb: float | None = None, path: Path | None = None) -> tuple[bool, str, float]:
        min_gb = float(getattr(config, "MIN_FREE_DISK_GB", 10.0) if required_gb is None else required_gb)
        free_gb = get_disk_free_gb(path)
        if config.MOCK_MODEL or free_gb <= 0:
            return True, "", free_gb
        if free_gb < min_gb:
            return (
                False,
                f"Insufficient free disk space ({free_gb:.2f} GB free, need >= {min_gb:.1f} GB) for model weights.",
                free_gb,
            )
        return True, "", free_gb

    def _unload_slot(self, slot: _GpuSlot, reason: str = "") -> dict[str, Any]:
        with slot.lock:
            before = _call_snapshot(slot.gpu_id)
            prev_kind = slot.active_kind
            prev_model = slot.model_id

            pipe = slot.pipeline
            slot.pipeline = None
            del pipe

            if prev_kind == "image":
                with self._meta_lock:
                    hooks = list(self._unload_hooks)
                for hook in hooks:
                    try:
                        hook()
                    except Exception:
                        pass

            slot.active_kind = None
            slot.model_id = ""
            slot.device = ""
            slot.dtype = ""
            slot.offload = ""
            slot.status = "idle"
            slot.error = ""
            slot.load_seconds = 0.0

            _call_release(slot.gpu_id)
            after = _call_snapshot(slot.gpu_id)
            entry = {
                "event": "unload",
                "gpu_id": slot.gpu_id,
                "previous_kind": prev_kind,
                "previous_model": prev_model,
                "reason": reason or "manual",
                "before": before,
                "after": after,
                "timestamp": int(time.time()),
            }
            slot.last_vram_log = entry
            logger.info(
                "[ModelManager cuda:%d] Unloaded %s (%s) reason=%s | VRAM alloc %.1fMB -> %.1fMB",
                slot.gpu_id,
                prev_kind or "none",
                prev_model or "-",
                entry["reason"],
                before.get("vram_allocated_mb", 0.0),
                after.get("vram_allocated_mb", 0.0),
            )
            return entry

    def unload_active(self, reason: str = "", gpu_id: int | None = None, kind: str | None = None) -> dict[str, Any]:
        """Unload matching slot(s), run GC, and flush CUDA cache."""
        with self._meta_lock:
            slots = list(self._slots.values())
        last_entry: dict[str, Any] = {}
        for slot in slots:
            if gpu_id is not None and slot.gpu_id != int(gpu_id):
                continue
            if kind is not None and slot.active_kind != self._normalize_kind(kind):
                continue
            last_entry = self._unload_slot(slot, reason=reason)
        if not last_entry:
            _call_release(gpu_id)
        return last_entry

    def ensure_loaded(
        self,
        kind: str,
        loader_fn: Callable[[], Any] | None = None,
        min_ram_gb: float | None = None,
        min_vram_gb: float | None = None,
        gpu_id: int | None = None,
    ) -> tuple[Any, dict[str, Any]]:
        """Lazily load model onto its assigned GPU, keeping at most one heavy model on that GPU."""
        norm = self._normalize_kind(kind)
        target_gpu = self.resolve_slot_for_kind(norm, gpu_id=gpu_id)
        slot = self._get_slot(target_gpu)

        with slot.lock:
            if slot.active_kind == norm and slot.pipeline is not None and slot.status == "ready":
                return slot.pipeline, self.get_status(kind=norm)

            resolved_loader = loader_fn or self._loaders.get(norm)
            if resolved_loader is None:
                raise ModelLoadError(f"No model loader registered for '{norm}'.")

            if slot.pipeline is not None or (slot.active_kind is not None and slot.active_kind != norm):
                self._unload_slot(slot, reason=f"switch_to_{norm}")

            ok, mem_msg, snap_before = self.check_memory_requirements(
                norm,
                min_ram_gb=min_ram_gb,
                min_vram_gb=min_vram_gb,
                gpu_id=target_gpu,
            )
            if not ok:
                slot.status = "error"
                slot.error = mem_msg
                raise MemoryCheckError(mem_msg)

            slot.status = "loading"
            slot.error = ""
            started = time.time()
            try:
                loaded = resolved_loader()
                if isinstance(loaded, dict):
                    pipe = loaded.get("pipeline")
                    model_id = str(loaded.get("model_id") or "")
                    device = str(loaded.get("device") or f"cuda:{target_gpu}")
                    dtype = str(loaded.get("dtype") or "")
                    offload = str(loaded.get("offload") or "")
                else:
                    pipe = loaded
                    model_id = getattr(loaded, "name_or_path", "") or norm
                    device = f"cuda:{target_gpu}"
                    dtype = ""
                    offload = ""

                if pipe is None:
                    raise ModelLoadError(f"Loader for '{norm}' returned no pipeline.")

                slot.pipeline = pipe
                slot.active_kind = norm
                slot.model_id = model_id
                slot.device = device
                slot.dtype = dtype
                slot.offload = offload
                slot.status = "ready"
                slot.error = ""
                slot.load_seconds = round(time.time() - started, 2)

                snap_after = _call_snapshot(target_gpu)
                slot.last_vram_log = {
                    "event": "load",
                    "gpu_id": target_gpu,
                    "kind": norm,
                    "model_id": model_id,
                    "before": snap_before,
                    "after": snap_after,
                    "load_seconds": slot.load_seconds,
                    "timestamp": int(time.time()),
                }
                logger.info(
                    "[ModelManager cuda:%d] Loaded %s (%s, %s, offload=%s) in %.2fs | VRAM alloc %.1fMB -> %.1fMB",
                    target_gpu,
                    norm,
                    model_id,
                    dtype or "default",
                    offload or "none",
                    slot.load_seconds,
                    snap_before.get("vram_allocated_mb", 0.0),
                    snap_after.get("vram_allocated_mb", 0.0),
                )
                return slot.pipeline, self.get_status(kind=norm)
            except MemoryCheckError:
                raise
            except MemoryError as exc:
                self._unload_slot(slot, reason="cpu_memory_error")
                msg = f"Out of system RAM while loading {norm} model: {exc}"
                slot.status = "error"
                slot.error = msg
                raise ModelLoadError(msg) from exc
            except Exception as exc:
                self._unload_slot(slot, reason="load_error")
                err_name = type(exc).__name__
                if "OutOfMemoryError" in err_name or "out of memory" in str(exc).lower():
                    msg = f"GPU out of memory while loading {norm} model on cuda:{target_gpu}: {exc}"
                else:
                    msg = f"Failed to load {norm} model ({err_name}): {exc}"
                slot.status = "error"
                slot.error = msg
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
        gpu_id: int | None = None,
    ) -> None:
        norm = self._normalize_kind(kind)
        target_gpu = self.resolve_slot_for_kind(norm, gpu_id=gpu_id)
        slot = self._get_slot(target_gpu)
        with slot.lock:
            if slot.active_kind is not None and slot.active_kind != norm:
                self._unload_slot(slot, reason=f"switch_to_{norm}")
            slot.active_kind = norm
            slot.pipeline = pipeline
            slot.model_id = model_id
            slot.device = device or f"cuda:{target_gpu}"
            slot.dtype = dtype
            slot.offload = offload
            slot.load_seconds = load_seconds
            slot.status = "ready" if pipeline is not None else "idle"
            slot.error = ""

    def set_error(self, message: str, gpu_id: int = 0) -> None:
        slot = self._get_slot(gpu_id)
        with slot.lock:
            if slot.pipeline is not None or slot.active_kind is not None:
                self._unload_slot(slot, reason="error_cleanup")
            slot.status = "error"
            slot.error = str(message)

    def get_active_pipeline(self, kind: str | None = None) -> Any:
        with self._meta_lock:
            slots = list(self._slots.values())
        if kind is not None:
            norm = self._normalize_kind(kind)
            for slot in slots:
                if slot.active_kind == norm and slot.pipeline is not None:
                    return slot.pipeline
            return None
        for slot in slots:
            if slot.pipeline is not None:
                return slot.pipeline
        return None

    def get_status(self, kind: str | None = None) -> dict[str, Any]:
        with self._meta_lock:
            slots = sorted(self._slots.values(), key=lambda s: s.gpu_id)

        picked: _GpuSlot | None = None
        if kind is not None:
            norm = self._normalize_kind(kind)
            for s in slots:
                if s.active_kind == norm:
                    picked = s
                    break
        if picked is None:
            for s in slots:
                if s.pipeline is not None or s.status == "error":
                    picked = s
                    break
        if picked is None and slots:
            picked = slots[0]

        gpus = []
        for s in slots:
            mem = _call_snapshot(s.gpu_id)
            gpus.append({
                "gpu_id": s.gpu_id,
                "active_kind": s.active_kind,
                "model_id": s.model_id,
                "status": s.status,
                "dtype": s.dtype,
                "offload": s.offload,
                "memory": mem,
            })

        snap = _call_snapshot(picked.gpu_id if picked else 0)
        return {
            "active_kind": picked.active_kind if picked else None,
            "gpu_id": picked.gpu_id if picked else 0,
            "model_id": picked.model_id if picked else "",
            "status": picked.status if picked else "idle",
            "error": picked.error if picked else "",
            "device": picked.device if picked else "",
            "dtype": picked.dtype if picked else "",
            "offload": picked.offload if picked else "",
            "load_seconds": picked.load_seconds if picked else 0.0,
            "memory": snap,
            "last_vram_log": picked.last_vram_log if picked else {},
            "gpus": gpus,
        }


model_manager = ModelManager()
