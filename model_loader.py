"""Everything about the model in one place: download, load, device, LoRA, status, unload.
torch is imported only when needed, so the web app can start before the model is ready."""
import gc
import os
import threading
import time

import config

# Hugging Face downloads fail on some hosts (Kaggle) with the new Xet backend. Turn it off.
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

_lock = threading.Lock()
_img2img_cache = {"source_id": None, "pipe": None}
_state = {
    "pipe": None,
    "status": "idle",        # idle | loading | ready | error
    "message": "Not started",
    "error": "",
    "device": "",            # GPU or CPU
    "gpu_name": "",
    "vram_gb": 0.0,
    "dtype": "",
    "offload": "",
    "model": config.MODEL_PATH,
    "lora": False,
    "lora_path": "",
    "load_seconds": 0.0,
}
_PUBLIC_KEYS = ("status", "message", "error", "device", "gpu_name", "vram_gb", "dtype",
                "offload", "model", "lora", "lora_path", "load_seconds")


def get_state():
    return {k: _state[k] for k in _PUBLIC_KEYS}


def get_pipeline():
    return _state["pipe"]


def get_img2img_pipeline():
    """Build or return a shared-weights StableDiffusionXLImg2ImgPipeline from the loaded pipeline."""
    pipe = _state["pipe"]
    if pipe is None:
        return None

    if config.MOCK_MODEL:
        return _create_mock_img2img_pipeline()

    pipe_id = id(pipe)
    with _lock:
        if _img2img_cache["source_id"] == pipe_id and _img2img_cache["pipe"] is not None:
            return _img2img_cache["pipe"]

        from diffusers import StableDiffusionXLImg2ImgPipeline

        # Share all model components (UNet, VAE, text encoders, scheduler) without copying weights
        try:
            img2img_pipe = StableDiffusionXLImg2ImgPipeline.from_pipe(pipe)
        except Exception as exc:
            raise RuntimeError(
                f"Active pipeline ({type(pipe).__name__}) is not compatible with "
                "StableDiffusionXLImg2ImgPipeline.from_pipe(). "
                "Consider using an SDXL base pipeline, IP-Adapter for SDXL, or ControlNet."
            ) from exc

        _img2img_cache["source_id"] = pipe_id
        _img2img_cache["pipe"] = img2img_pipe
        return img2img_pipe


def _set(**kw):
    _state.update(kw)


# ---------- helpers ----------

def _resolve_dtype(torch, has_gpu):
    name = str(getattr(config, "DTYPE", "bfloat16")).lower()
    if name == "float16":
        return torch.float16, "float16"
    if name == "float32":
        return torch.float32, "float32"
    if name == "auto":
        if has_gpu and torch.cuda.is_bf16_supported():
            return torch.bfloat16, "bfloat16"
        if not has_gpu:
            return torch.float32, "float32"
        return torch.float16, "float16"
    if not has_gpu:
        return torch.float32, "float32"
    return torch.bfloat16, "bfloat16"


def _download_hf_repo(repo_id: str) -> str:
    """Return cached Hugging Face snapshot if available, otherwise download it."""
    from huggingface_hub import snapshot_download

    kwargs = {
        "repo_id": repo_id,
        "ignore_patterns": ["*.jpg", "*.png", "flux-2-klein*.safetensors"],  # skip files we don't need
        "max_workers": 2,
    }
    try:
        cached = snapshot_download(**kwargs, local_files_only=True)
        _set(message="Using cached pipeline components...")
        return cached
    except Exception:
        pass
    _set(message="Downloading pipeline components...")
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


def _place_on_device(pipe, torch):
    """Pick the best way to run on this hardware. Returns (device, offload mode)."""
    if not torch.cuda.is_available():
        return "CPU (slow)", "none"

    props = torch.cuda.get_device_properties(0)
    vram = props.total_memory / 1024**3
    _set(gpu_name=props.name, vram_gb=round(vram, 1))

    mode = str(getattr(config, "OFFLOAD", "auto")).lower()
    if mode == "auto":
        mode = "none" if vram >= 40 else "model" if vram >= 12 else "sequential"

    if mode == "none":
        pipe.to("cuda")                      # big GPU: fastest
    elif mode == "sequential":
        pipe.enable_sequential_cpu_offload() # small GPU: slowest, least memory
    else:
        pipe.enable_model_cpu_offload()      # 12-24 GB GPU (T4): good balance
    return "GPU", mode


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


