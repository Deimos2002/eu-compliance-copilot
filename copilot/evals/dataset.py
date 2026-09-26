"""Golden question set loading and a stable dev/test split (by question id hash)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from copilot.config import EVAL_DIR

DATASETS = {
    "draft": EVAL_DIR / "questions.draft.jsonl",  # our 36 broad FR/EN questions (not yet reviewed)
    "claimrag": EVAL_DIR / "claimrag_gdpr.jsonl",  # 146 expert-validated EN GDPR questions (ClaimRAG-LAW)
}
DEFAULT = DATASETS["draft"]
DEV_SHARE = 0.3  # iterate on dev only; score test once per pipeline version


def split_of(qid: str) -> str:
    bucket = int(hashlib.sha1(qid.encode()).hexdigest(), 16) % 100
    return "dev" if bucket < DEV_SHARE * 100 else "test"


def _path(name_or_path: str | Path) -> Path:
    return DATASETS[name_or_path] if name_or_path in DATASETS else Path(name_or_path)


def load(name: str | Path = "draft", split: str = "all") -> list[dict]:
    path = _path(name)
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    for r in rows:
        r["split"] = split_of(r["id"])
    return rows if split == "all" else [r for r in rows if r["split"] == split]


def dataset_hash(name: str | Path = "draft") -> str:
    return hashlib.sha256(_path(name).read_bytes()).hexdigest()[:16]
