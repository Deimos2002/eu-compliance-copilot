"""Keyword retrieval (BM25) over the chunk layer, language-aware.

Each chunk is indexed with its header ("GDPR — Article 17: Right to erasure") prepended — a
cheap, deterministic form of contextual retrieval: a bare "paragraph 2" becomes findable by
its article title. Vector search joins this in the hybrid backend (Milestone 2).
"""
from __future__ import annotations

import json
import logging
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

import duckdb

log = logging.getLogger("copilot.retrieval")

_STOP = set(
    # English
    "the a an of to and or in on for by with is are be been as at this that which from any such shall "
    "may not its their it his her where under what when how who whom does do can must should "
    # French
    "le la les de des du un une et ou en au aux pour par avec est sont etre que qui dans sur ce cette "
    "ces son sa ses leur leurs il elle ne pas se l d qu quel quelle quels quelles doit peut faut"
    .split()
)


_DASHES = str.maketrans(dict.fromkeys("‐‑‒–—―−", "-"))


def fold(text: str) -> str:
    # gpt-5-mini writes "high‑risk" with U+2011, which patterns written as "high-risk" would miss
    text = unicodedata.normalize("NFKD", text.translate(_DASHES))
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def tokenize(text: str) -> list[str]:
    out = []
    for tok in re.findall(r"[a-z0-9]+", fold(text)):
        if tok in _STOP or (len(tok) < 2 and not tok.isdigit()):
            continue
        if len(tok) > 4 and tok.endswith(("s", "x")):
            tok = tok[:-1]
        out.append(tok)
    return out


# People describe a breach as an incident ("a hacker stole our database"); the GDPR only says "personal data
# breach", so keyword search never reached Art. 33/34 (rank 29) and matched "database" in the AI Act instead.
# Such questions get the two articles' titles added to the keyword query; vector search finds them by meaning.
_BREACH = re.compile(r"\b(?:hack\w*|stole|stolen|steal\w*|theft|leak\w*|ransomware|cyber-?attack\w*|exfiltrat\w*|"
                     r"phish\w*|pirat\w*|vol|vole[es]?|volee?s|fuite\w*|cyberattaque\w*|rancongiciel\w*|"
                     # a file sent to the wrong person ("envoyé par erreur à un prestataire", 10 Dec review)
                     r"par erreur|by mistake|in error|mistakenly|accidental\w*|wrong (?:recipient|person|address)|"
                     r"mauvais destinataire|misdirect\w*|mis-?sent)\b")
BREACH_TERMS = {
    "en": "personal data breach notification supervisory authority communication data subject",
    "fr": "violation de données à caractère personnel notification autorité de contrôle communication personne concernée",
}


def expand_query(query: str, lang: str) -> str:
    return f"{query} {BREACH_TERMS[lang]}" if lang in BREACH_TERMS and _BREACH.search(fold(query)) else query


def detect_lang(text: str) -> str:
    toks = re.findall(r"[a-zà-ÿ']+", text.lower())
    fr = sum(t in {"le", "la", "les", "des", "du", "une", "est", "quels", "quelles", "pour", "données", "dans", "d'une", "qu'un"} for t in toks)
    en = sum(t in {"the", "is", "are", "what", "which", "does", "must", "data", "for", "when", "how"} for t in toks)
    accents = len(re.findall(r"[éèêàùçôîâ]", text.lower()))
    return "fr" if fr + (accents > 0) > en else "en"


@dataclass
class Hit:
    chunk: dict
    score: float


class BM25Index:
    def __init__(self, chunks: list[dict], k1: float = 1.5, b: float = 0.75) -> None:
        self.chunks = chunks
        self.by_id = {c["chunk_id"]: c for c in chunks}
        self.k1, self.b = k1, b
        self.docs = [Counter(tokenize(f"{c['header']} {c['text']}")) for c in chunks]
        self.lens = [sum(d.values()) for d in self.docs]
        self.by_lang: dict[str, list[int]] = {}
        for i, c in enumerate(chunks):
            self.by_lang.setdefault(c["lang"], []).append(i)
        self.stats = {lang: self._stats(ids) for lang, ids in self.by_lang.items()}

    def _stats(self, ids: list[int]) -> tuple[dict[str, float], float]:
        df = Counter(t for i in ids for t in self.docs[i])
        n = len(ids)
        idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        avgdl = sum(self.lens[i] for i in ids) / max(1, n)
        return idf, avgdl

    def search(self, query: str, lang: str, k: int = 6) -> list[Hit]:
        ids = self.by_lang.get(lang, [])
        idf, avgdl = self.stats.get(lang, ({}, 1.0))
        q = [t for t in tokenize(expand_query(query, lang)) if t in idf]
        if not q:
            return []
        scored = []
        for i in ids:
            doc, dl, s = self.docs[i], self.lens[i], 0.0
            for t in q:
                f = doc.get(t)
                if f:
                    s += idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / avgdl))
            if s > 0:
                scored.append((s, i))
        scored.sort(reverse=True)
        return [Hit(self.chunks[i], round(s, 4)) for s, i in scored[:k]]


