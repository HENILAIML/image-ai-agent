"""Shared device, dtype, and VRAM policy helper used by image generation, SmolVLM, and OCR."""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def get_vram_gb() -> float:
    """Return total CUDA VRAM in GB on device 0, or 0.0 when running on CPU."""
    try:
        import torch

        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            return round(props.total_memory / (1024 ** 3), 2)
    except Exception as exc:
        logger.debug("Could not query CUDA VRAM: %s", exc)
    return 0.0


def get_vram_policy(vram_gb: float | None = None) -> str:
    """Decide model residency policy from detected VRAM.

    - <= 8 GB (or CPU 0 GB): load/unload auxiliary models in turn to avoid OOM.
    - 8-12 GB: keep primary generation model loaded, load/unload SmolVLM & OCR per job.
    - >= 12 GB: models may coexist in memory.
    """
    gb = get_vram_gb() if vram_gb is None else float(vram_gb)
    if gb <= 0.0 or gb <= 8.0:
        return "sequential_unload"
    if gb < 12.0:
        return "unload_aux"
    return "coexist"


def get_device_and_dtype(prefer_bfloat16: bool = True):
    """Return (device_str, torch_dtype, dtype_name) without ever hardcoding 'cuda'."""
    import torch

    if torch.cuda.is_available():
        if prefer_bfloat16 and hasattr(torch.cuda, "is_bf16_supported") and torch.cuda.is_bf16_supported():
            return "cuda", torch.bfloat16, "bfloat16"
        return "cuda", torch.float16, "float16"
    return "cpu", torch.float32, "float32"


def get_cuda_memory_allocated_mb() -> float:
    """Return current allocated CUDA memory in MB, or 0.0 on CPU."""
    try:
        import torch

        if torch.cuda.is_available():
            return round(torch.cuda.memory_allocated(0) / (1024 ** 2), 2)
    except Exception:
        pass
    return 0.0
