"""Scheduled refresh (Azure Container Apps Job): fetch the regulations, rebuild chunks if a source
changed, and embed only new or changed chunks.

    python -m copilot.refresh

Exit code 0 on success; prints a one-line JSON summary for the job logs.
"""
from __future__ import annotations

import json

from copilot.config import CHUNKS, EMBEDDINGS
from copilot.ingest.__main__ import run as ingest
from copilot.ingest.embed import run as embed


def main() -> None:
    changed = ingest(offline=False)
    stats = embed() if changed or not EMBEDDINGS.exists() else {"skipped": "no source changed"}
    print(json.dumps({"changed_sources": changed, "embeddings": stats, "chunks_file": str(CHUNKS)}))


if __name__ == "__main__":
    main()
