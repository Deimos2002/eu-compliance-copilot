"""Pick the provisions that answer a question from the titles of those a wide search finds.

Search ranks passages by shared words and by meaning, and misses an article whose text uses other words than the
question ("verification of consent for children" never reached GDPR Art. 8). A model reading the list of titles
does not. It only chooses from that list: the text it leads to, and every quotation, still comes from the corpus.
"""
from __future__ import annotations

import json

from copilot.llm import LLM, LLMError

MAX_PICKS = 4
SHORTLIST = 60  # passages searched for the titles to list (about 30 articles, an eighth of the tokens of all titles)
CORE = {"GDPR Art. 4", "GDPR Art. 6", "AI Act Art. 3"}  # definitions, lawful bases: questions rarely use their words
SYSTEM = """You are given titles of provisions of the EU GDPR and AI Act, then a question. Choose the provisions whose
text must be read to answer it completely: the rule itself first, then the provisions that set its conditions,
exceptions or procedure. Leave out the articles of definitions unless the question asks what a term means
or whether someone has a role the law defines ("are we a provider?"). Choose at
most {n}, the fewest that suffice, only from the list, most important first. Choose none when the question is not about
these regulations.
Return only JSON, with references and no titles: {{"provisions": ["GDPR Art. 17"]}}"""


def contents(by_id: dict, lang: str) -> dict[str, str]:
    """{"GDPR Art. 8": "Conditions applicable to child's consent ..."} for the articles and annexes, in order."""
    return {c["article_ref"]: c["header"].partition(": ")[2] or c["header"] for c in by_id.values()
            if c["lang"] == lang and c.get("kind") in ("article", "annex") and c.get("article_ref")}


def pick(question: str, index, lang: str, llm: LLM, ranking: list | None = None) -> list[str]:
    """Article references ("GDPR Art. 8"), most important first; empty on any failure (search still answers)."""
    try:
        if ranking is None:
            ranking = getattr(index, "base", index).search(question, lang, SHORTLIST)
        near = {h.chunk.get("article_ref") for h in ranking[:SHORTLIST]}
        toc = {ref: title for ref, title in contents(index.by_id, lang).items() if ref in near or ref in CORE}
        listing = "\n".join(f"{ref}: {title}" for ref, title in toc.items())
        comp = llm.complete([{"role": "system", "content": SYSTEM.format(n=MAX_PICKS)},
                             {"role": "user", "content": f"CONTENTS:\n{listing}\n\nQUESTION: {question}"}],
                            max_tokens=1000)
        picks = json.loads(comp.text).get("provisions")
    except (LLMError, ValueError, AttributeError):
        return []
    if not isinstance(picks, list):
        return []
    refs = (str(p).partition(":")[0].strip() for p in picks)  # the model sometimes copies the title too
    return [p for p in dict.fromkeys(refs) if p in toc][:MAX_PICKS]
