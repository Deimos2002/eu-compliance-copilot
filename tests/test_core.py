import json
from collections import Counter, defaultdict

import pytest
from fastapi.testclient import TestClient

from copilot.answer import (
    answer_question,
    answer_text,
    article_refs,
    closed_book,
    grounding_issue,
    parse_json,
    with_quoted_list,
)
from copilot.api import create_app
from copilot.config import CHUNKS
from copilot.evals import dataset
from copilot.ingest.eurlex import split_long
from copilot.lakehouse import read_chunks
from copilot.llm import FakeLLM
from copilot.retrieval import BM25Index, detect_lang, expand_query
from copilot.verify import check_citation, normalize

pytestmark = pytest.mark.skipif(not CHUNKS.exists(), reason="run `python -m copilot.ingest` first")


@pytest.fixture(scope="module")
def chunks():
    return read_chunks(CHUNKS)


@pytest.fixture(scope="module")
def index(chunks):
    return BM25Index(chunks)


# ---------------------------------------------------------------- corpus


def test_article_and_recital_counts(chunks):
    distinct = defaultdict(set)
    for c in chunks:
        if c["kind"] in ("article", "recital"):
            distinct[(c["doc"], c["lang"], c["kind"])].add(c["article_ref"])
    for lang in ("en", "fr"):
        assert len(distinct[("gdpr", lang, "article")]) == 99
        assert len(distinct[("aiact", lang, "article")]) == 119  # 113 + Art. 4a, 60a, 75a-d (Regulation 2026/1744)
        assert len(distinct[("gdpr", lang, "recital")]) == 173
        assert len(distinct[("aiact", lang, "recital")]) == 180


def test_chunks_are_bounded_and_referenced(chunks):
    assert max(len(c["text"]) for c in chunks) <= 2000
    ids = [c["chunk_id"] for c in chunks]
    assert len(ids) == len(set(ids))
    by_id = {c["chunk_id"]: c for c in chunks}
    assert by_id["gdpr.en.art17.1"]["ref"] == "GDPR Art. 17(1)"
    assert "erasure" in by_id["gdpr.en.art17.1"]["text"]
    assert by_id["gdpr.fr.art17.1"]["ref"] == "GDPR Art. 17(1)"


def test_split_long_respects_points():
    text = "Intro: " + " ".join(f"({i}) item number {i} " + "x" * 90 for i in range(1, 40))
    parts = split_long(text, 500)
    assert all(len(p) <= 500 for p in parts)
    assert all(p.startswith("(") for p in parts[1:])
    fr = "On entend par: " + " ".join(f"{i}) élément {i} " + "y" * 90 for i in range(1, 40))
    assert all(len(p) <= 500 for p in split_long(fr, 500))


# ---------------------------------------------------------------- golden set


@pytest.mark.parametrize("name", sorted(dataset.DATASETS))
def test_golden_refs_exist_and_titles_match(chunks, name):
    """Guards gold labels (hand-written or imported) against the official text, not against memory."""
    titles = {c["article_ref"]: c["title"].lower() for c in chunks if c["lang"] == "en" and c["kind"] == "article"}
    for q in dataset.load(name):
        for ref, hint in zip(q["gold_refs"], q["title_hints"], strict=True):
            assert ref in titles, f"{q['id']}: {ref} not in corpus"
            assert hint in titles[ref], f"{q['id']}: {ref} title is {titles[ref]!r}, expected {hint!r}"


def test_split_is_stable():
    assert dataset.split_of("q001") == dataset.split_of("q001")
    splits = Counter(q["split"] for q in dataset.load())
    assert splits["dev"] > 0 and splits["test"] > 0


# ---------------------------------------------------------------- retrieval


def test_detect_lang():
    assert detect_lang("Quelles pratiques d'IA sont interdites ?") == "fr"
    assert detect_lang("What does the right to data portability allow?") == "en"


def test_bm25_finds_breach_notification(index):
    refs = [h.chunk["article_ref"] for h in index.search("notify the supervisory authority of a personal data breach", "en", 3)]
    assert "GDPR Art. 33" in refs


