"""HTTP API and web page.

    uvicorn copilot.api:app --reload

Privacy by design: request logs record only an id, language, question length, status and
latency, never the question text (users may type personal data; PII redaction is Milestone 2).
"""
from __future__ import annotations

import logging
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import anyio.to_thread
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from copilot import ratelimit, telemetry
from copilot.answer import DISCLOSURE, answer_question
from copilot.config import CHUNKS
from copilot.ingest.eurlex import law_versions
from copilot.lakehouse import read_chunks
from copilot.llm import LLMError
from copilot.retrieval import BM25Index

log = logging.getLogger("copilot.api")
STATIC = Path(__file__).parent / "static"


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    lang: Literal["fr", "en"] | None = None
    # Earlier exchanges of the conversation, kept by the client (the server stores nothing).
    history: list[Turn] = Field(default_factory=list, max_length=12)


INTERACTIVE_RETRIES, INTERACTIVE_BACKOFF_S = 2, 8.0
# A question holds a thread while the model answers (seconds, almost no CPU). The framework's default of 40 made
# the 41st visitor, and the health probe, wait for someone else's answer (docs/05-load-test.md).
WORKER_THREADS = 100

RATE_LIMITED = {
    "fr": "Vous avez posé beaucoup de questions en peu de temps. Merci de patienter un peu avant la suivante.",
    "en": "You have asked many questions in a short time. Please wait a little before the next one.",
}
RATE_LIMITED["both"] = f"{RATE_LIMITED['en']} / {RATE_LIMITED['fr']}"


def _fast_fail(obj, seen=None) -> None:
    """A visitor should get the fallback answer in seconds, not wait out a rate limit: lower the retry budget
    of the model client and of the embedder inside the (possibly wrapped) index. Batch evaluations keep theirs."""
    seen = seen if seen is not None else set()
    if obj is None or id(obj) in seen:
        return
    seen.add(id(obj))
    if hasattr(obj, "max_retries"):
        obj.max_retries = min(obj.max_retries, INTERACTIVE_RETRIES)
        obj.max_backoff_s = INTERACTIVE_BACKOFF_S
    for attr in ("base", "keyword", "vector", "embedder", "inner", "primary", "secondary"):
        _fast_fail(getattr(obj, attr, None), seen)


