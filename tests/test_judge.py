import json

from copilot.answer import with_full_articles, with_opening_paragraphs
from copilot.judge import index_by_ref, judge_answer, provision_text
from copilot.llm import FakeLLM
from copilot.retrieval import Hit


def _art(doc, lang, n, p, text):
    return {"chunk_id": f"{doc}.{lang}.art{n}.{p}", "doc": doc, "lang": lang, "kind": "article", "article": n, "paragraph": p,
            "article_ref": f"AI Act Art. {n}", "ref": f"AI Act Art. {n}({p})", "header": f"AI Act — Article {n}", "text": text}


CHUNKS = [
    _art("aiact", "en", 50, 1, "1. Providers shall ensure that AI systems intended to interact directly with natural persons inform them."),
    _art("aiact", "en", 50, 2, "2. Providers of AI systems generating synthetic content shall mark the outputs."),
    _art("aiact", "en", 14, 1, "1. High-risk AI systems shall be designed so that they can be effectively overseen."),
]
BY_ID = {c["chunk_id"]: c for c in CHUNKS}


def test_opening_paragraph_added_for_later_paragraphs_only():
    hits = [Hit(BY_ID["aiact.en.art50.2"], 1.0), Hit(BY_ID["aiact.en.art14.1"], 0.9)]
    out = with_opening_paragraphs(hits, BY_ID)
    assert [h.chunk["chunk_id"] for h in out] == ["aiact.en.art50.2", "aiact.en.art14.1", "aiact.en.art50.1"]


def test_opening_paragraph_not_duplicated():
    hits = [Hit(BY_ID["aiact.en.art50.1"], 1.0), Hit(BY_ID["aiact.en.art50.2"], 0.9)]
    assert len(with_opening_paragraphs(hits, BY_ID)) == 2


def test_full_article_added_in_reading_order():
    # Retrieval finds Art. 50(2); the model must also see 50(1), before it, as the article reads.
    hits = [Hit(BY_ID["aiact.en.art50.2"], 1.0), Hit(BY_ID["aiact.en.art14.1"], 0.9)]
    out = with_full_articles(hits, BY_ID)
    assert [h.chunk["chunk_id"] for h in out] == ["aiact.en.art50.1", "aiact.en.art50.2", "aiact.en.art14.1"]


def test_full_article_is_all_or_nothing_within_the_budget():
    # Half an article is the failure this fixes, so an article that does not fit is left as retrieved.
    hits = [Hit(BY_ID["aiact.en.art50.2"], 1.0), Hit(BY_ID["aiact.en.art14.1"], 0.9)]
    out = with_full_articles(hits, BY_ID, budget=10)
    assert [h.chunk["chunk_id"] for h in out] == ["aiact.en.art50.2", "aiact.en.art14.1"]


def test_full_article_stops_at_max_articles_and_keeps_other_languages_out():
    by_id = BY_ID | {"aiact.fr.art50.1": _art("aiact", "fr", 50, 1, "1. Les fournisseurs veillent à informer.")}
    by_id["aiact.en.art14.2"] = _art("aiact", "en", 14, 2, "2. Human oversight shall aim to prevent risks.")
    hits = [Hit(BY_ID["aiact.en.art50.2"], 1.0), Hit(BY_ID["aiact.en.art14.1"], 0.9)]
    out = with_full_articles(hits, by_id, max_articles=1)
    assert [h.chunk["chunk_id"] for h in out] == ["aiact.en.art50.1", "aiact.en.art50.2", "aiact.en.art14.1"]


def test_provision_text_is_ordered_full_article():
    text = provision_text(["AI Act Art. 50"], "en", index_by_ref(CHUNKS))
    assert text.index("1. Providers") < text.index("2. Providers")


def _judge(reply: dict):
    return FakeLLM(lambda m: json.dumps(reply))


def test_contradicted_claim_is_recorded_but_does_not_override_the_verdict():
    llm = _judge({"verdict": "partially_correct", "rationale": "minor error", "contradicted_claim": "sanctions apply from 2026"})
    out = judge_answer(question="q", answer="a", status="verified", qtype="answerable", provision="p", reference_answer=None, llm=llm)
    assert out["verdict"] == "partially_correct" and out["contradicted_claim"] == "sanctions apply from 2026"


def test_null_string_contradiction_is_ignored():
    llm = _judge({"verdict": "correct", "rationale": "ok", "contradicted_claim": "null"})
    out = judge_answer(question="q", answer="a", status="verified", qtype="answerable", provision="p", reference_answer=None, llm=llm)
    assert out["verdict"] == "correct" and out["contradicted_claim"] is None


def test_refusals_and_errors_skip_the_judge():
    llm = _judge({"verdict": "correct"})
    for status, verdict in (("refused", "refused"), ("unverified", "refused"), ("error", "error"), ("unavailable", "error")):
        out = judge_answer(question="q", answer="a", status=status, qtype="answerable", provision="p", reference_answer=None, llm=llm)
        assert out["verdict"] == verdict and not out["judged"]
    assert llm.calls == []


def test_false_premise_rule_and_reference_reach_the_judge():
    llm = _judge({"verdict": "correct", "contradicted_claim": None})
    judge_answer(question="q", answer="a", status="verified", qtype="false_premise", provision="p", reference_answer="ref", llm=llm)
    system, user = llm.calls[0][0]["content"], llm.calls[0][1]["content"]
    assert "FALSE PREMISE" in system and "REFERENCE ANSWER" in user


def test_invalid_verdict_is_an_error():
    out = judge_answer(question="q", answer="a", status="verified", qtype="answerable", provision="p",
                       reference_answer=None, llm=_judge({"verdict": "great"}))
    assert out["verdict"] == "error"
