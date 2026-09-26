"""Off-the-shelf baseline: the same corpus and questions answered by a Dify chat app (dify.ai).

The app is built in Dify's UI following docs/04-dify-baseline.md: knowledge base = the chunks exported by
`python -m copilot.evals.export_dify`, default Dify retrieval, same answer model as our pipeline. This module
calls its API (POST /v1/chat-messages) and maps the reply onto the fields our metrics and judge read.

Dify returns free text, not our {answer, citations[quote]} JSON, so there is no verbatim citation check on
this arm: it is compared on the judge verdict, gold-article citation and refusal rate, plus whether the
gold article was among the passages Dify retrieved.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
from dataclasses import dataclass, field

import httpx

from copilot.answer import article_refs
from copilot.config import CACHE

DEFAULT_BASE = "https://api.dify.ai/v1"
INSUFFICIENT = "INSUFFICIENT_SOURCES"  # the app's system prompt asks for this exact marker
_HEADER_REF = re.compile(r"^\s*\[([^\]]+)\]")  # exported chunks start with "[GDPR Art. 17(1)] ..."


class DifyError(RuntimeError):
    pass


@dataclass
class DifyResult:
    question: str
    lang: str
    status: str  # answered | refused | error
    answer: str
    citations: list[dict] = field(default_factory=list)  # [{"ref": "GDPR Art. 17"}], parsed from the answer text
    rejected: list[dict] = field(default_factory=list)  # always empty: no quote verification on this arm
    retrieved_refs: list[str] = field(default_factory=list)  # article-level refs of the passages Dify retrieved
    usage: dict = field(default_factory=dict)
    model: str = "dify"


def parse_reply(question: str, lang: str, data: dict) -> DifyResult:
    answer = str(data.get("answer") or "").strip()
    meta = data.get("metadata") or {}
    retrieved = []
    for r in meta.get("retriever_resources") or []:
        m = _HEADER_REF.match(str(r.get("content") or ""))
        for ref in article_refs([m.group(1)] if m else []):
            if ref not in retrieved:
                retrieved.append(ref)
    u = meta.get("usage") or {}
    usage = {"input_tokens": int(u.get("prompt_tokens") or 0), "output_tokens": int(u.get("completion_tokens") or 0)}
    if not answer:
        return DifyResult(question, lang, "error", "", retrieved_refs=retrieved, usage=usage)
    if INSUFFICIENT in answer:
        return DifyResult(question, lang, "refused", answer.replace(INSUFFICIENT, "").strip(), retrieved_refs=retrieved, usage=usage)
    cites = [{"ref": r} for r in article_refs(re.findall(r"\[([^\]]+)\]", answer) or [answer])]
    return DifyResult(question, lang, "answered", answer, citations=cites, retrieved_refs=retrieved, usage=usage)


class DifyClient:
    """Blocking-mode client with an on-disk cache keyed by app and question, so an interrupted run resumes."""

    def __init__(self, *, api_key: str | None = None, base_url: str | None = None, timeout: float = 120,
                 max_retries: int = 4, use_cache: bool = True):
        self._key = api_key or os.environ.get("DIFY_API_KEY", "")
        if not self._key:
            raise DifyError("DIFY_API_KEY is not set (the app's API key, from Dify > your app > API Access)")
        self.base_url = (base_url or os.environ.get("DIFY_BASE_URL") or DEFAULT_BASE).rstrip("/")
        self.timeout, self.max_retries = timeout, max_retries
        self._app = hashlib.sha256(self._key.encode()).hexdigest()[:12]  # identifies the app without storing the key
        self._db = None
        if use_cache:
            CACHE.mkdir(exist_ok=True)
            self._db = sqlite3.connect(CACHE / "dify.sqlite", check_same_thread=False)
            self._db.execute("CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, value TEXT, created_at REAL)")

    def ask(self, question: str, lang: str) -> DifyResult:
        key = hashlib.sha256(json.dumps([self._app, question, lang]).encode()).hexdigest()
        if self._db is not None:
            row = self._db.execute("SELECT value FROM cache WHERE key = ?", (key,)).fetchone()
            if row:
                res = parse_reply(question, lang, json.loads(row[0]))
                res.usage["cached"] = True
                return res
        payload = {"inputs": {"lang": lang}, "query": question, "response_mode": "blocking", "user": "copilot-eval"}
        delay = 5.0
        for attempt in range(self.max_retries + 1):
            try:
                r = httpx.post(f"{self.base_url}/chat-messages", json=payload, timeout=self.timeout,
                               headers={"Authorization": f"Bearer {self._key}"})
            except httpx.TransportError as exc:
                err = f"transport: {exc}"
            else:
                if r.status_code == 200:
                    data = r.json()
                    if self._db is not None:
                        self._db.execute("INSERT OR REPLACE INTO cache VALUES (?, ?, ?)", (key, json.dumps(data), time.time()))
                        self._db.commit()
                    return parse_reply(question, lang, data)
                err = f"HTTP {r.status_code}: {r.text[:200]}"
                if r.status_code not in (429, 500, 502, 503, 504):
                    break
            if attempt < self.max_retries:
                time.sleep(delay)
                delay = min(delay * 2, 60)
        raise DifyError(err)