@pytest.mark.parametrize("question, lang", [
    # Without the breach vocabulary, Art. 33 ranked 29th behind AI Act Art. 71 ("EU database") and GDPR Recital 23.
    ("A hacker stole our customer database with names and email addresses yesterday. What do we have to do under "
     "the GDPR?", "en"),
    ("Un pirate informatique a volé notre base clients avec noms et adresses e-mail hier. Que devons-nous faire "
     "selon le RGPD ?", "fr"),
])
def test_incident_wording_reaches_breach_articles(chunks, question, lang):
    from copilot.index import build_index

    refs = [h.chunk.get("article_ref") for h in build_index("bm25_div", chunks=chunks).search(question, lang, 6)]
    assert {"GDPR Art. 33", "GDPR Art. 34"} <= set(refs[:3])


def test_expand_query_only_for_incidents():
    assert expand_query("Our CRM was hacked", "en").endswith("personal data breach notification supervisory "
                                                           "authority communication data subject")
    assert expand_query("When is a DPO required?", "en") == "When is a DPO required?"
    assert expand_query("Fuite de données clients", "fr").endswith("personne concernée")


# ---------------------------------------------------------------- verifier


def _src(text, cid="gdpr.en.art33.1", ref="GDPR Art. 33(1)"):
    return {"S1": {"chunk_id": cid, "ref": ref, "text": text}}


def test_verbatim_quote_passes_with_typography_differences():
    src = _src("In the case of a personal data breach, the controller shall without undue delay and, where feasible, not later than 72 hours after having become aware of it, notify the breach.")
    ok = check_citation("S1", "the controller shall without undue delay and, where feasible, not later than 72 hours", src)
    assert ok.valid and ok.reason == "ok"


def test_elided_quote_passes_only_in_order():
    src = _src("alpha beta gamma delta epsilon zeta eta theta iota kappa")
    assert check_citation("S1", "alpha beta gamma ... theta iota kappa", src).valid
    assert not check_citation("S1", "theta iota kappa ... alpha beta gamma", src).valid


def test_fabricated_and_paraphrased_quotes_fail():
    src = _src("the controller shall notify the personal data breach to the supervisory authority")
    assert check_citation("S9", "the controller shall notify the personal data breach", src).reason == "unknown_source"
    assert check_citation("S1", "controllers must inform the regulator within 30 days", src).reason == "quote_not_in_source"
    assert check_citation("S1", "the controller", src).reason == "quote_too_short"


def test_normalize_french_quotes():
    assert normalize("« droit à l'oubli »") == normalize('"droit à l’oubli"')


# ---------------------------------------------------------------- answer pipeline


def _fake_from_sources(status="answered", quote_from=1, bogus=False):
    def respond(messages):
        if messages[0]["content"].startswith("Review an EU law answer"):
            return '{"verdict":"supported","sources":{"L1":["S1"]}}'
        user = messages[-1]["content"]
        block = user.split(f"[S{quote_from}]", 1)[1].split("\n", 2)[1]
        quote = "invented words that never appear in any source text" if bogus else " ".join(block.split()[:12])
        return json.dumps({"status": status, "answer": "Réponse de test.", "citations": [{"source": f"S{quote_from}", "quote": quote}]})

    return FakeLLM(respond)


def test_answer_verified(index):
    res = answer_question("notification d'une violation de données à l'autorité de contrôle", index=index, llm=_fake_from_sources())
    assert res.lang == "fr" and res.status == "verified"
    assert res.citations and res.citations[0]["chunk_id"].startswith(("gdpr.fr", "aiact.fr"))
    assert res.disclosure.startswith("Vous échangez avec un système d'intelligence artificielle")


def test_answer_with_only_fabricated_quote_is_downgraded(index):
    res = answer_question("personal data breach notification", index=index, llm=_fake_from_sources(bogus=True))
    assert res.status == "unverified"
    assert res.answer.startswith("I could not verify")
    assert res.rejected[0]["reason"] == "quote_not_in_source"


_RCT23 = {"chunk_id": "gdpr.en.rct23", "doc": "gdpr", "kind": "recital", "lang": "en", "ref": "GDPR Recital 23",
          "header": "GDPR — Recital 23", "text": "In order to ensure that natural persons are not deprived of the "
          "protection to which they are entitled under this Regulation, the processing of personal data"}
_AIA71 = {"chunk_id": "aiact.en.art71.1", "doc": "aiact", "kind": "article", "lang": "en", "ref": "AI Act Art. 71(1)",
          "header": "AI Act — Article 71: EU database", "text": "The Commission shall, in collaboration with the "
          "Member States, set up and maintain an EU database containing information"}
_ART33 = {"chunk_id": "gdpr.en.art33.1", "doc": "gdpr", "kind": "article", "lang": "en", "ref": "GDPR Art. 33(1)",
          "header": "GDPR — Article 33: Notification of a personal data breach", "text": "In the case of a personal "
          "data breach, the controller shall without undue delay notify the personal data breach to the supervisory "
          "authority"}