def _configure_logging() -> None:
    """Uvicorn configures only its own loggers, so copilot.* INFO records (the request log line, warm-up)
    were dropped. Only the copilot logger is raised to INFO: the root stays at WARNING so libraries stay quiet."""
    logger = logging.getLogger("copilot")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def create_app(index: BM25Index | None = None, llm=None, limiter: ratelimit.RateLimiter | None = None) -> FastAPI:
    _configure_logging()
    tracing = telemetry.setup()  # Application Insights when APPLICATIONINSIGHTS_CONNECTION_STRING is set
    state = {"index": index, "llm": llm, "helper": llm}
    limiter = limiter or ratelimit.from_env()
    lock = threading.Lock()  # the warm-up thread and the first request must not build the index twice

    def warm_up() -> None:
        """Build the index and the model client as soon as the container starts, not on the first question:
        after a scale-to-zero wake-up the visitor is still reading the page while this runs."""
        t0 = time.monotonic()
        try:
            get_index()
            get_llm()
            get_helper()
            log.info("warm-up done in %.1fs", time.monotonic() - t0)
        except Exception as exc:  # never crash the server: the first request retries and reports the error
            log.warning("warm-up failed (%s); will retry on the first request", str(exc)[:200])

    @asynccontextmanager
    async def lifespan(_app):
        anyio.to_thread.current_default_thread_limiter().total_tokens = WORKER_THREADS
        if state["index"] is None or state["llm"] is None or state["helper"] is None:
            threading.Thread(target=warm_up, name="warm-up", daemon=True).start()
        yield

    app = FastAPI(title="Compliance Copilot", version="0.1.0", lifespan=lifespan)
    if tracing:
        try:
            from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

            FastAPIInstrumentor.instrument_app(app)
        except ImportError:
            pass

    def get_index():
        with lock:
            return _get_index()

    def _get_index():
        if state["index"] is None:
            if not CHUNKS.exists():
                raise HTTPException(503, "corpus not built; run: python -m copilot.ingest")
            from copilot.index import build_index, default_kind

            try:
                state["index"] = build_index(default_kind())
            except LLMError as exc:  # embeddings key missing: fall back to keyword search
                log.warning("hybrid retrieval unavailable (%s); using BM25", exc)
                state["index"] = BM25Index(read_chunks(CHUNKS))
            _fast_fail(state["index"])
        return state["index"]

    def get_llm():
        with lock:
            return _get_llm()

    def _get_llm():
        if state["llm"] is None:
            from copilot.llm import from_env

            try:
                state["llm"] = from_env("answer")
            except LLMError as exc:
                raise HTTPException(503, f"LLM not configured: {exc}") from exc
            _fast_fail(state["llm"])
        return state["llm"]

    def get_helper():
        with lock:
            if state["helper"] is None:
                from copilot.llm import from_env

                try:
                    state["helper"] = from_env("helper")
                except LLMError:
                    state["helper"] = _get_llm()
                _fast_fail(state["helper"])
            return state["helper"]

    @app.get("/", response_class=HTMLResponse)
    def home() -> str:
        return (STATIC / "index.html").read_text(encoding="utf-8")

    @app.get("/api/health")
    def health() -> dict:
        llm = state["llm"]
        return {
            "status": "ok",
            "corpus_built": CHUNKS.exists() or state["index"] is not None,
            "ready": state["index"] is not None and state["llm"] is not None,
            "provider": getattr(llm, "provider", None),
            "model": getattr(llm, "model", None),
            "disclosure": DISCLOSURE,
            # Which text answers come from: the consolidated version date of an amended act (None until warm).
            "law": law_versions(getattr(state["index"], "by_id", {}).values()) if state["index"] is not None else None,
        }

    @app.get("/api/provision/{chunk_id}")
    def provision(chunk_id: str) -> dict:
        """The whole article, recital or annex a passage belongs to, so a quotation can be read in its context."""
        by_id = get_index().by_id
        if chunk_id not in by_id:
            raise HTTPException(404, "unknown passage")
        hit = by_id[chunk_id]
        parts = [c for c in by_id.values() if (c["article_ref"], c["lang"]) == (hit["article_ref"], hit["lang"])]
        # Numeric order: as text, paragraph 10 and window w10 would come before 2.
        parts.sort(key=lambda c: (c["paragraph"] or 0, int(c["chunk_id"].rpartition(".w")[2]) if ".w" in c["chunk_id"] else 0))
        return {"ref": hit["article_ref"], "kind": hit["kind"], "lang": hit["lang"], "title": hit["title"],
                "parts": [{k: c[k] for k in ("chunk_id", "paragraph", "text")} for c in parts]}

    @app.post("/api/ask")
    def ask(body: AskIn, request: Request) -> dict:
        wait = limiter.check(ratelimit.client_key(request.headers.get("x-forwarded-for"),
                                                  request.client.host if request.client else None))
        if wait:
            log.info("ask rate-limited wait=%.0fs", wait)
            raise HTTPException(429, RATE_LIMITED.get(body.lang or "", RATE_LIMITED["both"]),
                                headers={"Retry-After": str(int(wait) + 1)})
        rid, t0 = uuid.uuid4().hex[:8], time.monotonic()
        res = answer_question(body.question, index=get_index(), llm=get_llm(), lang=body.lang, guard=True,
                              history=[t.model_dump() for t in body.history], helper=get_helper(), reviewer=get_llm())
        repair = res.usage.get("repair", {})
        review = repair.get("review", res.usage.get("review", {}))
        if res.claim_check:
            log.info("review id=%s result=%s coverage=%s correction=%s tokens_in=%s tokens_out=%s latency=%s",
                     rid, res.claim_check, res.coverage, res.correction,
                     review.get("input_tokens", 0), review.get("output_tokens", 0), review.get("latency_s", 0))
        # Never the question or answer text: lengths, counts, statuses, the model and token usage only.
        log.info("ask id=%s lang=%s qlen=%d turns=%d status=%s latency=%.2fs model=%s tokens_in=%s tokens_out=%s "
                 "cached=%s citations=%d rejected=%d error=%s redacted=%s", rid, res.lang, len(body.question),
                 len(body.history), res.status, time.monotonic() - t0, res.model or "-",
                 res.usage.get("input_tokens", 0), res.usage.get("output_tokens", 0),
                 bool(res.usage.get("cached")), len(res.citations), len(res.rejected), res.error_kind or "-",
                 ",".join(res.redactions) or "-")
        return res.to_dict() | {"request_id": rid}

    app.mount("/fonts", StaticFiles(directory=STATIC / "fonts"))
    return app


app = create_app()
