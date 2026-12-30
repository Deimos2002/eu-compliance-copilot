"""The article picker reads the tables of contents, and each AI Act source says from when it applies."""
import datetime as dt
import json

import pytest

from copilot import dates
from copilot.answer import answer_question, with_located
from copilot.config import CHUNKS
from copilot.llm import FakeLLM, LLMError
from copilot.locate import MAX_PICKS, pick
from copilot.retrieval import BM25Index, Hit


def _chunk(ref, title, text, doc="gdpr", kind="article", n=1):
    return {"chunk_id": f"{doc}.en.{ref.rpartition(' ')[2]}.{n}", "doc": doc, "lang": "en", "kind": kind, "paragraph": None,
            "ref": ref, "article_ref": ref, "header": f"{doc} — {ref}: {title}", "text": text}


CHILD = _chunk("GDPR Art. 8", "Conditions applicable to child's consent in relation to information society services",
               "The controller shall make reasonable efforts to verify that consent is given by the holder of parental "
               "responsibility over the child, taking into consideration available technology.")
CONSENT = _chunk("GDPR Art. 7", "Conditions for consent", "Where processing is based on consent, the controller shall "
                 "be able to demonstrate that the data subject has consented to processing of personal data.")
INDEX = BM25Index([CONSENT, CHILD])


def _llm(picks):
    def respond(messages):
        if messages[1]["content"].startswith("CONTENTS:"):
            return json.dumps({"provisions": picks})
        source = messages[-1]["content"].split("[S1]", 1)[1]
        assert "holder of parental" in source.split("[S2]")[0]  # the picked article leads the sources
        return json.dumps({"status": "answered", "answer": "Make reasonable efforts to verify it.", "citations": [
            {"source": "S1", "quote": "make reasonable efforts to verify that consent is given"}]})
    return FakeLLM(respond)


def test_picked_article_leads_the_sources():
    res = answer_question("How is consent verified?", index=INDEX, llm=_llm(["GDPR Art. 8"]), lang="en", k=1)
    assert res.status == "verified" and res.citations[0]["ref"] == "GDPR Art. 8"


def test_shared_search_preserves_both_depths(monkeypatch):
    from copilot.retrieval import DiverseIndex

    calls = []

    def search(query, lang, k):
        calls.append(k)
        return [Hit(CONSENT, 1), Hit(CHILD, 0.5)][:k]

    monkeypatch.setattr(INDEX, "search", search)
    llm = FakeLLM(lambda _: "{}")
    result = answer_question("child consent", index=DiverseIndex(INDEX, depth=1), k=1, lang="en", llm=llm)
    assert len(calls) == 1
    assert "GDPR Art. 8:" in llm.calls[0][1]["content"]
    assert [s["ref"] for s in result.sources] == ["GDPR Art. 7"]


@pytest.mark.parametrize("reply, expected", [
    ('{"provisions": ["GDPR Art. 8", "GDPR Art. 999", "GDPR Art. 8"]}', ["GDPR Art. 8"]),  # not in the list, repeated
    ('{"provisions": ["GDPR Art. 8: Conditions applicable to child\'s consent"]}', ["GDPR Art. 8"]),  # gpt-5-mini
    ('{"provisions": "GDPR Art. 8"}', []), ('{"provisions": [["GDPR Art. 8"]]}', []), ("[]", []), ("not json", []),
])
def test_pick_keeps_only_listed_provisions(reply, expected):
    assert pick("child consent", INDEX, "en", FakeLLM(lambda m: reply)) == expected


def test_pick_survives_a_model_failure():
    def down(_messages):
        raise LLMError("quota")
    assert pick("child consent", INDEX, "en", FakeLLM(down)) == []


def test_annexes_are_added_whole_and_nothing_twice():
    parts = [_chunk("AI Act Annex III", "High-risk AI systems", f"part {n}", "aiact", "annex", n) for n in (1, 2)]
    by_id = {c["chunk_id"]: c for c in (*parts, CONSENT)}
    hits = with_located([Hit(parts[1], 1.0), Hit(CONSENT, 0.5)], by_id, ["AI Act Annex III"], "en")
    assert [h.chunk for h in hits] == [*parts, CONSENT] and MAX_PICKS >= 1


