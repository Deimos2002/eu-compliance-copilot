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
        for doc, (celex, _) in eurlex.DOCS.items():
            # (raw file, CELEX, chunk kinds read from it): an amended act is read from its latest consolidated
            # version, except its recitals, which only the act as published carries.
            sources: list[tuple[str, str, tuple[str, ...]]] = [(f"eurlex/{doc}_{{lang}}.html", celex, eurlex.KINDS)]
            if doc in eurlex.CONSOLIDATED:
                key = f"eurlex/{doc}_EN.html"
                current = manifest.get(key, {}).get("celex", "")
                if not offline:
                    try:
                        current = eurlex.latest_consolidated(doc, client)
                    except (httpx.HTTPError, ValueError, KeyError) as exc:  # keep the last known version
                        print(f"consolidated version lookup failed for {doc} ({exc}); keeping {current or 'none'}")
                if not eurlex.as_of(current):
                    raise SystemExit(f"no consolidated version of {doc} known; run once online")
                sources = [(f"eurlex/{doc}_{{lang}}.html", current, ("article", "annex")),
                           (f"eurlex/{doc}_{{lang}}.oj.html", celex, ("recital",))]
            for lang in eurlex.LANGS:
                for pattern, version, kinds in sources:
                    key = pattern.format(lang=lang.upper())
                    path = RAW / key
                    if offline:
                        data, url = path.read_bytes(), manifest.get(key, {}).get("url", "")
                    else:
                        data, url = eurlex.fetch(doc, lang, client, version)
                        path.write_bytes(data)
                    digest = eurlex.sha256(data)
                    if manifest.get(key, {}).get("sha256") != digest:
                        changed.append(key)
                        manifest[key] = {
                            "url": url,
                            "celex": version,
                            "sha256": digest,
                            "fetched_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
                        }
                    rows.extend(eurlex.parse(data, doc, lang, digest, celex=version, kinds=kinds))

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
