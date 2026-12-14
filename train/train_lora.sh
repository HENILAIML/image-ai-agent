#!/usr/bin/env bash
# Train a LoRA on the BASE model (run on a GPU machine such as Kaggle, not on a CPU PC).
# 1) Put your images in DATA_DIR (one folder of images).
# 2) Set the trigger phrase in PROMPT.
# 3) Run:  bash train/train_lora.sh
# Note: this script gives ONE prompt for all images. Per-image captions need a dataset
#       with a caption column; check  --help  of the training script for the exact flags.
set -e

MODEL="black-forest-labs/FLUX.2-klein-base-4B"
DATA_DIR="./my_dataset"
PROMPT="mycompanystyle, a person cleaning a balcony"
OUT_DIR="./my_lora"

[ -d diffusers ] || git clone https://github.com/huggingface/diffusers
pip install -q -U ./diffusers transformers accelerate peft bitsandbytes

accelerate launch --num_processes=1 diffusers/examples/dreambooth/train_dreambooth_lora_flux2_klein.py \
  --pretrained_model_name_or_path="$MODEL" \
  --instance_data_dir="$DATA_DIR" \
  --instance_prompt="$PROMPT" \
  --output_dir="$OUT_DIR" \
  --mixed_precision=fp16 \
  --resolution=512 \
  --train_batch_size=1 \
  --gradient_accumulation_steps=4 \
  --gradient_checkpointing \
  --cache_latents \
  --offload \
  --rank=16 \
  --learning_rate=1e-4 \
  --lr_scheduler=constant \
  --lr_warmup_steps=0 \
  --max_train_steps=1500 \
  --checkpointing_steps=500 \
  --seed=0

echo "Done. Your LoRA: $OUT_DIR/pytorch_lora_weights.safetensors"
echo "Use it:  LORA_PATH=$OUT_DIR python app.py"
