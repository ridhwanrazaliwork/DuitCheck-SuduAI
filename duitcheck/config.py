"""Paths and environment for DuitCheck."""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

CACHE_DIR = ROOT / "data" / "cache"
LOG_DIR = ROOT / "data" / "logs"
KNOWLEDGE_DIR = ROOT / "knowledge"
DB_PATH = ROOT / "data" / "duitcheck.sqlite"

for _d in (CACHE_DIR, LOG_DIR):
    _d.mkdir(parents=True, exist_ok=True)

FRESH = os.environ.get("FRESH") == "1"


def get(name: str, default=None):
    return os.environ.get(name, default)


def require(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"{name} is not set. Fill it in {ROOT / '.env'}")
    return value
