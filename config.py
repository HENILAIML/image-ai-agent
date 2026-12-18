"""All settings in one place. Change values here, in .env, or via environment variables."""
import os
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

# Load project-local .env safely (without walking up to user home .env)
_local_env = BASE_DIR / ".env"
if _local_env.is_file():
    load_dotenv(_local_env, override=False)

# Kaggle / cloud cache & output path detection (saves finite Kaggle container root disk)
IS_KAGGLE = Path("/kaggle/working").is_dir()
HF_TOKEN = (os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_HUB_TOKEN") or "").strip()

HF_CACHE_DIR = Path(
    os.environ.get("HF_HOME")
    or os.environ.get("HF_CACHE_DIR")
    or ("/kaggle/working/hf_cache" if IS_KAGGLE else (BASE_DIR / "hf_cache"))
)
if IS_KAGGLE or os.environ.get("HF_HOME"):
    HF_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HOME", str(HF_CACHE_DIR))
    os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(HF_CACHE_DIR / "hub"))

# Local models folder inside the project (drop downloaded models here)
MODELS_DIR = Path(
    os.environ.get("MODELS_DIR")
    or ("/kaggle/working/models" if IS_KAGGLE else (BASE_DIR / "models"))
)
MODELS_DIR.mkdir(parents=True, exist_ok=True)

# Base HF repo used for shared pipeline components (VAE, text encoder, tokenizer, scheduler)
BASE_MODEL_REPO = os.environ.get("BASE_MODEL_REPO", "black-forest-labs/FLUX.2-klein-4B")


def resolve_model_path() -> str:
    """Return explicit MODEL_PATH, a local model folder/safetensors file, or default HF repo id."""
    explicit = (os.environ.get("MODEL_PATH") or "").strip()
    if explicit:
        return explicit
    if (MODELS_DIR / "model_index.json").is_file():
        return str(MODELS_DIR)
    for child in sorted(MODELS_DIR.iterdir()):
        if child.is_dir() and (child / "model_index.json").is_file():
            return str(child)
    for sf in sorted(MODELS_DIR.glob("*.safetensors")):
        if sf.is_file():
            return str(sf)
    for sf in sorted(BASE_DIR.glob("flux-2-klein*.safetensors")):
        if sf.is_file():
            return str(sf)
    return BASE_MODEL_REPO


# Model: a Hugging Face id (downloads automatically) or a local folder/file path.
MODEL_PATH = resolve_model_path()

# Optional: your trained LoRA (folder or .safetensors file). Leave empty for no LoRA.
LORA_PATH = os.environ.get("LORA_PATH", "")
LORA_WEIGHT_NAME = os.environ.get("LORA_WEIGHT_NAME", "pytorch_lora_weights.safetensors")
LORA_SCALE = float(os.environ.get("LORA_SCALE", "1.0"))

# Steps / guidance: the fast model uses 4 steps and guidance 1.0, the base model 40 and 4.0
_is_base = "base" in MODEL_PATH.lower()
STEPS = int(os.environ.get("STEPS", 40 if _is_base else 4))
GUIDANCE = float(os.environ.get("GUIDANCE", 4.0 if _is_base else 1.0))

# Maximum pixels & dimension/step limits per image. 1024*1024 is safe for 12GB-15GB GPUs.
MAX_PIXELS = int(os.environ.get("MAX_PIXELS", 1024 * 1024))
IMAGE_MAX_WIDTH = int(os.environ.get("IMAGE_MAX_WIDTH", "1344"))
IMAGE_MAX_HEIGHT = int(os.environ.get("IMAGE_MAX_HEIGHT", "1344"))
IMAGE_MAX_STEPS = int(os.environ.get("IMAGE_MAX_STEPS", "50"))
DEFAULT_SIZE = (1024, 1024)   # used when the prompt gives no size hint

# "bfloat16", "float16" or "auto".
# Tesla T4 (SM 7.5 Turing) lacks hardware BF16 Tensor Cores (emulated/slow); "auto" selects float16 on T4.
DTYPE = os.environ.get("DTYPE", "auto")

# How to fit the model on the GPU: "auto" picks by GPU memory, or force "none", "model", "sequential"
OFFLOAD = os.environ.get("OFFLOAD", "auto")

