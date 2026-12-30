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
from difflib import SequenceMatcher

MIN_QUOTE_WORDS = 5
# A long quote with a slip in it ("trimmed"): its longest verbatim run is kept when it has this many words and makes up
# this share of the quote. The answer is still shown as partially verified only.
MIN_RUN_WORDS, MIN_RUN_SHARE = 10, 0.4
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


def verbatim_run(quote: str, text: str) -> tuple[int, int] | None:
    """(start, end) in ``text`` of the longest run of the quote's words found there, None if it is too short."""
    words = list(re.finditer(r"\S+", text))
    clean = lambda w: normalize(w).strip(" .;,:()\"'")  # noqa: E731
    asked, found = [clean(w) for w in _EMPHASIS.sub("", quote).split()], [clean(w[0]) for w in words]
    m = SequenceMatcher(None, asked, found, autojunk=False).find_longest_match()
    if m.size < max(MIN_RUN_WORDS, MIN_RUN_SHARE * len(asked)):
        return None
    return words[m.b].start(), words[m.b + m.size - 1].end()


def check_citation(label: str, quote: str, sources: dict[str, dict]) -> CitationCheck:
    chunk = sources.get(label)
    if chunk is None:
        return CitationCheck(label, quote, False, "unknown_source")
    base = CitationCheck(label, quote, False, "", chunk["chunk_id"], chunk["ref"])
    # A full passage copied by the server can contain literal brackets or ellipses.
    # Keep it intact and avoid assigning a single point to a whole annex window.
    if quote == chunk["text"] and len(quote.split()) >= MIN_QUOTE_WORDS:
        base.valid, base.reason = True, "ok"
        return base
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
            run = verbatim_run(quote, text)
            base.reason = "trimmed" if run else "quote_not_in_source"
            if run:
                base.valid, base.quote = True, text[run[0]:run[1]]
                if chunk.get("kind") == "annex":
                    base.ref = annex_ref(chunk["ref"], normalize(text[:run[0]]))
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
    if chunk.get("kind") == "annex":
        start = spans[0][0]
        # A quote that opens on the point's own heading ("4. Employment ...: (a) ...") carries its point.
        lead = ANNEX_LEAD if re.match(r"\d{1,2}\. ", haystack[start:start + 4]) else 0
        base.ref = annex_ref(chunk["ref"], haystack[:start + lead])
    return base


# Annex points: "4. Employment, workers' management ..." then "(a) AI systems intended ..." (French: "a) systèmes").
_POINT = re.compile(r"(?:^|\s)(\d{1,2})\. ?(?=\w|$)")
_LETTER = re.compile(r"(?:^|\s)\(?([a-z])\) ")


ANNEX_LEAD = 80  # how far into a quote that opens on a point heading to look for its lettered item


def annex_ref(ref: str, before: str) -> str:
    """"AI Act Annex III" -> "AI Act Annex III, point 4(a)": the point (and lettered item) the quote sits in, from
    the text of the chunk up to the quote. An annex chunk holds several points, so the bare annex is a weak label.
    Unchanged when no numbered point precedes the quote."""
    points = list(_POINT.finditer(before))
    if not points:
        return ref
    letters = list(_LETTER.finditer(before, points[-1].end()))
    return f"{ref}, point {points[-1].group(1)}" + (f"({letters[-1].group(1)})" if letters else "")


def check_citations(citations: list[dict], sources: dict[str, dict]) -> list[CitationCheck]:
    out = []
    for c in citations or []:
        if not isinstance(c, dict):
            continue
        label = str(c.get("source") or c.get("id") or "").strip().strip("[]")
        out.append(check_citation(label, str(c.get("quote") or ""), sources))
    return out
