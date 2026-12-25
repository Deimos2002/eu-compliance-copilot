"""Regressions found by the load test (docs/05-load-test.md): the API answers questions in parallel threads."""
import random
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient

from copilot import embeddings, llm
from copilot.api import create_app
from copilot.ratelimit import RateLimiter
from copilot.retrieval import BM25Index, VectorIndex

DIM = 256


def _vector(text: str, dim: int = DIM) -> list[float]:
    rng = random.Random(text)
    return [rng.gauss(0, 1) for _ in range(dim)]


class _Embedder:
    model = "test"

    def embed(self, texts):
        return [_vector(t) for t in texts]


def test_parallel_searches_do_not_swap_results():
    # One DuckDB connection holds one result: without a cursor per search, a thread fetched another's rows.
    chunks = [{"chunk_id": f"c{i}", "lang": "en"} for i in range(1500)]
    index = VectorIndex(chunks, [(c["chunk_id"], "en", _vector(c["chunk_id"])) for c in chunks], _Embedder(), DIM)

    def search(query: str) -> list[str]:
        return [h.chunk["chunk_id"] for h in index.search(query, "en", 10)]

    queries = [f"q{i}" for i in range(20)]
    alone = {q: search(q) for q in queries}
    with ThreadPoolExecutor(16) as pool:
        together = list(pool.map(search, queries * 30))
    assert together == [alone[q] for q in queries * 30]


@pytest.fixture
def local_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "CACHE", tmp_path)
    monkeypatch.setattr(embeddings, "CACHE", tmp_path)
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://test.invalid")
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "test")


def test_parallel_embeddings_share_the_cache(local_cache, monkeypatch):
    embedder = embeddings.APIEmbedder("azure")
    monkeypatch.setattr(embedder, "_call", lambda texts: [_vector(t, 1024) for t in texts])
    texts = [f"question {i}" for i in range(300)]
    with ThreadPoolExecutor(16) as pool:
        got = list(pool.map(lambda t: embedder.embed([t])[0], texts))
    assert got == [_vector(t, 1024) for t in texts]
    monkeypatch.setattr(embedder, "_call", lambda texts: pytest.fail("not cached"))
    assert embedder.embed(texts) == got


def test_parallel_answers_share_the_cache(local_cache, monkeypatch):
    def post(url, json, **_):
        body = {"choices": [{"message": {"content": json["messages"][0]["content"] * 200}}]}
        return httpx.Response(200, json=body)

    monkeypatch.setattr(llm.httpx, "post", post)
    model = llm.OpenAICompatLLM("azure", "test-model")

    def ask(i: int) -> str:
        return model.complete([{"role": "user", "content": f"q{i}"}]).text

    with ThreadPoolExecutor(16) as pool:
        got = list(pool.map(ask, range(300)))
    assert got == [f"q{i}" * 200 for i in range(300)]
    monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: pytest.fail("not cached"))
    assert [ask(i) for i in range(300)] == got


def test_fifty_questions_are_answered_at_once():
    # The framework's default is 40 worker threads, and a question holds one for as long as the model takes.
    everyone = threading.Barrier(50, timeout=10)  # breaks unless 50 model calls are running at the same time

    def respond(_messages):
        everyone.wait()
        return '{"status": "insufficient_sources", "answer": "none"}'

    chunk = {"chunk_id": "c1", "lang": "en", "header": "GDPR", "text": "personal data breach", "ref": "GDPR Art. 33",
             "kind": "recital", "article_ref": None, "paragraph": None, "doc": "gdpr"}
    app = create_app(index=BM25Index([chunk]), llm=llm.FakeLLM(respond), limiter=RateLimiter([]))
    question = {"question": "What is a personal data breach?", "lang": "en"}
    with TestClient(app) as client, ThreadPoolExecutor(50) as pool:
        codes = list(pool.map(lambda _: client.post("/api/ask", json=question).status_code, range(50)))
    assert codes == [200] * 50