@pytest.mark.parametrize("ref, start", [
    ("AI Act Art. 4", "2 February 2025"), ("AI Act Art. 4a(1)", "27 July 2026"), ("AI Act Art. 6(5)", "2 August 2026"),
    ("AI Act Art. 26(1)", "2 December 2027 for Annex III systems, 2 August 2028 for Annex I systems"),
    ("AI Act Art. 40", "2 August 2026"), ("AI Act Art. 53(1)", "2 August 2025"), ("AI Act Art. 73(2)", "2 August 2026"),
    ("AI Act Art. 78", "2 August 2025"), ("AI Act Art. 99(1)", "2 August 2025"), ("AI Act Art. 101", "2 August 2026"),
    ("AI Act Art. 105", "27 July 2026"), ("AI Act Art. 113", None), ("AI Act Annex III", None), ("GDPR Art. 8", None),
])
def test_applies_from_follows_article_113(ref, start):
    assert dates.applies_from({"ref": ref}) == start
    assert start is None or set(dates.find_dates(start)) <= {m.date for m in dates.MILESTONES}


def test_schedule_lines_for_articles_78_and_102_to_110_are_not_flagged():
    answer = ("- High-risk systems of Annex III: 2 December 2027.\n- Chapter V and Art. 78: 2 August 2025.\n"
              "- Articles 102 to 110: 27 July 2026.")
    assert dates.check_answer(answer) == []


def test_a_slip_in_a_long_quote_keeps_only_its_verbatim_part():
    from copilot.verify import check_citation
    src = {"S1": CHILD}
    c = check_citation("S1", "The controller shall make reasonable efforts to verify that consent is given by the holder of "
                       "parental responsibility over the child, using the technology it has", src)
    assert c.valid and c.reason == "trimmed" and c.quote in CHILD["text"]
    assert c.quote.endswith("over the child,") and "using" not in c.quote  # the model's own words are never shown
    for invented in ("The controller shall make reasonable efforts to check the identity card of every parent and child",
                     "Consent is given by the holder of a bank account over the child"):
        assert check_citation("S1", invented, src).reason == "quote_not_in_source"
    llm = FakeLLM(lambda m: json.dumps({"status": "answered", "answer": "Verify it.", "citations": [
        {"source": "S1", "quote": CHILD["text"][:120] + " wrong ending"}]}))
    res = answer_question("How is consent verified?", index=BM25Index([CHILD]), llm=llm, lang="en")
    assert res.status == "partially_verified" and res.citations


def test_a_label_left_empty_by_the_formatting_loses_its_colon():
    from copilot.answer import without_bracket_refs
    assert without_bracket_refs("- Public bodies, except courts: (Art. 37(1)(a)).") == "- Public bodies, except courts."
    # Live, 25 Dec 2026: every line of an answer ended on a colon.
    assert without_bracket_refs("- Assign oversight: (Art. 26(2))\n- Keep logs: (Art. 26(6)) (Art. 19)") == "- Assign oversight.\n- Keep logs."
    for heading in ("Before you sign:\n- Check it.", "Duties: (Art. 26)\n- Keep logs.", "- Duties: (Art. 26)\n  - Keep logs."):
        assert without_bracket_refs(heading) == heading.replace(" (Art. 26)", "")


def test_only_provisions_near_the_question_and_the_core_ones_are_listed():
    far = _chunk("GDPR Art. 90", "Obligations of secrecy", "professional secrecy")
    core = _chunk("GDPR Art. 6", "Lawfulness of processing", "lawful bases")
    llm = FakeLLM(lambda m: "{}")
    pick("child consent", BM25Index([CHILD, far, core]), "en", llm)
    listing = llm.calls[0][1]["content"]
    assert "GDPR Art. 8:" in listing and "GDPR Art. 6:" in listing and "GDPR Art. 90" not in listing


