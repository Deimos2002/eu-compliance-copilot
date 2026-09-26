"""Embedding job: embed chunks (header + text) into data/lake/embeddings.parquet, incrementally.

    python -m copilot.ingest.embed

Vectors whose (chunk_id, lang, text_sha, model) already exist in the Parquet file are reused,
so after a re-ingest only new or changed chunks cost an API call — the Parquet file itself is the
cache, which works on the shared Azure Files volume where SQLite would not be safe.
"""
from __future__ import annotations

from copilot.config import CHUNKS, EMBEDDINGS
from copilot.embeddings import DIM, APIEmbedder, chunk_text, text_sha
from copilot.lakehouse import existing_embedding_keys, read_chunks, write_embeddings


def run() -> dict:
    chunks = read_chunks(CHUNKS)
    embedder = APIEmbedder()
    wanted = {}
    for c in chunks:
        t = chunk_text(c)
        wanted[(c["chunk_id"], c["lang"], text_sha(t), embedder.model)] = t
    existing = existing_embedding_keys(EMBEDDINGS)
    keep = set(wanted) & existing
    todo = [k for k in wanted if k not in existing]
    vectors = embedder.embed([wanted[k] for k in todo]) if todo else []
    bad = [k[0] for k, v in zip(todo, vectors, strict=True) if len(v) != DIM]
    if bad:
        raise SystemExit(f"unexpected embedding size for {len(bad)} chunks, e.g. {bad[:3]}")
    write_embeddings([(*k, v) for k, v in zip(todo, vectors, strict=True)], EMBEDDINGS, DIM, keep_keys=keep)
    stats = {"chunks": len(wanted), "reused": len(keep), "embedded": len(todo), "dropped": len(existing - set(wanted))}
    print(f"embeddings ({embedder.model}, dim {DIM}): {stats} -> {EMBEDDINGS}")
    return stats


def main() -> None:
    run()


if __name__ == "__main__":
    main()
