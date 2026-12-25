"""Text embeddings (OpenAI-compatible /embeddings, default Azure OpenAI text-embedding-3-small) with a per-text cache.

Chunks are embedded with their header prepended ("GDPR — Article 17: Right to erasure ..."),
the same contextual trick the BM25 index uses. Cached vectors mean re-ingestion only embeds
chunks whose text changed.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from typing import Protocol

import httpx

from copilot.config import CACHE, load_dotenv
from copilot.llm import MIN_INTERVAL_S, PROVIDERS, LLMError, _last_call, azure_base_url

# Azure OpenAI deployment of text-embedding-3-small (on Azure the model name is the deployment name).
# Override with EMBED_PROVIDER / EMBED_MODEL (any OpenAI-compatible /embeddings provider).
DEFAULT_PROVIDER, DEFAULT_MODEL = "azure", "embed-small-eu"
DIM = 1024  # text-embedding-3 models are asked for 1024 dimensions (the stored vector size)
BATCH = 64


def chunk_text(chunk: dict) -> str:
    return f"{chunk['header']}\n{chunk['text']}"


def text_sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Embedder(Protocol):
    model: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class APIEmbedder:
    def __init__(self, provider: str | None = None, model: str | None = None, *, max_retries: int = 6,
                 max_backoff_s: float = 60):
        self.max_backoff_s = max_backoff_s
        load_dotenv()
        self.provider = provider or os.environ.get("EMBED_PROVIDER") or DEFAULT_PROVIDER
        self.model = model or os.environ.get("EMBED_MODEL") or DEFAULT_MODEL
        self.base_url, key_var = PROVIDERS[self.provider]
        if self.provider == "azure":
            self.base_url = azure_base_url()
        self._key = os.environ.get(key_var, "") if key_var else ""
        if key_var and not self._key:
            raise LLMError(f"{key_var} is not set (add it to .env)")
        self.max_retries = max_retries
        CACHE.mkdir(exist_ok=True)
        self._db = sqlite3.connect(CACHE / "llm.sqlite", check_same_thread=False)
        self._db_lock = threading.Lock()  # requests run in parallel threads and share this connection
        self._db.execute("CREATE TABLE IF NOT EXISTS emb_cache (key TEXT PRIMARY KEY, vec TEXT)")

    def _key_for(self, text: str) -> str:
        return f"{self.provider}|{self.model}|{text_sha(text)}"

    def _payload(self, texts: list[str]) -> dict:
        payload: dict = {"model": self.model, "input": texts}
        if self.provider in ("azure", "openai"):
            payload["dimensions"] = DIM  # text-embedding-3: shortened vectors keep the stored format
        return payload

    def _headers(self) -> dict:
        return {"api-key": self._key} if self.provider == "azure" else {"Authorization": f"Bearer {self._key}"}

    def _call(self, texts: list[str]) -> list[list[float]]:
        delay = 2.0
        for attempt in range(self.max_retries + 1):
            wait = _last_call.get(self.provider, 0.0) + MIN_INTERVAL_S.get(self.provider, 0.0) - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            _last_call[self.provider] = time.monotonic()
            r = httpx.post(f"{self.base_url}/embeddings", json=self._payload(texts), headers=self._headers(), timeout=120)
            if r.status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                time.sleep(min(float(r.headers.get("retry-after") or delay), self.max_backoff_s))
                delay *= 2
                continue
            if r.status_code >= 400:
                raise LLMError(f"{self.provider} embeddings HTTP {r.status_code}: {r.text[:300]}")
            data = sorted(r.json()["data"], key=lambda d: d["index"])
            return [d["embedding"] for d in data]
        raise LLMError("embeddings: retries exhausted")

    def embed(self, texts: list[str]) -> list[list[float]]:
        keys = [self._key_for(t) for t in texts]
        found = {}
        for i in range(0, len(keys), 500):
            part = keys[i : i + 500]
            q = f"SELECT key, vec FROM emb_cache WHERE key IN ({','.join('?' * len(part))})"
            with self._db_lock:
                rows = self._db.execute(q, part).fetchall()
            found.update({k: json.loads(v) for k, v in rows})
        todo = [(k, t) for k, t in zip(keys, texts, strict=True) if k not in found]
        for i in range(0, len(todo), BATCH):
            batch = todo[i : i + BATCH]
            vecs = self._call([t for _, t in batch])
            for (k, _), v in zip(batch, vecs, strict=True):
                found[k] = v
            with self._db_lock, self._db:  # commits, or rolls back on error
                self._db.executemany("INSERT OR REPLACE INTO emb_cache VALUES (?, ?)", [(k, json.dumps(v)) for (k, _), v in zip(batch, vecs, strict=True)])
            print(f"  embedded {min(i + BATCH, len(todo))}/{len(todo)}", flush=True)
        return [found[k] for k in keys]


@dataclass
class FakeEmbedder:
    """Deterministic embeddings for tests: bag-of-words hashed into ``dim`` buckets."""

    dim: int = 64
    model: str = "fake-embed"
    calls: list = field(default_factory=list)

    def embed(self, texts: list[str]) -> list[list[float]]:
        from copilot.retrieval import tokenize

        self.calls.append(len(texts))
        out = []
        for t in texts:
            v = [0.0] * self.dim
            for tok in tokenize(t):
                v[int(hashlib.md5(tok.encode()).hexdigest(), 16) % self.dim] += 1.0
            out.append(v)
        return out
