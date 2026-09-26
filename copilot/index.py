"""Build the retriever used by the API and the evaluation runner: bm25 | vector | hybrid."""
from __future__ import annotations

from copilot.config import CHUNKS, EMBEDDINGS
from copilot.lakehouse import read_chunks
from copilot.retrieval import BM25Index, DiverseIndex, HybridIndex, VectorIndex

KINDS = ("bm25", "vector", "hybrid", "bm25_div", "hybrid_div")


SIBLINGS = 2  # extra paragraphs per selected article (ranked in the top 10 themselves), at most 4 in total


def build_index(kind: str = "hybrid", *, chunks: list[dict] | None = None, embedder=None, siblings: int = SIBLINGS):
    if kind not in KINDS:
        raise ValueError(f"unknown retriever {kind!r}; choose from {KINDS}")
    if kind.endswith("_div"):
        # One chunk per provision; 5 of 6 slots reserved for articles (binding text), tuned on dev. Then the
        # other paragraphs of those articles that ranked well themselves, so an obligation and its exceptions
        # in another paragraph arrive together.
        return DiverseIndex(build_index(kind[: -len("_div")], chunks=chunks, embedder=embedder), min_articles=5,
                            siblings=siblings)
    chunks = chunks if chunks is not None else read_chunks(CHUNKS)
    if kind == "bm25":
        return BM25Index(chunks)
    if not EMBEDDINGS.exists():
        raise FileNotFoundError("embeddings not built; run: python -m copilot.ingest.embed")
    if embedder is None:
        from copilot.embeddings import APIEmbedder

        embedder = APIEmbedder()
    from copilot.embeddings import DIM

    vector = VectorIndex.from_parquet(chunks, EMBEDDINGS, embedder, DIM)
    return vector if kind == "vector" else HybridIndex(BM25Index(chunks), vector)


def default_kind() -> str:
    return "hybrid_div" if EMBEDDINGS.exists() else "bm25_div"
