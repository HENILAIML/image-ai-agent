"""Kaggle GPU hardware check + real FLUX.2 Klein GPU smoke tests (no mock models).

Usage on Kaggle:
    MOCK_MODEL=0 python scripts/kaggle_smoke_test.py
    python scripts/kaggle_smoke_test.py --check-only
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PIL import Image
import torch

import config
from services import image_service
from services.model_manager import (
    get_disk_free_gb,
    get_memory_snapshot,
    model_manager,
    select_torch_dtype,
)


def print_environment_report() -> bool:
    import diffusers
    import transformers

    print("=== Environment & GPU Report ===")
    print(f"Python / PyTorch : {sys.version.split()[0]} / {torch.__version__}")
    print(f"Diffusers / Trans: {diffusers.__version__} / {transformers.__version__}")
    print(f"HF Cache Dir     : {config.HF_CACHE_DIR}")
    print(f"Output Dir       : {config.OUTPUT_DIR}")
    print(f"Free Disk Space  : {get_disk_free_gb():.2f} GB")
    print(f"HF_TOKEN set     : {bool(config.HF_TOKEN)}")

    if not torch.cuda.is_available():
        print("CUDA Available   : False (cannot run real GPU smoke tests here)")
        return False

    count = torch.cuda.device_count()
    print(f"CUDA Devices     : {count}")
    for i in range(count):
        props = torch.cuda.get_device_properties(i)
        snap = get_memory_snapshot(i)
        _, dtype_name = select_torch_dtype(i, "auto")
        print(
            f"  GPU {i} ({props.name}, SM {props.major}.{props.minor}): "
            f"{snap['vram_free_gb']:.2f}/{snap['vram_total_gb']:.2f} GB free | auto dtype={dtype_name}"
        )
    print(f"Assigned GPU     : FLUX.2-klein-4B -> cuda:{model_manager.resolve_slot_for_kind('image')}")
    return True


def run_real_smoke_tests() -> None:
    if config.MOCK_MODEL:
        raise RuntimeError("MOCK_MODEL=1 is enabled. Unset it or set MOCK_MODEL=0 for real smoke tests.")
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU not available.")

    print("\n--- [1/2] FLUX.2 Klein 512x512 Text-to-Image (GPU 0) ---")
    t0 = time.time()
    t2i = image_service.generate_text_to_image(
        prompt="A sleek silver sports car parked on wet Tokyo asphalt at night, neon reflections",
        username="kaggle_smoke",
        width=512,
        height=512,
        steps=4,
        guidance=1.0,
        seed=101,
    )
    print(
        f"T2I Saved: {t2i['file']} ({t2i['width']}x{t2i['height']}) | "
        f"time={time.time() - t0:.2f}s | gpu=cuda:{t2i['gpu_id']} | dtype={t2i['dtype']} | peak_vram={t2i['peak_vram_mb']} MB"
    )

    print("\n--- [2/2] FLUX.2 Klein 512x512 Image-to-Image (GPU 0) ---")
    t1 = time.time()
    src_img = Image.open(config.OUTPUT_DIR / t2i["file"]).convert("RGB")
    i2i = image_service.generate_image_to_image(
        prompt="Same silver sports car during golden hour sunset in warm autumn lighting",
        reference_image=src_img,
        username="kaggle_smoke",
        width=512,
        height=512,
        steps=4,
        guidance=1.0,
        seed=202,
    )
    print(
        f"I2I Saved: {i2i['file']} ({i2i['width']}x{i2i['height']}) | "
        f"time={time.time() - t1:.2f}s | gpu=cuda:{i2i['gpu_id']} | peak_vram={i2i['peak_vram_mb']} MB"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Kaggle 2x T4 preflight and real GPU smoke test.")
    parser.add_argument("--check-only", action="store_true", help="Inspect GPUs/disk/versions without loading models.")
    args = parser.parse_args()

    has_cuda = print_environment_report()
    if args.check_only:
        return 0
    if not has_cuda:
        print("Skipping inference: no CUDA GPU available.")
        return 1
    run_real_smoke_tests()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
