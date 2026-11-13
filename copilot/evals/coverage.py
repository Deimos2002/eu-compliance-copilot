"""Context coverage: how often the whole gold article reaches the model, and what that costs in context size.

    python -m copilot.evals.coverage [--retriever bm25_div] [--dataset draft|claimrag]

hit@k and MRR say whether the right article was *found*. An answer that lists "every case" also needs the rest
of that article in front of the model, which is what this measures, with and without whole-article context.
No model call and, with a bm25 retriever, no API key.
"""
from __future__ import annotations

import argparse
import statistics

from copilot.answer import with_full_articles, with_opening_paragraphs
from copilot.evals.dataset import load
from copilot.index import KINDS, build_index


def measure(index, questions: list[dict], full_articles: bool) -> dict:
    by_article: dict[tuple[str, str], set[str]] = {}
    for c in index.by_id.values():
        if c.get("kind") == "article":
            by_article.setdefault((c["lang"], c["article_ref"]), set()).add(c["chunk_id"])
    complete, sizes = [], []
    for q in questions:
        gold = set().union(*(by_article.get((q["lang"], ref), set()) for ref in q.get("gold_refs") or []))
        if not gold:
            continue
        hits = with_opening_paragraphs(index.search(q["question"], q["lang"], 6), index.by_id)
        if full_articles:
            hits = with_full_articles(hits, index.by_id)
        complete.append(gold <= {h.chunk["chunk_id"] for h in hits})
        sizes.append(sum(len(h.chunk["text"]) for h in hits))
    return {"n": len(complete), "gold_article_complete": round(sum(complete) / max(1, len(complete)), 3),
            "mean_context_chars": round(statistics.mean(sizes)) if sizes else 0}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--retriever", choices=KINDS, default="bm25_div")
    ap.add_argument("--dataset", choices=("draft", "claimrag"), default="draft")
    args = ap.parse_args()
    index, questions = build_index(args.retriever), load(args.dataset)
    for label, on in (("paragraphs only", False), ("whole articles", True)):
        print(label, measure(index, questions, on))


if __name__ == "__main__":
    main()
