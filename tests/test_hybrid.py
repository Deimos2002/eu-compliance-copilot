import pytest

from copilot.config import CHUNKS
from copilot.embeddings import FakeEmbedder, chunk_text
from copilot.lakehouse import read_chunks
from copilot.retrieval import BM25Index, Hit, HybridIndex, VectorIndex

pytestmark = pytest.mark.skipif(not CHUNKS.exists(), reason="run `python -m copilot.ingest` first")


@pytest.fixture(scope="module")
def small():
    chunks = [c for c in read_chunks(CHUNKS) if c["doc"] == "gdpr" and c["kind"] == "article"]
    emb = FakeEmbedder(dim=64)
    rows = [(c["chunk_id"], c["lang"], v) for c, v in zip(chunks, emb.embed([chunk_text(c) for c in chunks]), strict=True)]
    return chunks, VectorIndex(chunks, rows, emb, 64)


def test_vector_search_filters_language_and_ranks(small):
    _, vec = small
    hits = vec.search("personal data breach notification supervisory authority", "en", 5)
    assert hits and all(h.chunk["lang"] == "en" for h in hits)
    assert hits == sorted(hits, key=lambda h: h.score, reverse=True)


class _Fixed:
    def __init__(self, ids):
        self.ids = ids

    def search(self, query, lang, k):
        return [Hit({"chunk_id": i}, 1.0) for i in self.ids[:k]]


def test_rrf_rewards_agreement_between_rankers():
    hyb = HybridIndex(_Fixed(["a", "b", "c"]), _Fixed(["c", "d", "a"]), depth=3, rrf_k=60)
    ids = [h.chunk["chunk_id"] for h in hyb.search("q", "en", 4)]
    assert ids[:2] == ["a", "c"]  # present in both rankings
    assert set(ids) == {"a", "b", "c", "d"}


class _Ranked:
    def __init__(self, chunks):
        self.chunks = chunks

    def search(self, query, lang, k):
        return [Hit(c, 1.0 - i / 100) for i, c in enumerate(self.chunks[:k])]


def _c(cid, ref, kind="article"):
    return {"chunk_id": cid, "article_ref": ref, "kind": kind}


def test_diverse_keeps_one_chunk_per_provision():
    from copilot.retrieval import DiverseIndex

    base = _Ranked([_c("a1", "A"), _c("a2", "A"), _c("b1", "B"), _c("a3", "A"), _c("c1", "C")])
    ids = [h.chunk["chunk_id"] for h in DiverseIndex(base).search("q", "en", 3)]
    assert ids == ["a1", "b1", "c1"]


def test_diverse_reserves_article_slots_in_rank_order():
    from copilot.retrieval import DiverseIndex

    base = _Ranked([_c("r1", "R1", "recital"), _c("a1", "A"), _c("r2", "R2", "recital"), _c("r3", "R3", "recital"), _c("b1", "B"), _c("c1", "C")])
    ids = [h.chunk["chunk_id"] for h in DiverseIndex(base, min_articles=2).search("q", "en", 3)]
    assert ids == ["r1", "a1", "b1"]  # lowest-ranked recital (r2) swapped for the next article, order kept
    assert [h.chunk["chunk_id"] for h in DiverseIndex(base, min_articles=0).search("q", "en", 3)] == ["r1", "a1", "r2"]


def test_diverse_adds_well_ranked_sibling_paragraphs_after_the_k_results():
    from copilot.retrieval import DiverseIndex

    # Regression (AI Act Art. 50): 50(2) ranked 2nd but was dropped as a second paragraph of the same article.
    base = _Ranked([_c("a4", "A"), _c("a2", "A"), _c("b1", "B"), _c("c1", "C"), _c("a7", "A"), _c("a9", "A"),
                    _c("r1", "R", "recital"), _c("r2", "R", "recital")])
    ids = [h.chunk["chunk_id"] for h in DiverseIndex(base, siblings=2, sibling_window=6).search("q", "en", 3)]
    assert ids == ["a4", "b1", "c1", "a2", "a7"]  # the k provisions unchanged, then at most 2 siblings of A
    assert [h.chunk["chunk_id"] for h in DiverseIndex(base).search("q", "en", 3)] == ["a4", "b1", "c1"]
    # Siblings only for articles, and only if they ranked inside the window themselves.
    assert [h.chunk["chunk_id"] for h in DiverseIndex(base, siblings=2, sibling_window=2).search("q", "en", 3)] == ["a4", "b1", "c1", "a2"]


def test_hybrid_over_real_chunks(small):
    chunks, vec = small
    hyb = HybridIndex(BM25Index(chunks), vec)
    refs = [h.chunk["article_ref"] for h in hyb.search("notify the supervisory authority of a personal data breach", "en", 6)]
    assert "GDPR Art. 33" in refs


def test_vector_index_ignores_another_models_vectors(small, tmp_path):
    from copilot.lakehouse import write_embeddings

    chunks, _ = small
    emb = FakeEmbedder(dim=64)
    vecs = emb.embed([chunk_text(c) for c in chunks])
    rows = [(c["chunk_id"], c["lang"], "sha", m, v) for c, v in zip(chunks, vecs, strict=True) for m in ("fake-embed", "old")]
    path = tmp_path / "emb.parquet"
    write_embeddings(rows, path, 64)
    vec = VectorIndex.from_parquet(chunks, path, emb, 64)
    assert vec.con.execute("SELECT count(*) FROM emb").fetchone()[0] == len(chunks)


def test_azure_embedder_request(monkeypatch, tmp_path):
    from copilot import embeddings

    monkeypatch.setattr(embeddings, "CACHE", tmp_path)
    for k, v in {"AZURE_OPENAI_ENDPOINT": "https://x.openai.azure.com/", "AZURE_OPENAI_API_KEY": "k"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("EMBED_PROVIDER", raising=False)
    monkeypatch.delenv("EMBED_MODEL", raising=False)
    e = embeddings.APIEmbedder()
    assert (e.provider, e.model, e.base_url) == ("azure", "embed-small-eu", "https://x.openai.azure.com/openai/v1")
    assert e._payload(["a"])["dimensions"] == embeddings.DIM and e._headers() == {"api-key": "k"}
    monkeypatch.setenv("EMBED_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "m")
    m = embeddings.APIEmbedder(model="text-embedding-004")
    assert "dimensions" not in m._payload(["a"]) and m._headers() == {"Authorization": "Bearer m"}
