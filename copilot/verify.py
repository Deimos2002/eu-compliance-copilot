"""Deterministic citation verification: the evidence-ledger rule.

A citation is valid only if (1) it points at a source that was actually retrieved for this
question, and (2) its quote appears verbatim in that source (modulo whitespace, typographic
quotes and case; "..." elisions allowed between verbatim fragments). No model is involved.

Models decorate quotes: Markdown bold, and editorial insertions in square brackets ("This obligation [to mark
content] shall not apply ..."). Both are removed before matching, and the quote that is kept and shown is
rebuilt from the verbatim fragments only, joined by "…" where text was skipped: the model's own words never
end up inside a verified quotation.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

MIN_QUOTE_WORDS = 5
_QUOTES = str.maketrans({"’": "'", "‘": "'", "`": "'", "“": '"', "”": '"', "«": '"', "»": '"', " ": " "})
# Hyphen lookalikes (GPT models write "well‑informed" with U+2011; NFKC turns it into U+2010): all become "-".
_QUOTES.update({ord(c): "-" for c in "‐‑‒−"})
_ELISION = re.compile(r"\s*(?:\[[^\]]*\]|\.\.\.|…)\s*")  # [...], [editorial insertion], ..., …
_EMPHASIS = re.compile(r"\*\*|__|(?<!\w)\*(?=\S)|(?<=\S)\*(?!\w)")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_QUOTES)
    text = re.sub(r'\s*"\s*', '"', text)  # EUR-Lex French text puts spaces inside « » quotes
    return re.sub(r"\s+", " ", text).strip().casefold()


@dataclass
class CitationCheck:
    label: str
    quote: str
    valid: bool
    reason: str
    chunk_id: str | None = None
    ref: str | None = None


def check_citation(label: str, quote: str, sources: dict[str, dict]) -> CitationCheck:
    chunk = sources.get(label)
    if chunk is None:
        return CitationCheck(label, quote, False, "unknown_source")
    base = CitationCheck(label, quote, False, "", chunk["chunk_id"], chunk["ref"])
    fragments = [f for f in _ELISION.split(_EMPHASIS.sub("", quote or "")) if f.strip(" .;,:\"'")]
    if sum(len(f.split()) for f in fragments) < MIN_QUOTE_WORDS:
        base.reason = "quote_too_short"
        return base
    text = " ".join(chunk["text"].split())
    haystack = normalize(text)
    # Normalisation that changes lengths (e.g. spaces inside « ») leaves no exact mapping back to the source.
    source: str | None = text if len(haystack) == len(text) else None
    pos, spans = 0, []
    for frag in fragments:
        needle = normalize(frag).strip(" .;,:\"'")
        idx = haystack.find(needle, pos)
        if idx < 0:
            base.reason = "quote_not_in_source"
            return base
        spans.append((idx, idx + len(needle)))
        pos = idx + len(needle)
    if source is not None:  # the verified quote, rebuilt from the official text itself
        parts = [source[spans[0][0]:spans[0][1]]]
        for (_, end), (start, stop) in zip(spans, spans[1:], strict=False):
            parts.append((" " if source[end:start].strip() == "" else " … ") + source[start:stop])
        base.quote = "".join(parts)
    else:  # still drop the decoration: the verified fragments only
        base.quote = " … ".join(" ".join(f.split()) for f in fragments)
    base.valid, base.reason = True, "ok"
    return base


def check_citations(citations: list[dict], sources: dict[str, dict]) -> list[CitationCheck]:
    out = []
    for c in citations or []:
        if not isinstance(c, dict):
            continue
        label = str(c.get("source") or c.get("id") or "").strip().strip("[]")
        out.append(check_citation(label, str(c.get("quote") or ""), sources))
    return out