BREACH_Q = "A hacker stole our customer database yesterday. What do we have to do under the GDPR?"


@pytest.mark.parametrize("question, cited, issue", [
    (BREACH_Q, [_RCT23, _AIA71], "recitals_only"),  # gpt-5-mini, 2026-12-09, keyword retrieval
    (BREACH_Q, [_AIA71], "other_regulation"),
    (BREACH_Q, [_RCT23, _ART33], None),
    ("Que faut-il faire selon le RGPD après une fuite ?", [_AIA71], "other_regulation"),
    ("Which AI systems must be registered under the AI Act?", [_AIA71], None),
    ("Quels systèmes enregistrer selon le règlement sur l'IA ?", [_RCT23], "other_regulation"),
    ("What must we do after a data breach?", [_AIA71], None),  # no regulation named: either one's articles count
    ("What must we do after a data breach?", [_RCT23], "recitals_only"),
])
def test_grounding_issue(question, cited, issue):
    assert grounding_issue(question, cited) == issue


def test_verbatim_quotes_from_unrelated_provisions_are_not_verified():
    index = BM25Index([_RCT23, _AIA71])
    quotes = {"S1": _RCT23["text"][:80], "S2": _AIA71["text"][:80]}
    llm = FakeLLM(lambda m: json.dumps({"status": "answered", "answer": "Notify the authority within 72 hours.",
                                        "citations": [{"source": s, "quote": q} for s, q in quotes.items()]}))
    res = answer_question(BREACH_Q, index=index, llm=llm, lang="en", full_articles=False, expand_opening=False)
    assert len(res.citations) == 2 and not res.rejected
    assert res.status == "partially_verified" and res.grounding_issue == "recitals_only"


def test_answer_refusal_passes_through(index):
    llm = FakeLLM(lambda m: json.dumps({"status": "insufficient_sources", "answer": "Not covered.", "citations": []}))
    res = answer_question("VAT rate for hosting services in France", index=index, llm=llm)
    assert res.status == "refused"


def test_closed_book_reference_normalization():
    llm = FakeLLM(lambda m: '```json\n{"status": "answered", "answer": "x", "references": ["RGPD, article 33(1)", "AI Act Art. 50", "GDPR Art. 33"]}\n```')
    out = closed_book("Délai de notification d'une violation ?", llm=llm)
    assert out["references"] == ["GDPR Art. 33", "AI Act Art. 50"]
    assert article_refs(["Règlement IA, article 5"]) == ["AI Act Art. 5"]
    assert parse_json('noise {"a": 1} tail') == {"a": 1}


# ---------------------------------------------------------------- API


def test_api_ask_and_health(index):
    client = TestClient(create_app(index=index, llm=_fake_from_sources()))
    assert client.get("/api/health").json()["status"] == "ok"
    assert "Compliance Copilot" in client.get("/").text
    r = client.post("/api/ask", json={"question": "personal data breach notification", "lang": "en"})
    assert r.status_code == 200 and r.json()["status"] == "verified"
    assert client.post("/api/ask", json={"question": "x"}).status_code == 422


def test_api_provision_returns_the_whole_article_in_order(index, chunks):
    client = TestClient(create_app(index=index, llm=_fake_from_sources()))
    body = client.get("/api/provision/aiact.en.art99.4").json()
    # Paragraph 6a was inserted by Regulation (EU) 2026/1744: it sorts right after 6.
    assert body["ref"] == "AI Act Art. 99" and [p["paragraph"] for p in body["parts"]] == [1, 2, 3, 4, 5, 6, 6, *range(7, 12)]
    assert body["parts"][6]["chunk_id"] == "aiact.en.art99.6a"
    # A long article without numbered paragraphs is stored as windows w1..w10: same order, same language.
    ids = [p["chunk_id"] for p in client.get("/api/provision/aiact.fr.art3.w2").json()["parts"]]
    assert ids == [f"aiact.fr.art3.w{i}" for i in range(1, len(ids) + 1)] and len(ids) >= 10
    assert client.get("/api/provision/nope").status_code == 404
    assert client.get("/fonts/source-serif-4.woff2").status_code == 200


