"""Paths and environment settings. API keys are read from the environment and never logged."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# In the container, data lives on a mounted Azure Files share shared by the API and the ingestion job.
DATA = Path(os.environ.get("COPILOT_DATA_DIR") or ROOT / "data")
RAW = DATA / "raw"
LAKE = DATA / "lake"
CHUNKS = LAKE / "chunks.parquet"
EMBEDDINGS = LAKE / "embeddings.parquet"
# SQLite caches stay on local disk (never on the SMB share: SQLite locking is unsafe there).
CACHE = Path(os.environ.get("COPILOT_CACHE_DIR") or ROOT / ".cache")
EVAL_DIR = ROOT / "eval"
RESULTS = ROOT / "results"


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """Minimal .env loader: KEY=VALUE lines; existing environment variables win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if value and key not in os.environ:
            os.environ[key] = value
