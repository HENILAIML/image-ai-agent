Place your downloaded diffusion model folder inside this directory, for example:
  models/FLUX.2-klein-4B/model_index.json

Or set the MODEL_PATH environment variable to any custom folder path:
  $env:MODEL_PATH="D:\my_models\FLUX.2-klein-4B"; python app.py

When MODEL_PATH is not explicitly set, the app automatically checks:
1. models/model_index.json
2. Any subfolder inside models/ containing model_index.json
3. Hugging Face cache / repo ID: black-forest-labs/FLUX.2-klein-4B