@pytest.mark.parametrize("question, lang, chunk, sent", [
    ("What rules apply to consent on websites in the US?", "en", CHILD, ()),
    ("What must we do about a child's consent?", "en", CHILD, ("Before go-live",)),
    ("Que doit-on faire pour le consentement ?", "fr", CHILD | {"lang": "fr", "text": "Le consentement."}, ("Before go-live",)),
    ("What must a notification contain?", "en", _chunk("GDPR Art. 33", "Notification", "notification contain"), ("contain it, fitted",)),
    ("What does human oversight mean?", "en", _chunk("AI Act Art. 14", "Human oversight", "human oversight", "aiact"), ("Article 113 (as",)),
    ("From when does human oversight apply?", "en", _chunk("AI Act Art. 14", "Human oversight", "human oversight", "aiact"),
     ("Article 113 (as", "An AMENDMENTS note")),
])
def test_rules_are_sent_only_with_the_questions_they_are_about(question, lang, chunk, sent):
    llm = FakeLLM(lambda m: json.dumps({"status": "insufficient_sources", "answer": "No."}))
    answer_question(question, index=BM25Index([chunk]), llm=llm, lang=lang)
    system, user = (m["content"] for m in llm.calls[-1])
    for rule in ("Before go-live", "contain it, fitted", "Article 113 (as", "An AMENDMENTS note"):
        assert (rule in system) == (rule in sent), rule
    assert ("AMENDMENTS (Regulation" in user) == ("An AMENDMENTS note" in sent)


def test_answers_think_a_little_and_helper_calls_do_not(monkeypatch):
    from copilot.llm import OpenAICompatLLM, from_env
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "k")
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://example.openai.azure.com")
    for k in ("OPENAI_REASONING_EFFORT", "LLM_DAILY_TOKENS", "LLM_FALLBACK_PROVIDER", "HELPER_PROVIDER"):
        monkeypatch.setenv(k, "")
    monkeypatch.setenv("LLM_PROVIDER", "azure")
    monkeypatch.setenv("LLM_MODEL", "gpt-5-mini")
    answer, helper = from_env("answer"), from_env("helper")
    assert isinstance(answer, OpenAICompatLLM) and (answer.effort, helper.effort) == ("low", None)  # type: ignore[attr-defined]


def test_right_dates_are_not_flagged():
    """gpt-5-mini, 2026-12-25: correct dates were "corrected" with the dates of other provisions."""
    incident = "Providers of high-risk AI systems report serious incidents within 15 days. (Applies from 2 August 2026.)"
    assert dates.check_answer(incident, {dt.date(2026, 8, 2)}) == []  # Art. 73 is cited
    assert dates.check_answer(incident)  # nothing cited applies from then: still flagged
    assert dates.check_answer("The high-risk duties apply from 2 August 2026.", {dt.date(2026, 8, 2)})  # names its topic
    assert dates.check_answer("Le règlement entre en vigueur vingt jours après sa publication et s'applique en grande "
                              "partie à partir du 2 août 2026. Certaines dispositions s'appliquent à partir du 2 décembre 2026.") == []
    assert dates.check_answer("The AI Act entered into force on 2 August 2026.")


def test_credit_scoring_and_insurance_bring_art_27_with_the_text_it_points_to():
    """25 Dec 2026: Art. 27 names "points 5(b) and (c)" only by number, and a bank was told it is exempt."""
    from copilot.answer import with_linked_provisions
    from copilot.retrieval import Hit
    a26, a27 = _chunk("AI Act Art. 26", "Deployers", "x", "aiact"), _chunk("AI Act Art. 27", "Impact assessment", "x", "aiact") | {"paragraph": 1}
    p5 = _chunk("AI Act Annex III", "High-risk", "5. creditworthiness", "aiact") | {"kind": "annex", "article": None, "paragraph": 4}
    by_id = {c["chunk_id"]: c for c in (a26, a27, p5)}
    refs = lambda q, *hits: [h.chunk["article_ref"] for h in with_linked_provisions([Hit(c, 1.0) for c in hits], by_id, q)]  # noqa: E731
    both = {"AI Act Art. 26", "AI Act Art. 27", "AI Act Annex III"}
    assert set(refs("We are a bank and want to score loan applicants", a26)) == both
    assert set(refs("Notre banque veut noter les demandes de crédit", a26)) == both
    assert set(refs("Who needs a rights impact assessment?", a27)) == {"AI Act Art. 27", "AI Act Annex III"}
    assert refs("We want to rank job applicants", a26) == ["AI Act Art. 26"]


@pytest.mark.skipif(not CHUNKS.exists(), reason="run `python -m copilot.ingest` first")
def test_the_linked_annex_passage_is_the_one_on_credit_and_insurance():
    from copilot.answer import _POINT_5
    from copilot.lakehouse import read_chunks
    found = {c["lang"]: c["text"] for c in read_chunks(CHUNKS) if (c["article_ref"], c["paragraph"]) == _POINT_5}
    assert "creditworthiness" in found["en"] and "insurance" in found["en"] and "solvabilité" in found["fr"]
