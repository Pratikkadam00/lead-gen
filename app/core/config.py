from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - handled by requirements in normal use
    load_dotenv = None


PROJECT_ROOT = Path(__file__).resolve().parents[2]
APP_DIR = PROJECT_ROOT / "app"
DATA_DIR = PROJECT_ROOT / "data"
EXPORTS_DIR = PROJECT_ROOT / "exports"
LOGS_DIR = PROJECT_ROOT / "logs"
ENV_PATH = PROJECT_ROOT / ".env"


def load_project_env(*, override: bool = False) -> bool:
    if not load_dotenv:
        return False
    return bool(load_dotenv(ENV_PATH, override=override))


ENV_LOADED = load_project_env(override=False)


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)).strip())
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)).strip())
    except ValueError:
        return default


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


DATABASE_PATH = PROJECT_ROOT / os.getenv("DATABASE_PATH", "data/sales_agent.db")
REQUEST_TIMEOUT_SECONDS = _env_int("REQUEST_TIMEOUT_SECONDS", 15)
RATE_LIMIT_SECONDS = _env_float("RATE_LIMIT_SECONDS", 3.0)
USER_AGENT = os.getenv(
    "USER_AGENT",
    "SalesResearchAgentLocal/1.0 (+local-human-reviewed; respects robots.txt)",
)
ENABLE_PLAYWRIGHT = _env_bool("ENABLE_PLAYWRIGHT", False)
MAX_ROWS_PER_IMPORT = _env_int("MAX_ROWS_PER_IMPORT", 500)
DEFAULT_CITY = os.getenv("DEFAULT_CITY", "").strip()
BACKEND_URL = os.getenv("BACKEND_URL", "http://127.0.0.1:8000").strip()
BRAVE_SEARCH_API_KEY = os.getenv("BRAVE_SEARCH_API_KEY", "").strip()
BRAVE_SEARCH_ENABLED = _env_bool("BRAVE_SEARCH_ENABLED", False)
BRAVE_SEARCH_ENDPOINT = os.getenv(
    "BRAVE_SEARCH_ENDPOINT",
    "https://api.search.brave.com/res/v1/web/search",
).strip()
BRAVE_SEARCH_MONTHLY_BUDGET_USD = _env_float("BRAVE_SEARCH_MONTHLY_BUDGET_USD", 25.0)
BRAVE_SEARCH_COST_PER_REQUEST = _env_float("BRAVE_SEARCH_COST_PER_REQUEST", 0.005)
BRAVE_SEARCH_MONTHLY_REQUEST_LIMIT = _env_int("BRAVE_SEARCH_MONTHLY_REQUEST_LIMIT", 5000)
BRAVE_SEARCH_MONTHLY_SOFT_LIMIT = _env_int("BRAVE_SEARCH_MONTHLY_SOFT_LIMIT", 4000)
BRAVE_SEARCH_MONTHLY_HARD_STOP = _env_int("BRAVE_SEARCH_MONTHLY_HARD_STOP", 5000)
BRAVE_SEARCH_MAX_REQUESTS_PER_RUN = _env_int("BRAVE_SEARCH_MAX_REQUESTS_PER_RUN", 50)
BRAVE_SEARCH_MAX_REQUESTS_PER_DAY = _env_int("BRAVE_SEARCH_MAX_REQUESTS_PER_DAY", 100)
BRAVE_SEARCH_MAX_REQUESTS_PER_TASK = _env_int("BRAVE_SEARCH_MAX_REQUESTS_PER_TASK", 1)
BRAVE_SEARCH_MAX_REQUESTS_PER_LEAD = _env_int("BRAVE_SEARCH_MAX_REQUESTS_PER_LEAD", 2)
BRAVE_SEARCH_DELAY_SECONDS = _env_float("BRAVE_SEARCH_DELAY_SECONDS", 1.2)
BRAVE_SEARCH_TIMEOUT_SECONDS = _env_float("BRAVE_SEARCH_TIMEOUT_SECONDS", 20.0)
BRAVE_SEARCH_RESULTS_PER_QUERY = _env_int("BRAVE_SEARCH_RESULTS_PER_QUERY", 10)
BRAVE_SEARCH_COUNTRY = os.getenv("BRAVE_SEARCH_COUNTRY", "").strip()
BRAVE_SEARCH_LANGUAGE = os.getenv("BRAVE_SEARCH_LANGUAGE", "en").strip() or "en"
BRAVE_SEARCH_SAFESEARCH = os.getenv("BRAVE_SEARCH_SAFESEARCH", "moderate").strip() or "moderate"
GOOGLE_CSE_API_KEY = os.getenv("GOOGLE_CSE_API_KEY", "").strip()
GOOGLE_CSE_ENGINE_ID = os.getenv("GOOGLE_CSE_ENGINE_ID", "").strip()
GOOGLE_CSE_ENABLED = _env_bool("GOOGLE_CSE_ENABLED", False)
GOOGLE_CSE_ENDPOINT = os.getenv("GOOGLE_CSE_ENDPOINT", "https://www.googleapis.com/customsearch/v1").strip()
GOOGLE_CSE_MAX_REQUESTS_PER_RUN = _env_int("GOOGLE_CSE_MAX_REQUESTS_PER_RUN", 25)
GOOGLE_CSE_MAX_REQUESTS_PER_DAY = _env_int("GOOGLE_CSE_MAX_REQUESTS_PER_DAY", 50)
GOOGLE_CSE_MAX_REQUESTS_PER_TASK = _env_int("GOOGLE_CSE_MAX_REQUESTS_PER_TASK", 1)
GOOGLE_CSE_DELAY_SECONDS = _env_float("GOOGLE_CSE_DELAY_SECONDS", 1.2)
GOOGLE_CSE_TIMEOUT_SECONDS = _env_float("GOOGLE_CSE_TIMEOUT_SECONDS", 20.0)
GOOGLE_CSE_RESULTS_PER_QUERY = _env_int("GOOGLE_CSE_RESULTS_PER_QUERY", 10)
GOOGLE_CSE_LANGUAGE = os.getenv("GOOGLE_CSE_LANGUAGE", "lang_en").strip() or "lang_en"
GOOGLE_CSE_SAFE = os.getenv("GOOGLE_CSE_SAFE", "active").strip() or "active"
GOOGLE_CSE_COST_PER_REQUEST = _env_float("GOOGLE_CSE_COST_PER_REQUEST", 0.005)
BING_SEARCH_API_KEY = os.getenv("BING_SEARCH_API_KEY", "").strip()
ENABLE_PUBLIC_SEARCH_FALLBACK = _env_bool("ENABLE_PUBLIC_SEARCH_FALLBACK", True)
STRICT_TARGET_MATCH = _env_bool("STRICT_TARGET_MATCH", False)
REGISTRY_VERIFICATION_ENABLED = _env_bool("REGISTRY_VERIFICATION_ENABLED", False)
EMAIL_VERIFICATION_ENABLED = _env_bool("EMAIL_VERIFICATION_ENABLED", True)
EMAIL_VERIFICATION_TIMEOUT_SECONDS = _env_int("EMAIL_VERIFICATION_TIMEOUT_SECONDS", 10)
EMAIL_VERIFICATION_MAX_CONCURRENT = _env_int("EMAIL_VERIFICATION_MAX_CONCURRENT", 5)


def ensure_directories() -> None:
    for path in (DATA_DIR, EXPORTS_DIR, LOGS_DIR):
        path.mkdir(parents=True, exist_ok=True)


ensure_directories()