def test_answer_text_keeps_content_outside_the_schema():
    # Real failure (AI Act Art. 5 test question): the list announced by "the following practices:" came back
    # in an extra key and was dropped, leaving an answer that ended on a colon.
    data = {
        "status": "answered",
        "answer": "Le règlement interdit les pratiques suivantes :",
        "détails": {"pratiques_interdites": [{"description": "Techniques subliminales"}, {"description": "Notation sociale"}]},
        "citations": [{"source": "S1", "quote": "x"}],
    }
    text = answer_text(data)
    assert "Techniques subliminales" in text and "Notation sociale" in text and "citations" not in text
    assert "**obligations**" in answer_text({"answer": {"obligations": ["a", "b"]}})
    assert answer_text({"answer": "plain"}) == "plain"


def test_dangling_colon_answer_lists_its_verified_quotes():
    # Real failure (AI Act Art. 14 test question): the answer was only "... notamment :" and the substance
    # was in the verified citations.
    cites = [{"quote": "Le contrôle humain vise à prévenir les risques", "ref": "AI Act Art. 14(2)"}]
    out = with_quoted_list("Exigences de contrôle humain, notamment :", cites)
    assert out.endswith("« Le contrôle humain vise à prévenir les risques » (AI Act Art. 14(2))")
    assert with_quoted_list("Une réponse complète.", cites) == "Une réponse complète."
    assert with_quoted_list("Intro :", []) == "Intro :"


# ---------------------------------------------------------------- conversations


def _conversational_llm(condensed):
    calls = []
    rag = _fake_from_sources()

    def respond(messages):
        calls.append(messages)
        if "standalone question" in messages[0]["content"]:
            return json.dumps({"question": condensed}) if condensed else "not json"
        return rag.respond(messages)

    return FakeLLM(respond), calls


def test_follow_up_is_condensed_and_conversation_is_context_only(index):
    from copilot.answer import answer_question as ask
    llm, calls = _conversational_llm("What administrative fines apply to infringements of the basic principles?")
    history = [{"role": "user", "content": "What are the basic principles for processing? Mail me at jane@x.eu"},
               {"role": "assistant", "content": "Lawfulness, fairness, transparency..."}]
    res = ask("And the fines?", index=index, llm=llm, lang="en", history=history)
    assert res.standalone_question.startswith("What administrative fines")
    assert any("Art. 83" in s["ref"] for s in res.sources)          # retrieval used the standalone question
    rag_user = calls[-1][-1]["content"]
    assert rag_user.startswith("CONVERSATION SO FAR (context only, not a source)")
    assert "jane@x.eu" not in json.dumps(calls)                       # history is redacted before any LLM call


def test_no_history_prompt_is_unchanged(index):
    from copilot.answer import answer_question as ask
    llm, calls = _conversational_llm("unused")
    ask("administrative fines for infringements", index=index, llm=llm, lang="en")
    assert len(calls) == 1 and calls[0][-1]["content"].startswith("SOURCES:")


def test_condense_failure_falls_back_to_previous_question(index):
    from copilot.answer import condense_question
    llm, _ = _conversational_llm(None)
    out = condense_question([{"role": "user", "content": "Right to erasure?"}], "exceptions?", llm)
    assert out == "Right to erasure? exceptions?"


def test_api_accepts_history(index):
    llm, _ = _conversational_llm("How quickly must a personal data breach be notified?")
    client = TestClient(create_app(index=index, llm=llm))
    r = client.post("/api/ask", json={"question": "and to whom?", "lang": "en",
                                      "history": [{"role": "user", "content": "data breach notification"}]})
    assert r.status_code == 200 and r.json()["standalone_question"]
    bad = client.post("/api/ask", json={"question": "ok?", "history": [{"role": "system", "content": "x"}]})
    assert bad.status_code == 422


# ---------------------------------------------------------------- free-tier outages


def _quota_exhausted(messages):
    from copilot.llm import LLMError
    raise LLMError('azure HTTP 429: {"message":"Requests rate limit exceeded"}')


def test_quota_exhausted_gives_extractive_answer(index):
    from copilot.answer import UNAVAILABLE
    res = answer_question("personal data breach notification to the supervisory authority", index=index,
                          llm=FakeLLM(_quota_exhausted), lang="en")
    assert res.status == "unavailable" and res.error_kind == "quota"
    assert res.answer == UNAVAILABLE["en"] and "429" not in res.answer          # no provider error leaked to users
    assert 1 <= len(res.extracts) <= 3 and all(e["text"] and e["ref"] for e in res.extracts)
    assert not res.citations                                                     # extracts are not claimed as verified quotes