class VectorIndex:
    """Cosine similarity search in DuckDB (the same query shape as pgvector on Postgres)."""

    def __init__(self, chunks: list[dict], rows: list[tuple] | None, embedder, dim: int, *, parquet=None) -> None:
        """rows: (chunk_id, lang, vector) for every chunk to search, or ``parquet``: a path to load them from."""
        self.by_id = {c["chunk_id"]: c for c in chunks}
        self.embedder, self.dim = embedder, dim
        self.con = duckdb.connect()
        if parquet is not None:  # only vectors from the query's model: another model's vectors are not comparable
            self.con.execute(
                f"CREATE TABLE emb AS SELECT chunk_id, lang, vec::FLOAT[{dim}] AS vec FROM read_parquet('{parquet.as_posix()}') "
                "WHERE model = ?", [embedder.model],
            )
        else:
            from copilot.lakehouse import load_vectors

            load_vectors(self.con, "emb", rows or [], ["chunk_id", "lang"], dim)

    @classmethod
    def from_parquet(cls, chunks: list[dict], path, embedder, dim: int) -> VectorIndex:
        return cls(chunks, None, embedder, dim, parquet=path)

    def search(self, query: str, lang: str, k: int = 6) -> list[Hit]:
        qv = json.dumps(self.embedder.embed([query])[0], separators=(",", ":"))
        # A cursor per search: the connection holds a single result, which parallel requests would overwrite.
        rows = self.con.cursor().execute(  # vector passed as text and cast in SQL: binding a float list is slow
            f"SELECT chunk_id, array_cosine_similarity(vec, ?::VARCHAR::FLOAT[{self.dim}]) AS s "
            "FROM emb WHERE lang = ? ORDER BY s DESC LIMIT ?",
            [qv, lang, k],
        ).fetchall()
        return [Hit(self.by_id[cid], round(float(s), 4)) for cid, s in rows if cid in self.by_id]


class DiverseIndex:
    """Keep only the best chunk per article (or recital/annex) so k results cover k provisions.

    Without it, one long article can fill the whole context (e.g. four paragraphs of Art. 45).
    """

    def __init__(self, base, depth: int = 40, min_articles: int = 0, siblings: int = 0, sibling_window: int = 10,
                 max_siblings: int = 4) -> None:
        """siblings: also return up to this many other paragraphs of each selected article, if they ranked in
        the base top ``sibling_window`` themselves (at most ``max_siblings`` in total). They go after the k
        results, so the k provisions and their order are unchanged."""
        self.base, self.depth, self.min_articles = base, depth, min_articles
        self.siblings, self.sibling_window, self.max_siblings = siblings, sibling_window, max_siblings
        self.by_id = getattr(base, "by_id", {})

    def search(self, query: str, lang: str, k: int = 6) -> list[Hit]:
        base = self.base.search(query, lang, max(self.depth, k))
        return self.select(base, k)

    def select(self, ranking: list[Hit], k: int) -> list[Hit]:
        """Use the original search depth even when sharing a longer ranking with the article picker."""
        base = ranking[:max(self.depth, k)]
        ranked, seen = [], set()
        for h in base:
            ref = h.chunk.get("article_ref") or h.chunk["chunk_id"]
            if ref not in seen:
                seen.add(ref)
                ranked.append(h)
        out = self._diverse(ranked, k)
        return out + self._siblings(out, base) if self.siblings else out

    def _siblings(self, out: list[Hit], base: list[Hit]) -> list[Hit]:
        """Several paragraphs of one article often matter together: an obligation in one, its exceptions
        or a related duty in another (e.g. AI Act Art. 50(2) and 50(4))."""
        chosen = {h.chunk["chunk_id"] for h in out}
        articles = {h.chunk.get("article_ref") for h in out if h.chunk.get("kind") == "article"}
        per_article: dict[str, int] = {}
        extras = []
        for h in base[: self.sibling_window]:
            ref = h.chunk.get("article_ref")
            if ref is None or ref not in articles or h.chunk["chunk_id"] in chosen or per_article.get(ref, 0) >= self.siblings:
                continue
            per_article[ref] = per_article.get(ref, 0) + 1
            extras.append(h)
            if len(extras) == self.max_siblings:
                break
        return extras

    def _diverse(self, ranked: list[Hit], k: int) -> list[Hit]:
        out = ranked[:k]
        # Optionally reserve slots for articles: swap the lowest-ranked recitals/annexes for the
        # next-best articles further down, keeping rank order among what remains.
        is_art = lambda h: h.chunk.get("kind") == "article"  # noqa: E731
        spare = [h for h in ranked[k:] if is_art(h)]
        while sum(map(is_art, out)) < min(self.min_articles, k) and spare:
            drop = max((i for i, h in enumerate(out) if not is_art(h)), default=None)
            if drop is None:
                break
            out[drop] = spare.pop(0)
        return sorted(out, key=lambda h: ranked.index(h))


class HybridIndex:
    """Reciprocal rank fusion of keyword and vector rankings: score = sum 1 / (rrf_k + rank)."""

    def __init__(self, keyword: BM25Index, vector: VectorIndex, depth: int = 30, rrf_k: int = 60) -> None:
        self.keyword, self.vector, self.depth, self.rrf_k = keyword, vector, depth, rrf_k
        self.by_id = getattr(keyword, "by_id", {})

    def search(self, query: str, lang: str, k: int = 6) -> list[Hit]:
        keyword = self.keyword.search(query, lang, self.depth)
        try:
            vector = self.vector.search(query, lang, self.depth)
            self.degraded = False
        except Exception as exc:  # embeddings API down or out of quota: keyword search still works offline
            import httpx

            from copilot.llm import LLMError

            if not isinstance(exc, (LLMError, httpx.HTTPError)):
                raise
            log.warning("vector search unavailable (%s); keyword results only", str(exc)[:120])
            self.degraded = True
            return keyword[:k]
        fused: dict[str, float] = {}
        chunks: dict[str, dict] = {}
        for ranking in (keyword, vector):
            for rank, h in enumerate(ranking, 1):
                cid = h.chunk["chunk_id"]
                chunks[cid] = h.chunk
                fused[cid] = fused.get(cid, 0.0) + 1.0 / (self.rrf_k + rank)
        best = sorted(fused.items(), key=lambda kv: kv[1], reverse=True)[:k]
        return [Hit(chunks[cid], round(s, 5)) for cid, s in best]