def _create_mock_img2img_pipeline():
    """Return a lightweight Pillow img2img mock pipeline when MOCK_MODEL=1."""
    from types import SimpleNamespace
    from PIL import Image, ImageDraw, ImageEnhance

    def mock_img2img(prompt="", image=None, strength=0.55, **_kwargs):
        base = image.convert("RGB") if image is not None else Image.new("RGB", (512, 512), (24, 24, 24))
        w, h = base.size
        overlay = Image.new("RGB", (w, h), (18, 18, 18))
        draw = ImageDraw.Draw(overlay)
        margin = max(16, min(w, h) // 14)
        draw.rectangle([margin, margin, w - margin, h - margin], outline=(235, 235, 235), width=2)
        alpha = max(0.05, min(0.95, float(strength)))
        blended = Image.blend(base, overlay, alpha * 0.45)
        blended = ImageEnhance.Contrast(blended).enhance(1.0 + alpha * 0.25)
        bdraw = ImageDraw.Draw(blended)
        bdraw.text((margin + 12, margin + 12), (prompt or "Img2Img Preview")[:64], fill=(245, 245, 245))
        bdraw.text((margin + 12, h - margin - 24), f"{w}x{h} strength={alpha:.2f} (preview)", fill=(200, 200, 200))
        return SimpleNamespace(images=[blended])

    return mock_img2img


def load_model():
    """Download (if needed), load, place on the device and apply the LoRA. Runs once."""
    with _lock:
        if _state["status"] in ("loading", "ready"):
            return
        _set(status="loading", error="", message="Starting...")
    started = time.time()
    try:
        if config.MOCK_MODEL:
            _state["pipe"] = _create_mock_pipeline()
            _set(
                status="ready",
                message="Ready (Preview mode)",
                device="CPU (Preview)",
                dtype="mock",
                offload="none",
                load_seconds=round(time.time() - started, 2),
            )
            return

        import torch
        from diffusers import Flux2KleinPipeline, Flux2Transformer2DModel

        target = _get_model_folder()

        has_gpu = torch.cuda.is_available()
        dtype, dtype_name = _resolve_dtype(torch, has_gpu)
        _set(message="Loading the model into memory...", dtype=dtype_name)

        if os.path.isfile(target) and target.lower().endswith(".safetensors"):
            lower_name = os.path.basename(target).lower()
            if "sdxl" in lower_name or "sd_xl" in lower_name:
                from diffusers import StableDiffusionXLPipeline

                _set(message="Loading SDXL .safetensors checkpoint...", dtype=dtype_name)
                pipe = StableDiffusionXLPipeline.from_single_file(
                    target,
                    torch_dtype=dtype,
                    use_safetensors=True,
                )
                try:
                    pipe.enable_attention_slicing()
                except Exception:
                    pass
            else:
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

        device, offload = _place_on_device(pipe, torch)
        _set(device=device, offload=offload)

        for fn in (pipe.vae.enable_tiling, pipe.vae.enable_slicing):   # saves memory on big images
            try:
                fn()
            except Exception:
                pass

        _state["pipe"] = pipe
        if config.LORA_PATH:
            _set(message="Applying your LoRA...")
            apply_lora()

        _set(status="ready", message="Ready", load_seconds=round(time.time() - started, 1))
    except Exception as e:                      # the page shows this text
        _set(status="error", message="Failed", error=f"{type(e).__name__}: {e}")


def unload_model():
    """Free the GPU memory (for example before training or switching models)."""
    with _lock:
        _state["pipe"] = None
        _img2img_cache["source_id"] = None
        _img2img_cache["pipe"] = None
        _set(status="idle", message="Unloaded", lora=False, lora_path="", device="", offload="")
    gc.collect()
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def start_loading():
    threading.Thread(target=load_model, daemon=True).start()