def test_hybrid_search_falls_back_to_keywords_when_embeddings_fail(index):
    from copilot.llm import LLMError
    from copilot.retrieval import HybridIndex

    class DownVectors:
        def search(self, *a, **k):
            raise LLMError("azure embeddings HTTP 429: quota")

    hybrid = HybridIndex(index, DownVectors())
    hits = hybrid.search("right to erasure", "en", 5)
    assert hybrid.degraded and [h.chunk["chunk_id"] for h in hits] == [h.chunk["chunk_id"] for h in index.search("right to erasure", "en", 5)]


def test_api_answers_200_when_quota_is_exhausted(index):
    client = TestClient(create_app(index=index, llm=FakeLLM(_quota_exhausted)))
    r = client.post("/api/ask", json={"question": "data breach notification", "lang": "fr"})
    assert r.status_code == 200 and r.json()["status"] == "unavailable" and r.json()["extracts"]


def test_fast_fail_lowers_retry_budget_through_wrappers():
    from copilot.api import _fast_fail

    class Client:
        max_retries, max_backoff_s = 6, 60

    class Wrapper:
        def __init__(self, inner):
            self.base = inner

    emb = Client()
    vector = type("V", (), {})()
    vector.embedder = emb
    hybrid = type("H", (), {})()
    hybrid.vector = vector
    hybrid.keyword = None
    _fast_fail(Wrapper(hybrid))
    assert emb.max_retries == 2 and emb.max_backoff_s == 8.0


def test_extract_order_puts_opening_paragraph_and_articles_first():
    from copilot.answer import extract_order
    from copilot.retrieval import Hit

    def ch(ref, kind="article", p=None):
        return Hit({"chunk_id": ref, "article_ref": ref.split("(")[0], "kind": kind, "paragraph": p, "ref": ref}, 1.0)

    hits = [ch("Art. 33(2)", p=2), ch("Art. 34(1)", p=1), ch("Recital 86", "recital"), ch("Art. 33(1)", p=1)]
    assert [h.chunk["ref"] for h in extract_order(hits)] == ["Art. 33(1)", "Art. 33(2)", "Art. 34(1)", "Recital 86"]


def test_startup_warms_model_client_in_background(index, monkeypatch):
    """After a scale-to-zero wake-up the model client and index are built at startup, not on the first question."""
    import threading

    import copilot.llm

    monkeypatch.setattr(copilot.llm, "from_env", lambda role: _fake_from_sources())
    with TestClient(create_app(index=index, llm=None)) as client:
        for t in threading.enumerate():
            if t.name == "warm-up":
                t.join(timeout=5)
        assert client.get("/api/health").json()["ready"] is True


def test_citation_check_strips_markdown_and_editorial_insertions():
    """Regression (AI Act Art. 50): right quotes were rejected for **bold** and [bracketed] model insertions."""
    src = {"S1": {"chunk_id": "c", "ref": "AI Act Art. 50(2)", "text": (
        "2. Providers of AI systems shall mark outputs. This obligation shall not apply to the extent the AI systems "
        "perform an assistive function for standard editing.")}}
    c = check_citation("S1", "**This obligation [to mark AI-generated content] shall not apply to the extent the AI "
                             "systems perform an assistive function**", src)
    assert c.valid
    assert c.quote == "This obligation shall not apply to the extent the AI systems perform an assistive function"
    skipped = check_citation("S1", "Providers of AI systems shall ... not apply to the extent the AI systems perform", src)
    assert skipped.valid and skipped.quote == "Providers of AI systems shall … not apply to the extent the AI systems perform"
    # Words of the model outside brackets are still rejected, and fragments must appear in order.
    assert not check_citation("S1", "This obligation shall always apply to the extent the AI systems perform", src).valid
    assert not check_citation("S1", "perform an assistive function ... Providers of AI systems shall mark", src).valid


def test_paid_model_budget_cap_and_fallback(tmp_path, monkeypatch):
    """A public page must not be able to spend the paid credit: past the daily cap, the free model answers."""
    import copilot.llm as llm_mod
    from copilot.llm import BudgetedLLM, Completion, FallbackLLM, LLMError

    monkeypatch.setattr(llm_mod, "CACHE", tmp_path)

    class Paid:
        provider, model = "openai", "paid-1"

        def complete(self, messages, **kw):
            return Completion(text='{"a": 1}', provider="openai", model="paid-1", input_tokens=60, output_tokens=40)

    free = FakeLLM(lambda m: '{"a": 2}')
    llm = FallbackLLM(BudgetedLLM(Paid(), daily_tokens=150), free)
    assert llm.complete([]).model == "paid-1" and llm.complete([]).model == "paid-1"  # 200 tokens spent
    assert llm.complete([]).model == "fake-1"  # cap reached: the free model takes over
    with pytest.raises(LLMError):
        BudgetedLLM(Paid(), daily_tokens=150).complete([])  # the spend survives a restart (same SQLite file)


