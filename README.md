# Image Studio (FLUX.2 Klein)

A small web app: type a description, get an image. There is no size setting. The size is chosen
automatically from the prompt (an exact size like 1024x512, a ratio like 16:9, or words like
vertical and wide). With no hint it makes a 1024 x 1024 image. The seed is random, and your
trained LoRA can be switched on with one setting.

## Folder

```
company_imagegen/
  app.py            web server (Flask)
  config.py         all settings (model, LoRA, steps, size limit)
  model_loader.py   loads the model once
  generator.py      makes the image, handles memory and retries
  sizing.py         auto size from the prompt
  templates/        index.html (the page)
  static/           style.css, app.js
  train/            train_lora.sh (LoRA training command)
  outputs/          generated images + history.jsonl
  requirements.txt
```

## Run

```
pip install -r requirements.txt
python app.py
```
Open http://localhost:5000. The first start downloads the model (about 12 GB for the fast
model), then loads it. The page shows "Model ready" when you can start.

## Needs a GPU

- **GPU with 15 GB or more (Kaggle T4, RunPod, a server):** about 1 minute per image or better.
- **CPU only:** it runs, but one image can take many minutes and needs 32 GB of RAM. Use it
  only for testing. For your team, run the app on a GPU server.

## Use your trained LoRA

```
# Linux / Mac
LORA_PATH=./my_lora python app.py
# Windows PowerShell
$env:LORA_PATH="C:\path\to\my_lora"; python app.py
```
Train the LoRA on the base model (see `train/train_lora.sh`), then run it on the fast model
(the default in `config.py`).

## Run on Kaggle

1. Upload this folder (or zip) as a Kaggle dataset, add it to a notebook, GPU on, Internet on.
2. `!pip install -q -r /kaggle/input/<dataset>/company_imagegen/requirements.txt`
3. Kaggle does not give a public link for Flask by default. Use a tunnel such as
   `pyngrok` or `cloudflared`, or call `generator.generate_image("your prompt")`
   directly from a notebook cell after `model_loader.load_model()`.

## Settings (config.py or environment variables)

| Setting | Meaning | Default |
| --- | --- | --- |
| MODEL_PATH | model id or local folder | black-forest-labs/FLUX.2-klein-4B |
| LORA_PATH | your LoRA folder or file | empty (no LoRA) |
| MAX_PIXELS | size limit for the GPU | 1048576 (1024x1024) |
| DTYPE | bfloat16 or float16 | bfloat16 (use float16 if images are black on a T4) |
| STEPS / GUIDANCE | speed vs detail | 4 / 1.0 (fast model) |

## Notes

- Out-of-memory: the app retries at a smaller size automatically. If it keeps failing,
  restart it, because a failed run can keep GPU memory locked.
- Check the license of the model and of your training images before commercial use.