# Dual-GPU pinout for Kaggle 2x T4: GPU 0 -> FLUX.2 Klein, GPU 1 -> LTX-Video 2B distilled.
# Note: Keeping both GPUs visible (not overriding CUDA_VISIBLE_DEVICES to a single ID) lets one Flask
# server assign cuda:0 and cuda:1 explicitly; for separate worker OS processes, set CUDA_VISIBLE_DEVICES before importing torch.
IMAGE_GPU_ID = int(os.environ.get("IMAGE_GPU_ID", "0"))
VIDEO_GPU_ID = int(os.environ.get("VIDEO_GPU_ID", "1"))
MIN_FREE_DISK_GB = float(os.environ.get("MIN_FREE_DISK_GB", "10.0"))

HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "5000"))

OUTPUT_DIR = Path(
    os.environ.get("OUTPUT_DIR")
    or ("/kaggle/working/outputs" if IS_KAGGLE else (BASE_DIR / "outputs"))
)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# App data, database & authentication settings
PROMPT_LIMIT = int(os.environ.get("PROMPT_LIMIT", "20"))

# MongoDB Atlas (active automatically once MONGODB_URI has a real password or MONGODB_PASSWORD is set)
MONGODB_URI = os.environ.get("MONGODB_URI", "")
MONGODB_PASSWORD = os.environ.get("MONGODB_PASSWORD", "")
MONGODB_DB_NAME = os.environ.get("MONGODB_DB_NAME", "multimind")


def resolve_mongodb_uri() -> str:
    """Return a usable MongoDB URI when configured with a real password, else empty string."""
    uri = (os.environ.get("MONGODB_URI", MONGODB_URI) or "").strip()
    pwd = (os.environ.get("MONGODB_PASSWORD", MONGODB_PASSWORD) or "").strip()
    if not uri:
        return ""
    if "YOUR_PASSWORD" in uri:
        if not pwd:
            return ""
        return uri.replace("YOUR_PASSWORD", quote_plus(pwd))
    if pwd and "://" in uri and "@" in uri:
        scheme, rest = uri.split("://", 1)
        creds, host_part = rest.split("@", 1)
        if ":" in creds:
            user, _old_pwd = creds.split(":", 1)
            return f"{scheme}://{user}:{quote_plus(pwd)}@{host_part}"
    return uri


# SQL fallback (SQLite locally; set DATABASE_URL for AWS RDS PostgreSQL/MySQL)
DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{(OUTPUT_DIR / 'studio.db').as_posix()}")
USERS_FILE = Path(os.environ.get("USERS_FILE", OUTPUT_DIR / "users.json"))
PROMPTS_FILE = Path(os.environ.get("PROMPTS_FILE", OUTPUT_DIR / "prompts.json"))
SECRET_KEY_FILE = Path(os.environ.get("SECRET_KEY_FILE", OUTPUT_DIR / ".secret_key"))

# Google OAuth 2.0 (set GOOGLE_CLIENT_ID & GOOGLE_CLIENT_SECRET for Google login)
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "")
GOOGLE_REDIRECT_URI = os.environ.get("GOOGLE_REDIRECT_URI", "")
SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "0").lower() in ("1", "true", "yes")

# Optional lightweight mock mode for UI testing without loading the 12 GB model ("1" to enable)
MOCK_MODEL = os.environ.get("MOCK_MODEL", "0").lower() in ("1", "true", "yes")

# Vision model used to convert reference images into descriptive prompts (set "none" to use pixel analysis only)
CAPTION_MODEL = os.environ.get("CAPTION_MODEL", "Salesforce/blip-image-captioning-base")
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "15"))

# Admin & standard user accounts seeded from .env
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
USER_USERNAME = os.environ.get("USER_USERNAME", "user1")
USER_PASSWORD = os.environ.get("USER_PASSWORD", "")

# Hardware memory thresholds for GPU/RAM pre-flight checks (when MOCK_MODEL=0)
MIN_CPU_RAM_GB = float(os.environ.get("MIN_CPU_RAM_GB", "16.0"))
MIN_FREE_RAM_GB = float(os.environ.get("MIN_FREE_RAM_GB", "3.5"))
MIN_FREE_VRAM_IMAGE_GB = float(os.environ.get("MIN_FREE_VRAM_IMAGE_GB", "3.0"))
MIN_FREE_VRAM_VIDEO_GB = float(os.environ.get("MIN_FREE_VRAM_VIDEO_GB", "4.0"))
MAX_JOB_HISTORY = int(os.environ.get("MAX_JOB_HISTORY", "50"))