def test_over_budget_only_exact_local_cache_hits_survive(tmp_path, monkeypatch):
    import httpx

    from copilot import llm

    monkeypatch.setattr(llm, "CACHE", tmp_path)
    monkeypatch.setenv("COPILOT_BUDGET_DB", str(tmp_path / "budget.sqlite"))
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    response = {"model": "gpt-5-mini", "choices": [{"message": {"content": '{"verdict":"supported"}'}}],
                "usage": {"prompt_tokens": 15, "completion_tokens": 5}}
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(200, json=response))
    client = llm.OpenAICompatLLM("openai", "gpt-5-mini")
    limited = llm.BudgetedLLM(client, daily_tokens=20)
    messages = [{"role": "user", "content": "question, current law and version"}]
    assert not limited.complete(messages).cached
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("paid request after daily cap"))
    assert limited.complete(messages).cached and limited.spent_today() == 20
    with pytest.raises(llm.BudgetExhausted):
        limited.complete([{"role": "user", "content": "question, amended law and version"}])
    with pytest.raises(llm.BudgetExhausted):
        limited.complete(messages, max_tokens=50)
    assert client._db is not None
    client._db.close()


def test_helper_model_handles_guard_and_follow_up_rewriting(index):
    """Only the final answer uses the (possibly paid) answer model; the short calls go to the helper."""
    helper = FakeLLM(lambda m: '{"relevant": true, "question": "What must a breach notification to the supervisory authority contain?"}')
    main = _fake_from_sources()
    result = answer_question("and what must it contain?", index=index, llm=main, lang="en", guard=True, helper=helper,
                             history=[{"role": "user", "content": "How fast must a data breach be notified?"},
                                      {"role": "assistant", "content": "Within 72 hours."}])
    assert len(helper.calls) == 1 and len(main.calls) == 1
    assert len(result.usage["helpers"]) == 1 and "text" not in result.usage["helpers"][0]


def test_budget_keeps_counting_in_memory_when_storage_fails(tmp_path, monkeypatch):
    """Regression (Azure Files): a budget store that cannot be written must not take the answer model down."""
    from copilot.llm import BudgetedLLM, Completion, LLMError

    blocker = tmp_path / "not-a-dir"
    blocker.write_text("x")
    monkeypatch.setenv("COPILOT_BUDGET_DB", str(blocker / "budget.sqlite"))  # parent is a file: every write fails

    class Paid:
        provider, model = "openai", "paid-1"

        def complete(self, messages, **kw):
            return Completion(text="{}", provider="openai", model="paid-1", input_tokens=80, output_tokens=40)

    llm = BudgetedLLM(Paid(), daily_tokens=200)
    assert llm.complete([]).model == "paid-1" and llm.spent_today() == 120
    llm.complete([])
    with pytest.raises(LLMError):
        llm.complete([])  # the cap still holds in memory


def test_citation_check_accepts_hyphen_lookalikes():
    """Regression (gpt-5-mini): quotes written with non-breaking hyphens (U+2011) were rejected."""
    src = {"S1": {"chunk_id": "c", "ref": "AI Act Art. 50(1)", "text": "unless this is obvious to a person who is reasonably well-informed, observant and circumspect"}}
    c = check_citation("S1", "unless this is obvious to a person who is reasonably well‑informed, observant", src)
    assert c.valid and "well-informed" in c.quote  # the kept quote is the official spelling


def test_answer_and_helper_share_one_paid_budget(tmp_path, monkeypatch):
    """Both paid clients (answer + helper) spend the same credit: one daily counter, not one each."""
    from copilot.llm import BudgetedLLM, Completion

    monkeypatch.setenv("COPILOT_BUDGET_DB", str(tmp_path / "shared.sqlite"))

    class Paid:
        provider, model = "openai", "paid-1"

        def complete(self, messages, **kw):
            return Completion(text="{}", provider="openai", model="paid-1", input_tokens=30, output_tokens=20)

    answer, helper = BudgetedLLM(Paid(), 1000), BudgetedLLM(Paid(), 1000)
    answer.complete([])
    helper.complete([])
    assert answer.spent_today() == helper.spent_today() == 100


