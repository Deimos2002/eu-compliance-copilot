"""Import the expert-validated GDPR questions of ClaimRAG-LAW into our question format.

    python -m copilot.evals.import_claimrag

Source: SNTSVV/ClaimRAG-LAW (Hugging Face), GDPR-RAG-LAW.json, CC BY 4.0, research use.
Das et al., "Fine-grained Claim-level RAG Benchmark for Law", arXiv:2605.21071.

Each item carries its gold passage (article title + paragraph). The gold article is derived
deterministically: exact title match against the official EUR-Lex article titles, confirmed by
the passage text appearing in that article. Items that don't map cleanly, and questions that
only make sense next to their passage ("according to this provision..."), are excluded and
reported, never guessed.
"""
from __future__ import annotations

import json
import re
from collections import Counter

from copilot.config import CHUNKS, DATA, EVAL_DIR
from copilot.lakehouse import read_chunks
from copilot.verify import normalize

SRC = DATA / "external" / "claimrag" / "GDPR-RAG-LAW.json"
OUT = EVAL_DIR / "claimrag_gdpr.jsonl"
SOURCE = "ClaimRAG-LAW GDPR-RAG (SNTSVV, CC BY 4.0, arXiv:2605.21071)"
_CONTEXT_DEPENDENT = re.compile(
    r"\b(this|the above|the given|the provided|the following|the mentioned|said) "
    r"(provision|article|paragraph|section|clause|text|passage|excerpt|chunk)s?\b",
    re.I,
)
# Passages start with one or two headings: "**Title**", "### Title", optionally preceded by "Article N".
_HEADING = re.compile(r"^\s*(?:\*\*(.+?)\*\*|#{1,6}\s+([^\n]+)|(Article\s+\d+)\s*\n)", re.S)
_MARKDOWN = re.compile(r"(^|\s)[*#]+\s+")


def split_passage(passage: str) -> tuple[int | None, str, str]:
    """-> (article number if stated, title, body) for a ClaimRAG passage."""
    number, title, rest = None, "", passage
    while True:
        m = _HEADING.match(rest)
        if not m:
            break
        text = (m.group(1) or m.group(2) or m.group(3)).strip()
        num = re.fullmatch(r"Article\s+(\d+)", text)
        if num:
            number = int(num.group(1))
        else:
            title = text
        rest = rest[m.end():]
    return number, title, _MARKDOWN.sub(" ", rest)


def _articles() -> dict[str, list[dict]]:
    """EN GDPR articles: normalized title -> {ref, text}."""
    arts: dict[str, dict] = {}
    for c in read_chunks(CHUNKS):
        if c["doc"] == "gdpr" and c["lang"] == "en" and c["kind"] == "article":
            a = arts.setdefault(c["article_ref"], {"ref": c["article_ref"], "title": c["title"], "text": ""})
            a["text"] += " " + c["text"]
    by_title: dict[str, list[dict]] = {}
    for a in arts.values():
        by_title.setdefault(normalize(a["title"]), []).append(a)
    return by_title


def _passage_in(body: str, article_text: str) -> bool:
    """True if a leading slice of the passage body occurs verbatim in the article."""
    body_n, art_n = normalize(body), normalize(article_text)
    body_n = re.sub(r"^\d+\.\s*", "", body_n)  # drop the paragraph number
    probe = body_n[:80].strip()
    return bool(probe) and probe in art_n


def main() -> None:
    raw = json.loads(SRC.read_text(encoding="utf-8"))
    items = raw if isinstance(raw, list) else next(iter(raw.values()))
    by_title = _articles()
    out: list[dict] = []
    excluded: Counter[str] = Counter()

    for it in items:
        q = it["query"].strip()
        number, title, body = split_passage(it["relevant_chunk"])
        if not title:
            excluded["no_title_in_passage"] += 1
            continue
        candidates = [
            a
            for a in by_title.get(normalize(title), [])
            if _passage_in(body, a["text"]) and (number is None or a["ref"] == f"GDPR Art. {number}")
        ]
        if len(candidates) != 1:
            excluded["title_or_text_not_matched" if not candidates else "ambiguous_article"] += 1
            continue
        if _CONTEXT_DEPENDENT.search(q):
            excluded["context_dependent_question"] += 1
            continue
        art = candidates[0]
        qtype = "false_premise" if it.get("question_category") == "False Premise" else "answerable"
        out.append(
            {
                "id": f"cr{int(it['query_id']):03d}",
                "lang": "en",
                "slice": "claimrag_gdpr",
                "type": qtype,
                "question": q,
                "gold_refs": [art["ref"]],
                "title_hints": [art["title"].lower()],
                "expected": "correct_premise" if qtype == "false_premise" else "answer",
                "reference_answer": it.get("gt_answer", ""),
                "answer_correctness": it.get("answer_correctness"),
                "persona": it.get("persona"),
                "category": it.get("question_category"),
                "source": SOURCE,
            }
        )

    OUT.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in out) + "\n", encoding="utf-8")
    print(f"source items: {len(items)}")
    print(f"imported: {len(out)} -> {OUT}")
    print(f"excluded: {dict(excluded)}")
    print(f"types: {dict(Counter(r['type'] for r in out))}")
    print(f"distinct gold articles: {len({r['gold_refs'][0] for r in out})}")


if __name__ == "__main__":
    main()
