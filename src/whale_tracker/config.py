"""Central configuration loaded from environment variables / .env file."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

DB_PATH: str = os.getenv("DB_PATH", "data/whale_tracker.db")
CACHE_DIR: str = os.getenv("CACHE_DIR", "data/cache")

SEC_REQUEST_DELAY: float = float(os.getenv("SEC_REQUEST_DELAY", "0.2"))
SEC_USER_AGENT: str = os.getenv(
    "SEC_USER_AGENT", "WhaleTracker whale-tracker@example.com"
)

FINRA_API_BASE_URL: str = os.getenv("FINRA_API_BASE_URL", "https://api.finra.org")
FINRA_API_KEY: str = os.getenv("FINRA_API_KEY", "")

LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")

BATCH_SIZE: int = int(os.getenv("BATCH_SIZE", "1000"))


def get_db_path() -> Path:
    path = Path(DB_PATH)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def get_cache_dir() -> Path:
    path = Path(CACHE_DIR)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    path.mkdir(parents=True, exist_ok=True)
    return path