@pytest.mark.parametrize("content", ["", '{"answer":'])
def test_paid_unusable_completions_are_counted_but_never_cached(tmp_path, monkeypatch, content):
    import httpx

    from copilot import llm

    monkeypatch.setattr(llm, "CACHE", tmp_path)
    monkeypatch.setenv("COPILOT_BUDGET_DB", str(tmp_path / "budget.sqlite"))
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    body = {"choices": [{"message": {"content": content}, "finish_reason": "length"}],
            "usage": {"prompt_tokens": 13, "completion_tokens": 7}}
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(200, json=body))
    client = llm.OpenAICompatLLM("openai", "gpt-5-mini")
    limited = llm.BudgetedLLM(client, daily_tokens=20)
    with pytest.raises(llm.LLMError, match="empty|truncated"):
        limited.complete([])
    assert limited.spent_today() == 20
    with pytest.raises(llm.BudgetExhausted):
        limited.complete([])
    client._db.close()


def test_empty_completion_is_a_provider_failure(monkeypatch):
    """Regression (live, gpt-5-mini): an empty reply surfaced as a JSONDecodeError instead of using the fallback."""
    import httpx

    from copilot.llm import LLMError, OpenAICompatLLM

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    body = {"model": "gpt-5-mini", "choices": [{"message": {"content": ""}, "finish_reason": "length"}], "usage": {"completion_tokens": 1500}}
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(200, json=body))
    with pytest.raises(LLMError, match="empty completion"):
        OpenAICompatLLM("openai", "gpt-5-mini", use_cache=False, max_retries=0).complete([{"role": "user", "content": "q"}])


def test_truncated_json_completion_is_a_provider_failure(monkeypatch):
    """Regression (live benchmark, gpt-5-mini, whole-article context): the output budget ran out mid-answer and
    the user was shown "JSONDecodeError: Expecting ',' delimiter" instead of the fallback model's answer."""
    import httpx

    from copilot.llm import LLMError, OpenAICompatLLM

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    body = {"model": "gpt-5-mini", "usage": {"completion_tokens": 2500},
            "choices": [{"message": {"content": '{"status": "answered",\n"answer": "Les jeux de données"'}, "finish_reason": "length"}]}
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(200, json=body))
    with pytest.raises(LLMError, match="truncated"):
        OpenAICompatLLM("openai", "gpt-5-mini", use_cache=False, max_retries=0).complete([{"role": "user", "content": "q"}])


@pytest.mark.parametrize(("provider", "expected"), [("openai", 6000), ("azure", 6000), ("groq", None)])
def test_every_paid_provider_gets_the_long_answer_budget(index, provider, expected):
    """Regression (live, Azure): the budget was keyed on the name "openai", so on Azure long answers ran out at
    the default 1,500 tokens and the fallback model answered instead."""
    inner, seen = _fake_from_sources(), {}

    class Recorder:
        model = "m"

        def __init__(self):
            self.provider = provider

        def complete(self, messages, **kw):
            seen.update(kw)
            return inner.complete(messages)

    answer_question("personal data breach notification", index=index, llm=Recorder())
    assert seen.get("max_tokens") == expected


def test_azure_provider_uses_the_resource_endpoint_and_stays_under_the_token_cap(monkeypatch):
    import httpx

    from copilot.llm import BudgetedLLM, FallbackLLM, LLMError, OpenAICompatLLM, from_env

    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "test-key")
    monkeypatch.delenv("AZURE_OPENAI_ENDPOINT", raising=False)
    with pytest.raises(LLMError, match="AZURE_OPENAI_ENDPOINT"):
        OpenAICompatLLM("azure", "gpt-5-mini", use_cache=False)

    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://example.openai.azure.com/")
    seen = {}

    def post(url, json, headers, timeout):
        seen.update(url=url, json=json, headers=headers)
        return httpx.Response(200, json={"model": "gpt-5-mini", "usage": {"total_tokens": 9},
                                         "choices": [{"message": {"content": '{"a": 1}'}, "finish_reason": "stop"}]})

    monkeypatch.setattr(httpx, "post", post)
    OpenAICompatLLM("azure", "gpt-5-mini", use_cache=False, max_retries=0).complete([{"role": "user", "content": "q"}])
    assert seen["url"] == "https://example.openai.azure.com/openai/v1/chat/completions"
    assert seen["headers"] == {"api-key": "test-key"}
    assert "max_completion_tokens" in seen["json"] and "temperature" not in seen["json"]  # reasoning-model payload

    # A paid provider: the daily cap and the fallback wrap it exactly as they wrap OpenAI.
    for k, v in {"LLM_PROVIDER": "azure", "LLM_MODEL": "gpt-5-mini", "LLM_DAILY_TOKENS": "1000",
                 "LLM_FALLBACK_PROVIDER": "groq", "LLM_FALLBACK_MODEL": "m", "GROQ_API_KEY": "k"}.items():
        monkeypatch.setenv(k, v)
    llm = from_env()
    assert isinstance(llm, FallbackLLM) and isinstance(llm.primary, BudgetedLLM)


