import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
# Vercel Functions: no shared disk, no background threads, only /tmp is writable.
SERVERLESS = bool(os.getenv("VERCEL"))
DATA_DIR = Path(os.getenv("DATA_DIR", "/tmp/researchdesk" if SERVERLESS else BASE_DIR / "data"))
# Postgres (e.g. Neon) when set; otherwise SQLite files in DATA_DIR.
DATABASE_URL = (os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or "").strip()
STATIC_DIR = Path(os.getenv("STATIC_DIR", BASE_DIR / "static"))

# Any OpenAI-compatible chat endpoint works.
# With LLM_API_KEY set, defaults target Groq's free tier. Without a key, the app uses
# Pollinations' anonymous tier, which needs no signup but allows one reply per 45 seconds.
LLM_API_KEY = os.getenv("LLM_API_KEY", "").strip()
LLM_DISABLED = os.getenv("LLM_DISABLED", "").lower() in ("1", "true", "yes")
KEYLESS = not LLM_API_KEY
_default_base = "https://text.pollinations.ai/openai" if KEYLESS else "https://api.groq.com/openai/v1"
LLM_BASE_URL = os.getenv("LLM_BASE_URL", _default_base).rstrip("/")
# Stronger model for reasoning-heavy steps (thesis), cheaper one for classification.
LLM_MODEL = os.getenv("LLM_MODEL", "openai" if KEYLESS else "openai/gpt-oss-120b")
LLM_MODEL_FAST = os.getenv("LLM_MODEL_FAST", "openai" if KEYLESS else "openai/gpt-oss-20b")
# Tried in order after the main and fast models when those are busy or out of quota.
LLM_FALLBACK_MODELS = [m.strip() for m in os.getenv("LLM_FALLBACK_MODELS", "").split(",") if m.strip()]
# A slow call is treated as busy and passed to the next model, so keep this well under the function time limit.
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "25"))
# A different provider tried once every configured model has failed. Empty disables it.
LLM_BACKUP_BASE_URL = os.getenv("LLM_BACKUP_BASE_URL", "" if KEYLESS else "https://text.pollinations.ai/openai").rstrip("/")
LLM_BACKUP_MODEL = os.getenv("LLM_BACKUP_MODEL", "openai")
# Sent only when set; gpt-oss models spend fewer tokens thinking at "low".
LLM_REASONING_EFFORT = os.getenv("LLM_REASONING_EFFORT", "" if KEYLESS else "low").strip()
# Minimum gap between calls, and which agents may call the model, on rate-limited keyless tiers.
LLM_MIN_INTERVAL = float(os.getenv("LLM_MIN_INTERVAL", "46" if KEYLESS else "0"))
LLM_PURPOSES = set(filter(None, os.getenv("LLM_PURPOSES", "news,thesis" if KEYLESS else "financial,news,trend,risk,thesis").split(",")))

CORS_ORIGINS = [o for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if o]

# Technical-trend agent: calendar days of daily closes it reads, and the fewest valid closes it will analyse.
TREND_WINDOW_DAYS = int(os.getenv("TREND_WINDOW_DAYS", "182"))
TREND_MIN_POINTS = max(2, int(os.getenv("TREND_MIN_POINTS", "20")))

# How long fetched market data is reused before going back to the source.
DATA_CACHE_SECONDS = int(os.getenv("DATA_CACHE_SECONDS", str(6 * 3600)))

DATA_DIR.mkdir(parents=True, exist_ok=True)
