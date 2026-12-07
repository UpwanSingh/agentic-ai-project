import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR / "data"))
STATIC_DIR = Path(os.getenv("STATIC_DIR", BASE_DIR / "static"))

# Any OpenAI-compatible chat endpoint works. Defaults target Groq's free tier.
LLM_API_KEY = os.getenv("LLM_API_KEY", "").strip()
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
# Stronger model for reasoning-heavy steps (thesis), cheaper one for classification.
LLM_MODEL = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")
LLM_MODEL_FAST = os.getenv("LLM_MODEL_FAST", "openai/gpt-oss-20b")
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "45"))
# Sent only when set; gpt-oss models spend fewer tokens thinking at "low".
LLM_REASONING_EFFORT = os.getenv("LLM_REASONING_EFFORT", "low").strip()

CORS_ORIGINS = [o for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if o]

# How long fetched market data is reused before going back to the source.
DATA_CACHE_SECONDS = int(os.getenv("DATA_CACHE_SECONDS", str(6 * 3600)))

DATA_DIR.mkdir(parents=True, exist_ok=True)