def test_rate_limiter_windows_and_reset():
    from copilot.ratelimit import RateLimiter

    now = [0.0]
    rl = RateLimiter([(2, 60.0), (3, 86_400.0)], clock=lambda: now[0])
    assert rl.check("a") == 0 and rl.check("a") == 0
    assert rl.check("a") > 0          # 3rd within a minute
    assert rl.check("b") == 0         # other clients unaffected
    now[0] = 61
    assert rl.check("a") == 0         # minute window passed
    now[0] = 122
    assert rl.check("a") > 3600       # daily window: 3 used
    assert RateLimiter([(0, 60.0)]).check("a") == 0  # 0 disables


def test_default_request_limits(monkeypatch):
    from copilot.ratelimit import from_env

    monkeypatch.delenv("RATE_LIMIT_PER_MINUTE", raising=False)
    monkeypatch.delenv("RATE_LIMIT_PER_DAY", raising=False)
    limiter = from_env()
    now = limiter.clock()
    limiter.clock = lambda: now
    for _ in range(10):
        assert all(limiter.check("a") == 0 for _ in range(5))
        assert limiter.check("a") == 60
        now += 61
    assert limiter.check("a") == 86_400 - 610
    assert limiter.check("b") == 0
    now += 86_400 - 610
    assert limiter.check("a") == 0
    monkeypatch.setenv("RATE_LIMIT_PER_DAY", "2")
    assert from_env().windows == [(5, 60), (2, 86_400)]


def test_client_key_uses_the_rightmost_public_forwarded_address():
    from copilot.ratelimit import client_ip, client_key

    # Regression (live on Azure): the last entries are internal proxy hops (100.100.x.x) that change per request.
    assert client_ip("81.2.69.160, 100.100.0.30", "100.100.0.124") == "81.2.69.160"
    assert client_ip("81.2.69.160, 100.100.0.124, 10.0.0.4", "100.100.0.30") == "81.2.69.160"
    # A client can forge entries to the left of its real address, not the ones the proxies append.
    assert client_ip("9.9.9.9, 81.2.69.160, 100.100.0.30", None) == "81.2.69.160"
    assert client_ip("not-an-ip, 100.100.0.30", "100.100.0.124") == "100.100.0.124"  # no public entry: peer
    assert client_key("81.2.69.160, 100.100.0.30", "x") == client_key("81.2.69.160, 100.100.0.124", "y")
    assert "81.2.69.160" not in client_key("81.2.69.160", None)  # hashed, never the raw address


def test_api_returns_429_when_a_client_asks_too_often(index):
    from copilot.ratelimit import RateLimiter

    client = TestClient(create_app(index=index, llm=_fake_from_sources(), limiter=RateLimiter([(1, 60.0)])))
    q = {"question": "How quickly must a data breach be notified?", "lang": "en"}
    assert client.post("/api/ask", json=q).status_code == 200
    r = client.post("/api/ask", json=q)
    assert r.status_code == 429 and "wait" in r.json()["detail"] and int(r.headers["retry-after"]) > 0


def test_ask_log_line_has_model_and_tokens_but_no_question_text(index, caplog):
    client = TestClient(create_app(index=index, llm=_fake_from_sources()))
    caplog.set_level("INFO", logger="copilot.api")
    question = "personal data breach notification"
    client.post("/api/ask", json={"question": question, "lang": "en"})
    (line,) = [r.getMessage() for r in caplog.records if r.getMessage().startswith("ask id=")]
    assert f"qlen={len(question)}" in line and "status=" in line
    for key in ("model=", "tokens_in=", "tokens_out=", "cached=", "citations=", "rejected=", "error=", "redacted="):
        assert key in line
    assert "breach" not in line
