"""Single place for every tunable. No other module reads os.environ directly."""

from __future__ import annotations

import os
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
ROOT_DIR = APP_DIR.parent
STATIC_DIR = ROOT_DIR / "static"

# --- Gemini -----------------------------------------------------------------
# The model is named here and nowhere else. Override without touching code:
#   gcloud run deploy ... --update-env-vars GEMINI_MODEL=<model-id>
# Current Flash model on the Gemini API as of this build; check the models page
# before you ship, model IDs are retired regularly.
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

# Tavily supplies government-site search results for the assistant. Keeping
# search separate avoids Gemini Search grounding's independent quota.
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "").strip()

# Default to the direct GET endpoint used by the official myScheme search page.
# A custom API Setu subscription can still override this endpoint below.
MYSCHEME_AUTOCOMPLETE_URL = os.getenv(
    "MYSCHEME_AUTOCOMPLETE_URL",
    "https://search.myscheme.gov.in/api/apisetu/search/schemes",
).strip() or "https://search.myscheme.gov.in/api/apisetu/search/schemes"
MYSCHEME_CLIENT_ID = os.getenv("MYSCHEME_CLIENT_ID", "").strip()
MYSCHEME_API_KEY = os.getenv("MYSCHEME_API_KEY", "").strip()

# --- Build stamp (shown in the page footer so a stale copy is obvious) ------
BUILD_VERSION = "1.1.0"
BUILD_STAMP = "2026-12-10"

# --- Limits -----------------------------------------------------------------
MAX_UPLOAD_BYTES = 8 * 1024 * 1024          # 8 MB
MAX_TEXT_CHARS = 8000
RATE_LIMIT_PER_MIN = 20                     # per client IP
RATE_WINDOW_S = 60
DAILY_CALL_CAP = int(os.getenv("SAATHI_DAILY_CAP", "2000"))
SESSION_TTL_S = 30 * 60
MAX_SESSIONS = 500
MAX_CLAIMS_FOR_CRITIC = 40
MAX_OUTPUT_TOKENS_EXTRACT = int(os.getenv("SAATHI_MAX_TOKENS_EXTRACT", "2048"))
MAX_OUTPUT_TOKENS_CRITIC = int(os.getenv("SAATHI_MAX_TOKENS_CRITIC", "1024"))
MAX_OUTPUT_TOKENS_READ2 = int(os.getenv("SAATHI_MAX_TOKENS_READ2", "1536"))

# --- Verification -----------------------------------------------------------
GROUNDING_THRESHOLD = 0.78                  # share of a quote's words found in the source
MIN_SOURCE_CHARS = 40                       # below this we refuse to guess

ALLOWED_MIME = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/heic",
    "audio/mpeg",
    "audio/mp4",
    "audio/wav",
    "audio/webm",
    "audio/ogg",
    "application/pdf",
}


def api_key() -> str:
    return os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""


def disabled() -> bool:
    """Emergency kill switch: pauses model calls without redeploying."""
    return os.getenv("SAATHI_DISABLED", "").strip().lower() in {"1", "true", "yes"}


def session_secret() -> str:
    """Secret for HMAC-signed stateless acknowledgement tokens."""
    return os.getenv("SAATHI_SESSION_SECRET", "")


def mock_mode() -> bool:
    """Use deterministic mock responses only when explicitly enabled for tests/demo."""
    forced = os.getenv("SAATHI_MOCK", "").strip().lower()
    return forced in {"1", "true", "yes"}
