"""Everything about the model in one place: hardware/RAM check, download, load, LoRA, status."""
import ctypes
import gc
import os
import threading
import time

import config
from services.model_manager import get_memory_snapshot, model_manager, select_torch_dtype

# Hugging Face downloads fail on some hosts (Kaggle) with the new Xet backend. Turn it off.
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

_lock = threading.Lock()
_state = {
    "pipe": None,
    "status": "idle",        # idle | loading | ready | error
    "message": "Not started",
    "error": "",
    "device": "",            # GPU or CPU
    "gpu_name": "",
    "vram_gb": 0.0,
    "total_ram_gb": 0.0,
    "avail_ram_gb": 0.0,
    "can_run_flux": True,
    "preflight_error": "",
    "mock_mode": config.MOCK_MODEL,
    "dtype": "",
    "offload": "",
    "model": config.MODEL_PATH,
    "lora": False,
    "lora_path": "",
    "load_seconds": 0.0,
}
_PUBLIC_KEYS = (
    "status", "message", "error", "device", "gpu_name", "vram_gb",
    "total_ram_gb", "avail_ram_gb", "can_run_flux", "preflight_error", "mock_mode",
    "dtype", "offload", "model", "lora", "lora_path", "load_seconds",
)


def get_system_memory_gb() -> tuple[float, float]:
    """Return (total_ram_gb, available_ram_gb) cross-platform."""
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
            m = _MEM()
            m.dwLength = ctypes.sizeof(m)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return round(m.ullTotalPhys / 1024**3, 2), round(m.ullAvailPhys / 1024**3, 2)
        except Exception:
            return 0.0, 0.0
    try:
        info = {}
        with open("/proc/meminfo", encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 2:
                    info[parts[0].rstrip(":")] = int(parts[1])
        total = round(info.get("MemTotal", 0) / 1024**2, 2)
        avail = round(info.get("MemAvailable", info.get("MemFree", 0)) / 1024**2, 2)
        return total, avail
    except Exception:
        return 0.0, 0.0


def check_preflight() -> tuple[bool, str]:
    """Check whether this PC has enough RAM/VRAM to load and run FLUX.2."""
    total_gb, avail_gb = get_system_memory_gb()
    has_gpu = False
    vram_gb = 0.0
    if not config.MOCK_MODEL:
        try:
            import torch
            has_gpu = torch.cuda.is_available()
            if has_gpu:
                vram_gb = round(torch.cuda.get_device_properties(0).total_memory / 1024**3, 1)
        except Exception:
            has_gpu = False

    _set(
        total_ram_gb=total_gb,
        avail_ram_gb=avail_gb,
        vram_gb=vram_gb,
        mock_mode=config.MOCK_MODEL,
    )

    if config.MOCK_MODEL:
        _set(can_run_flux=True, preflight_error="")
        return True, ""

    if not has_gpu:
        if total_gb > 0 and total_gb < config.MIN_CPU_RAM_GB:
            msg = (
                f"Your PC is out of RAM memory for FLUX.2 ({total_gb} GB total / {avail_gb} GB free, CPU-only). "
                f"FLUX.2 requires at least 15 GB GPU VRAM or {int(config.MIN_CPU_RAM_GB)}+ GB RAM. "
                "Set MOCK_MODEL=1 for UI testing or deploy on a GPU server."
            )
            _set(can_run_flux=False, preflight_error=msg)
            return False, msg
        if avail_gb > 0 and avail_gb < config.MIN_FREE_RAM_GB:
            msg = (
                f"Your PC is out of free RAM memory ({avail_gb} GB available, need >= {config.MIN_FREE_RAM_GB} GB free on CPU). "
                "Close other apps or run with MOCK_MODEL=1 / a GPU server."
            )
            _set(can_run_flux=False, preflight_error=msg)
            return False, msg

    _set(can_run_flux=True, preflight_error="")
    return True, ""


def get_state():
    # Refresh lightweight memory readout on status checks when not in mock error loop
    total_gb, avail_gb = get_system_memory_gb()
    if total_gb > 0:
        _state["total_ram_gb"] = total_gb
        _state["avail_ram_gb"] = avail_gb
    _state["mock_mode"] = config.MOCK_MODEL
    return {k: _state[k] for k in _PUBLIC_KEYS}


def get_pipeline():
    return _state["pipe"]


def _set(**kw):
    _state.update(kw)


# ---------- helpers ----------

def _resolve_dtype(torch, has_gpu, gpu_id: int = 0):
    if not has_gpu:
        return torch.float32, "float32"
    return select_torch_dtype(gpu_id=gpu_id, dtype_pref=str(getattr(config, "DTYPE", "auto")))


def _download_hf_repo(repo_id: str) -> str:
    """Return cached Hugging Face snapshot if available, otherwise download only needed pipeline files."""
    from huggingface_hub import snapshot_download

    ok_disk, disk_msg, _ = model_manager.check_disk_before_download()
    if not ok_disk:
        raise RuntimeError(disk_msg)

    kwargs = {
        "repo_id": repo_id,
        "allow_patterns": [
            "model_index.json",
            "*.json",
            "scheduler/*",
            "tokenizer/*",
            "text_encoder/*",
            "transformer/*.safetensors",
            "transformer/*.json",
            "vae/*.safetensors",
            "vae/*.json",
        ],
        "ignore_patterns": ["*.jpg", "*.png", "flux-2-klein*.safetensors"],
        "max_workers": 2,
    }
    hf_token = (getattr(config, "HF_TOKEN", "") or "").strip()
    if hf_token:
        kwargs["token"] = hf_token

    try:
        cached = snapshot_download(**kwargs, local_files_only=True)
        _set(message="Using cached pipeline components...")
        return cached
    except Exception:
        pass
    _set(message="Downloading FLUX.2 Klein pipeline components...")
    return snapshot_download(**kwargs)


def _get_model_folder():
    """Resolve local folder, single .safetensors file, or Hugging Face repo."""
    path = config.resolve_model_path()
    _set(model=path)
    if os.path.isdir(path):
        _set(message="Using the local model folder")
        return path
    if os.path.isfile(path) and path.lower().endswith(".safetensors"):
        _set(message="Using local .safetensors model file")
        return path
    return _download_hf_repo(path)


def _place_on_device(pipe, torch, gpu_id: int = 0):
    """Place FLUX.2 Klein strictly on its assigned GPU (cuda:0 on Kaggle 2x T4)."""
    if not torch.cuda.is_available():
        return "CPU (slow)", "none"

    idx = max(0, min(torch.cuda.device_count() - 1, int(gpu_id)))
    props = torch.cuda.get_device_properties(idx)
    vram = props.total_memory / 1024**3
    _set(gpu_name=props.name, vram_gb=round(vram, 1))

    mode = str(getattr(config, "OFFLOAD", "auto")).lower()
    if mode == "auto":
        # T4 (~14.5 GB) needs model CPU offload so FLUX 4B + Qwen text encoder + VAE never OOM
        mode = "none" if vram >= 40 else "model" if vram >= 12 else "sequential"

    if mode == "none":
        pipe.to(f"cuda:{idx}")
    elif mode == "sequential":
        pipe.enable_sequential_cpu_offload(gpu_id=idx)
    else:
        pipe.enable_model_cpu_offload(gpu_id=idx)
    return f"cuda:{idx}", mode


# ---------- LoRA ----------

def apply_lora(path=None, weight_name=None, scale=None):
    """Load a LoRA on the running model. Pass nothing to use the values from config.py."""
    pipe = _state["pipe"]
    if pipe is None:
        raise RuntimeError("Load the model first.")
    path = path or config.LORA_PATH
    if not path:
        raise ValueError("No LoRA path given.")
    weight_name = weight_name or config.LORA_WEIGHT_NAME
    scale = config.LORA_SCALE if scale is None else scale

    if _state["lora"]:
        remove_lora()
    kwargs = {"adapter_name": "company"}
    if os.path.isdir(path):
        kwargs["weight_name"] = weight_name
    pipe.load_lora_weights(path, **kwargs)
    try:
        pipe.set_adapters(["company"], adapter_weights=[scale])
    except Exception:
        pass
    _set(lora=True, lora_path=path)


def remove_lora():
    pipe = _state["pipe"]
    if pipe is not None and _state["lora"]:
        try:
            pipe.unload_lora_weights()
        except Exception:
            pass
    _set(lora=False, lora_path="")


# ---------- load / unload ----------

def _create_mock_pipeline():
    """Return a lightweight monochrome Pillow pipeline when MOCK_MODEL=1."""
    from types import SimpleNamespace
    from PIL import Image, ImageDraw

    def mock_pipe(prompt="", width=1024, height=1024, **_kwargs):
        img = Image.new("RGB", (width, height), (14, 14, 14))
        draw = ImageDraw.Draw(img)
        step = max(32, min(width, height) // 16)
        for i in range(0, max(width, height), step):
            shade = 24 + (i * 15) % 36
            draw.line([(i, 0), (0, i)], fill=(shade, shade, shade), width=1)
        margin = max(24, min(width, height) // 12)
        draw.rectangle([margin, margin, width - margin, height - margin], outline=(220, 220, 220), width=2)
        cx, cy = width // 2, height // 2
        r = max(32, min(width, height) // 6)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 255, 255), width=2)
        label = (prompt or "Preview")[:64]
        draw.text((margin + 16, margin + 16), label, fill=(245, 245, 245))
        draw.text((margin + 16, height - margin - 28), f"{width} x {height} (preview)", fill=(160, 160, 160))
        return SimpleNamespace(images=[img])

    return mock_pipe


def load_model():
    """Pre-flight check, download/resolve, load, place on device and apply LoRA."""
    with _lock:
        if _state["status"] in ("loading", "ready"):
            return
        _set(status="loading", error="", message="Checking system resources...")
    started = time.time()
    try:
        img_gpu = model_manager.resolve_slot_for_kind("image")
        vid_gpu = model_manager.resolve_slot_for_kind("video")
        if img_gpu == vid_gpu and model_manager.get_active_pipeline("video") is not None:
            model_manager.unload_active(reason="switch_to_image", gpu_id=img_gpu)

        if config.MOCK_MODEL:
            check_preflight()
            mock_pipe = _create_mock_pipeline()
            _state["pipe"] = mock_pipe
            load_sec = round(time.time() - started, 2)
            _set(
                status="ready",
                message="Ready (Preview mode)",
                device="CPU (Preview)",
                dtype="mock",
                offload="none",
                load_seconds=load_sec,
            )
            model_manager.set_loaded_state(
                "image",
                mock_pipe,
                model_id="mock-flux",
                device="CPU (Preview)",
                dtype="mock",
                offload="none",
                load_seconds=load_sec,
                gpu_id=img_gpu,
            )
            return

        ok, preflight_msg = check_preflight()
        if not ok:
            model_manager.set_error(preflight_msg, gpu_id=img_gpu)
            _set(
                status="error",
                message="Insufficient RAM",
                error=preflight_msg,
                device="CPU (Insufficient RAM)",
            )
            return

        import torch
        from diffusers import Flux2KleinPipeline, Flux2Transformer2DModel

        target = _get_model_folder()

        has_gpu = torch.cuda.is_available()
        dtype, dtype_name = _resolve_dtype(torch, has_gpu, gpu_id=img_gpu)
        _set(message=f"Loading FLUX.2 Klein ({dtype_name}) on cuda:{img_gpu}...", dtype=dtype_name)

        if os.path.isfile(target) and target.lower().endswith(".safetensors"):
            base_folder = _download_hf_repo(config.BASE_MODEL_REPO)
            _set(message="Loading .safetensors transformer weights...", dtype=dtype_name)
            transformer = Flux2Transformer2DModel.from_single_file(
                target,
                config=base_folder,
                subfolder="transformer",
                dtype=dtype,
            )
            pipe = Flux2KleinPipeline.from_pretrained(
                base_folder,
                transformer=transformer,
                dtype=dtype,
            )
        else:
            pipe = Flux2KleinPipeline.from_pretrained(target, dtype=dtype)

        device, offload = _place_on_device(pipe, torch, gpu_id=img_gpu)
        _set(device=device, offload=offload)

        for fn in (pipe.vae.enable_tiling, pipe.vae.enable_slicing):
            try:
                fn()
            except Exception:
                pass

        _state["pipe"] = pipe
        if config.LORA_PATH:
            _set(message="Applying your LoRA...")
            apply_lora()

        load_sec = round(time.time() - started, 1)
        _set(status="ready", message="Ready", load_seconds=load_sec)
        model_manager.set_loaded_state(
            "image",
            _state["pipe"],
            model_id=str(_state.get("model") or config.MODEL_PATH),
            device=str(_state.get("device") or ""),
            dtype=str(_state.get("dtype") or ""),
            offload=str(_state.get("offload") or ""),
            load_seconds=load_sec,
            gpu_id=img_gpu,
        )
    except MemoryError as e:
        msg = "Your PC ran out of RAM memory while loading FLUX.2. Close apps or enable swap/offload."
        model_manager.set_error(msg, gpu_id=model_manager.resolve_slot_for_kind("image"))
        _set(
            status="error",
            message="Out of RAM",
            error=msg,
            preflight_error=str(e),
        )
    except Exception as e:
        msg = f"{type(e).__name__}: {e}"
        model_manager.set_error(msg, gpu_id=model_manager.resolve_slot_for_kind("image"))
        _set(status="error", message="Failed", error=msg)


def _clear_flux_state():
    """Reset FLUX state without re-entering model_manager.unload_active."""
    with _lock:
        _state["pipe"] = None
        _set(status="idle", message="Unloaded", error="", preflight_error="", lora=False, lora_path="", device="", offload="")


model_manager.register_unload_hook(_clear_flux_state)


def unload_model():
    """Free GPU/CPU model memory."""
    _clear_flux_state()
    if model_manager.get_active_pipeline("image") is not None or model_manager.get_status().get("active_kind") == "image":
        model_manager.unload_active(reason="model_loader.unload_model")
    else:
        gc.collect()
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass


def start_loading():
    threading.Thread(target=load_model, daemon=True).start()
