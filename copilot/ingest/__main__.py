"""Ingestion job: fetch sources, detect changes against the manifest, rebuild the chunk layer.

    python -m copilot.ingest            # fetch everything, re-parse
    python -m copilot.ingest --offline  # re-parse the cached raw files only

Run by the scheduled Azure Container Apps Job through ``python -m copilot.refresh``.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from collections import Counter

import httpx

from copilot.config import CHUNKS, RAW
from copilot.ingest import eurlex
from copilot.lakehouse import write_chunks

MANIFEST = RAW / "manifest.json"


def run(offline: bool = False) -> list[str]:
    """Fetch (unless offline), parse and write the chunk layer. Returns the changed source keys."""
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    (RAW / "eurlex").mkdir(parents=True, exist_ok=True)
    rows, changed = [], []

    with httpx.Client(headers={"User-Agent": "compliance-copilot/0.1"}) as client:
        for doc in eurlex.DOCS:
            for lang in eurlex.LANGS:
                key = f"eurlex/{doc}_{lang.upper()}.html"
                path = RAW / key
                if offline:
                    data, url = path.read_bytes(), manifest.get(key, {}).get("url", "")
                else:
                    data, url = eurlex.fetch(doc, lang, client)
                    path.write_bytes(data)
                digest = eurlex.sha256(data)
                if manifest.get(key, {}).get("sha256") != digest:
                    changed.append(key)
                    manifest[key] = {
                        "url": url,
                        "sha256": digest,
                        "fetched_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
                    }
                rows.extend(eurlex.parse(data, doc, lang, digest))

    MANIFEST.write_text(json.dumps(manifest, indent=1, sort_keys=True), encoding="utf-8")
    write_chunks(rows, CHUNKS)
    counts = Counter((r["doc"], r["lang"], r["kind"]) for r in rows)
    print(f"changed sources: {changed or 'none'}")
    for doc_lang_kind in sorted(counts):
        print(f"  {doc_lang_kind}: {counts[doc_lang_kind]}")
    print(f"wrote {len(rows)} chunks -> {CHUNKS}")
    return changed


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="skip fetching; parse cached raw files")
    run(offline=ap.parse_args().offline)


if __name__ == "__main__":
    main()