# Real AI Video generation (Lightricks/LTX-Video 2B Distilled checkpoint ONLY via diffusers, or optional ComfyUI)
VIDEO_BACKEND = (os.environ.get("VIDEO_BACKEND", "diffusers") or "diffusers").strip().lower()
COMFYUI_URL = (os.environ.get("COMFYUI_URL", "") or "").strip()
VIDEO_MODEL_REPO = (os.environ.get("VIDEO_MODEL_REPO", "Lightricks/LTX-Video") or "Lightricks/LTX-Video").strip()
VIDEO_CHECKPOINT_FILE = (os.environ.get("VIDEO_CHECKPOINT_FILE", "ltxv-2b-0.9.8-distilled.safetensors") or "ltxv-2b-0.9.8-distilled.safetensors").strip()
VIDEO_MODEL_PATH = (os.environ.get("VIDEO_MODEL_PATH", "") or "").strip()
VIDEO_DTYPE = os.environ.get("VIDEO_DTYPE", "auto")
VIDEO_OFFLOAD = os.environ.get("VIDEO_OFFLOAD", "auto")
VIDEO_FP8_CAST = os.environ.get("VIDEO_FP8_CAST", "0").lower() in ("1", "true", "yes")
VIDEO_WIDTH = int(os.environ.get("VIDEO_WIDTH", "512"))
VIDEO_HEIGHT = int(os.environ.get("VIDEO_HEIGHT", "320"))
MAX_VIDEO_WIDTH = int(os.environ.get("MAX_VIDEO_WIDTH", "768"))
MAX_VIDEO_HEIGHT = int(os.environ.get("MAX_VIDEO_HEIGHT", "512"))
VIDEO_FPS = int(os.environ.get("VIDEO_FPS", "24"))
VIDEO_DEFAULT_DURATION = float(os.environ.get("VIDEO_DEFAULT_DURATION", "2.0"))
MIN_VIDEO_FRAMES = 9
DEFAULT_VIDEO_FRAMES = int(os.environ.get("DEFAULT_VIDEO_FRAMES", "49"))
MAX_VIDEO_FRAMES = int(os.environ.get("MAX_VIDEO_FRAMES", "97"))
VIDEO_STEPS = int(os.environ.get("VIDEO_STEPS", "8"))
MAX_VIDEO_STEPS = int(os.environ.get("MAX_VIDEO_STEPS", "20"))
VIDEO_GUIDANCE = float(os.environ.get("VIDEO_GUIDANCE", "1.0"))
MAX_VIDEO_SECONDS = min(10.0, max(1.0, float(os.environ.get("MAX_VIDEO_SECONDS", "10.0"))))
MIN_VIDEO_SECONDS = 1.0
VIDEO_FRAMES = DEFAULT_VIDEO_FRAMES

# HR support contact shown when a model is not working or users need help
HR_SUPPORT_CONTACT = (os.environ.get("HR_SUPPORT_CONTACT") or "HR").strip() or "HR"
HR_SUPPORT_EMAIL = (os.environ.get("HR_SUPPORT_EMAIL") or "").strip()


def get_hr_notice() -> str:
    """Return consistent HR escalation message for model or studio issues."""
    if HR_SUPPORT_EMAIL:
        return f"If any model is not working or you face a problem, please reach out to {HR_SUPPORT_CONTACT} ({HR_SUPPORT_EMAIL})."
    return f"If any model is not working or you face a problem, please reach out to {HR_SUPPORT_CONTACT}."

# Reference image upload, SmolVLM analysis, prompt enhancement & reference generation settings
MAX_REF_UPLOAD_MB = int(os.environ.get("MAX_REF_UPLOAD_MB", "5"))
MAX_REF_IMAGE_DIM = int(os.environ.get("MAX_REF_IMAGE_DIM", "4096"))
MAX_IMAGE_PIXELS = int(os.environ.get("MAX_IMAGE_PIXELS", str(32_000_000)))
ALLOWED_REF_EXTENSIONS = ("jpg", "jpeg", "png", "webp")
_DEFAULT_REF_UPLOAD_DIR = OUTPUT_DIR / "uploads" / "reference"
REF_UPLOAD_DIR = Path(os.environ.get("REF_UPLOAD_DIR", _DEFAULT_REF_UPLOAD_DIR))
REF_UPLOAD_TTL_SECONDS = int(os.environ.get("REF_UPLOAD_TTL_SECONDS", str(24 * 3600)))


def get_ref_upload_dir() -> Path:
    """Return reference upload directory, respecting dynamic OUTPUT_DIR or REF_UPLOAD_DIR overrides."""
    env_dir = (os.environ.get("REF_UPLOAD_DIR") or "").strip()
    if env_dir:
        return Path(env_dir)
    if REF_UPLOAD_DIR != _DEFAULT_REF_UPLOAD_DIR:
        return REF_UPLOAD_DIR
    return OUTPUT_DIR / "uploads" / "reference"

SMOLVLM_MODEL_ID = os.environ.get("SMOLVLM_MODEL_ID", "HuggingFaceTB/SmolVLM-500M-Instruct")
SMOLVLM_MAX_IMAGE_SIDE = int(os.environ.get("SMOLVLM_MAX_IMAGE_SIDE", "512"))
SMOLVLM_MAX_IMAGE_SIDE_GPU = int(os.environ.get("SMOLVLM_MAX_IMAGE_SIDE_GPU", "1024"))
SMOLVLM_MAX_NEW_TOKENS = int(os.environ.get("SMOLVLM_MAX_NEW_TOKENS", "260"))
SMOLVLM_TIMEOUT_SECONDS = int(os.environ.get("SMOLVLM_TIMEOUT_SECONDS", "120"))
SMOLVLM_UNLOAD_AFTER_USE = os.environ.get("SMOLVLM_UNLOAD_AFTER_USE", "auto").strip().lower()
SMOLVLM_OFFLINE_ONLY = os.environ.get("SMOLVLM_OFFLINE_ONLY", "0").lower() in ("1", "true", "yes")

ENHANCED_PROMPT_MAX_WORDS = int(os.environ.get("ENHANCED_PROMPT_MAX_WORDS", "65"))
DEFAULT_REF_STRENGTH = float(os.environ.get("DEFAULT_REF_STRENGTH", "0.55"))
DEFAULT_CPU_IMG_SIZE = int(os.environ.get("DEFAULT_CPU_IMG_SIZE", "512"))

# Admin vs Members Dashboard & Local RAG Knowledge Assistant settings
ADMIN_USERNAME = (os.environ.get("ADMIN_USERNAME") or "admin").strip()
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD") or ""
ADMIN_DASHBOARD_PATH = (os.environ.get("ADMIN_DASHBOARD_PATH") or "/admin").strip() or "/admin"
MEMBER_DASHBOARD_PATH = (os.environ.get("MEMBER_DASHBOARD_PATH") or "/member").strip() or "/member"
RAG_ADMIN_USERS = {
    u.strip().lower()
    for u in (os.environ.get("RAG_ADMIN_USERS") or ADMIN_USERNAME).split(",")
    if u.strip()
}

MAX_RAG_UPLOAD_MB = int(os.environ.get("MAX_RAG_UPLOAD_MB", "20"))
MAX_RAG_PAGES = int(os.environ.get("MAX_RAG_PAGES", "100"))
MAX_RAG_CHUNKS_PER_DOC = int(os.environ.get("MAX_RAG_CHUNKS_PER_DOC", "800"))
MAX_RAG_DOCX_UNCOMPRESSED_MB = int(os.environ.get("MAX_RAG_DOCX_UNCOMPRESSED_MB", "50"))
ALLOWED_RAG_EXTENSIONS = (".pdf", ".docx", ".txt", ".md")
RAG_EMBEDDING_MODEL = (os.environ.get("RAG_EMBEDDING_MODEL") or "sentence-transformers/all-MiniLM-L6-v2").strip()
RAG_LLM_MODEL = (os.environ.get("RAG_LLM_MODEL") or "").strip()
RAG_CHUNK_TOKENS = int(os.environ.get("RAG_CHUNK_TOKENS", "200"))
RAG_CHUNK_OVERLAP_TOKENS = int(os.environ.get("RAG_CHUNK_OVERLAP_TOKENS", "40"))
RAG_TOP_K = int(os.environ.get("RAG_TOP_K", "5"))
RAG_SIMILARITY_THRESHOLD = float(os.environ.get("RAG_SIMILARITY_THRESHOLD", "0.28"))
RAG_MAX_CONTEXT_TOKENS = int(os.environ.get("RAG_MAX_CONTEXT_TOKENS", "1400"))
RAG_MAX_QUESTION_CHARS = int(os.environ.get("RAG_MAX_QUESTION_CHARS", "1000"))
RAG_CHAT_RATE_LIMIT = int(os.environ.get("RAG_CHAT_RATE_LIMIT", "30"))


def get_rag_upload_dir() -> Path:
    """Return private RAG document upload directory inside OUTPUT_DIR."""
    return OUTPUT_DIR / "uploads" / "rag"


def get_rag_index_dir() -> Path:
    """Return private FAISS index directory inside OUTPUT_DIR."""
    return OUTPUT_DIR / "rag_index"
