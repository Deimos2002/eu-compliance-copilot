"""AI Act application dates (Regulation (EU) 2026/1744): the code-checked table, the answer check that withholds
"verified" from a wrong date, the yes/no opener, and reading the consolidated text. Synthetic data except
test_table_quotes_are_in_the_ingested_text, which needs `python -m copilot.ingest`."""
import datetime as dt
import json

import httpx
import pytest

from copilot import dates
from copilot.answer import answer_question, is_yes_no, without_bracket_refs, without_false_verdict
from copilot.config import CHUNKS
from copilot.ingest import eurlex
from copilot.llm import FakeLLM
from copilot.retrieval import BM25Index
from copilot.verify import check_citation

ART113 = ("This Regulation shall enter into force on the twentieth day following that of its publication in the "
          "Official Journal of the European Union . It shall apply from 2 August 2026. However: (a) Chapters I and "
          "II shall apply from 2 February 2025, with the exception of Article 5(1), first subparagraph, points (ba) "
          "and (bb), and Article 5(1a) and (1b) which shall apply from 2 December 2026; (b) Chapter III Section 4, "
          "Chapter V, Chapter VII and Chapter XII and Article 78 shall apply from 2 August 2025, with the exception "
          "of Article 101; (c) Chapter III, Sections 1, 2, and 3, with the exception of Article 6(5), shall apply "
          "from: (i) 2 December 2027 as regards AI systems classified as high-risk pursuant to Article 6(2) and "
          "Annex III; and (ii) 2 August 2028 as regards AI systems classified as high-risk pursuant to Article 6(1) "
          "and Annex I; (d) Articles 102 to 110 shall apply from 27 July 2026.")
ART26 = ("1. Deployers of high-risk AI systems shall take appropriate technical and organisational measures to "
         "ensure they use such systems in accordance with the instructions for use accompanying the systems.")
QUOTE26 = "Deployers of high-risk AI systems shall take appropriate technical and organisational measures"


def _chunk(cid, ref, article_ref, text, doc="aiact"):
    return {"chunk_id": cid, "doc": doc, "lang": "en", "kind": "article", "paragraph": None, "ref": ref,
            "article_ref": article_ref, "header": article_ref, "text": text,
            "source_celex": "02024R1689-20260727" if doc == "aiact" else None}


@pytest.fixture
def index():
    return BM25Index([_chunk("aiact.en.art26.1", "AI Act Art. 26(1)", "AI Act Art. 26", ART26),
                      _chunk("aiact.en.art113", "AI Act Art. 113", "AI Act Art. 113", ART113)])


def _ask(index, answer, question="What must deployers of high-risk AI systems do?"):
    llm = FakeLLM(lambda m: json.dumps({"status": "answered", "answer": answer,
                                       "citations": [{"source": "S1", "quote": QUOTE26}]}))
    res = answer_question(question, index=index, llm=llm, lang="en", full_articles=False, expand_opening=False)
    return res, llm


# ---------------------------------------------------------------- the table


def test_every_quote_states_its_date():
    for m in dates.MILESTONES:
        for lang, quote in m.quote.items():
            assert m.key == "entry_into_force" or m.date in dates.find_dates(quote), (m.key, lang)
        assert set(m.what) == {"en", "fr"} and m.date in dates.find_dates(m.what["en"])


def test_amended_dates():
    by = {m.key: m for m in dates.MILESTONES}
    assert by["high_risk_annex_iii"].date == dt.date(2027, 12, 2) and by["high_risk_annex_iii"].previous == dt.date(2026, 8, 2)
    assert by["high_risk_annex_i"].date == dt.date(2028, 8, 2) and by["high_risk_annex_i"].previous == dt.date(2027, 8, 2)
    assert dates.allowed("literacy") == {dt.date(2025, 2, 2), dt.date(2026, 7, 27)}
    assert dt.date(2026, 8, 2) not in dates.allowed("high_risk")


@pytest.mark.skipif(not CHUNKS.exists(), reason="run `python -m copilot.ingest` first")
def test_table_quotes_are_in_the_ingested_text():
    from copilot.lakehouse import read_chunks

    chunks = read_chunks(CHUNKS)
    for m in dates.MILESTONES:
        for lang, quote in m.quote.items():
            arts = [c for c in chunks if c["article_ref"] == m.article_ref and c["lang"] == lang]
            assert any(check_citation("S", quote, {"S": c}).valid for c in arts), (m.key, lang)
    current = {c["source_celex"] for c in chunks if c["doc"] == "aiact" and c["kind"] != "recital"}
    assert all((eurlex.as_of(c) or "") >= "2026-07-27" for c in current), current


# ---------------------------------------------------------------- the answer check


@pytest.mark.parametrize("text,bad", [
    ("High-risk obligations apply from 2 August 2026 (Art. 111(2)).", "2026-08-02"),           # review question 1
    ("Article 4 on AI literacy applies from the Regulation's entry into force.", "2024-08-01"),  # review question 2
    ("Deployers must take AI literacy measures. This applies from the Regulation's entry into force.", "2024-08-01"),
    ("L'obligation de maîtrise de l'IA s'applique depuis le 2 août 2026.", "2026-08-02"),
    ("Annex I systems: from 2 Aug 2027.", "2027-08-02"),
    ("The obligations for high-risk AI systems were postponed from 2 August 2026 to 2 December 2027.", None),
    ("Les systèmes à haut risque de l'annexe III : à partir du 2 décembre 2027.", None),
    ("Providers of GPAI models must comply from August 2, 2025.", None),
    ("Staff training (AI literacy) has applied since 2 February 2025.", None),
    ("The controller must notify within 72 hours, by 2 August 2026.", None),  # no AI Act topic: not checked
    # gpt-5-mini, 2026-12-09: a quoted passage of Art. 113 is the law, not a claim of the answer.
    ("From 2 December 2027 you must follow the deployer obligations for high-risk AI systems in Annex III.\n"
     "- « It shall apply from 2 August 2026 … (c) Chapter III, Sections 1, 2, and 3 »", None),
    # gpt-5-mini, 2026-12-09: other parts of Art. 113 restated after the high-risk dates.
    ("Pour les systèmes d'IA classés haut risque sous l'annexe III: à partir du 2 décembre 2027. Certaines parties "
     "s'appliquent plus tôt: les chapitres I et II dès le 2 février 2025; le texte entier est applicable à partir "
     "du 2 août 2026, sauf exceptions indiquées à l'art.113.", None),
    ("Chapter III high-risk obligations under the Regulation apply from 2 August 2026.", "2026-08-02"),
    # live site, 2026-12-09: Art. 50 (Chapter IV) dated by Art. 113(a); the aside about chapters is not the subject.
    ("Yes. A chatbot must tell users that they are interacting with an AI system (AI Act Art. 50(1)). This "
     "obligation applies from 2 February 2025 (Chapters I and II apply from that date).", "2025-02-02"),
    ("Providers must ensure that people are informed they are interacting with an AI system. It applies from "
     "2 February 2025 (Chapters I and II apply from that date).", "2025-02-02"),
    ("Le fournisseur informe les personnes qu'elles interagissent avec un système d'IA, depuis le 2 février 2025.",
     "2025-02-02"),
    ("A chatbot must disclose that it is an AI. This applies from 2 August 2026 (Art. 113).", None),
])
def test_check_answer(text, bad):
    assert [i.date for i in dates.check_answer(text)] == ([bad] if bad else [])


def test_find_dates_formats():
    got = dates.find_dates("2 August 2026, 1er août 2024, December 2, 2027, 2028-08-02, 2 Aug. 2025, 31 Feb 2026")
    assert got == [dt.date(2026, 8, 2), dt.date(2024, 8, 1), dt.date(2027, 12, 2), dt.date(2028, 8, 2), dt.date(2025, 8, 2)]


def test_wrong_date_is_not_verified_and_is_corrected(index):
    res, llm = _ask(index, "Yes. Deployers must follow the instructions for use. These high-risk obligations apply "
                           "from 2 August 2026.")
    assert res.status == "partially_verified" and res.date_issues[0]["date"] == "2026-08-02"
    assert res.answer.startswith("Deployers") and "Date check" in res.answer and "2 December 2027" in res.answer
    assert any(c["ref"] == "AI Act Art. 113" and "2 December 2027 as regards" in c["quote"] for c in res.citations)
    prompt = llm.calls[0][-1]["content"]
    # The source carries its own date; the whole table is sent only when the question is about dates or duties.
    assert "(AI Act Art. 26(1); applies from 2 December 2027" in prompt and "AI Act Art. 113" in prompt
    assert "AMENDMENTS (Regulation (EU) 2026/1744" not in prompt
    _, llm = _ask(index, "From 2 December 2027.", "From when must deployers of high-risk AI systems do this?")
    assert "AMENDMENTS (Regulation (EU) 2026/1744" in llm.calls[0][-1]["content"]


def test_correct_date_stays_verified(index):
    res, _ = _ask(index, "Deployers must follow the instructions for use. These high-risk obligations apply from "
                         "2 December 2027 for Annex III systems.")
    assert res.status == "verified" and not res.date_issues and "Date check" not in res.answer
    assert res.law == [{"doc": "aiact", "name": "AI Act", "celex": "02024R1689-20260727", "as_of": "2026-07-27",
                        "url": "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:02024R1689-20260727"}]


def test_supporting_schedule_is_shown_to_review_and_only_mapped_to_dated_line():
    duty = _chunk("aiact.en.art4.1", "AI Act Art. 4(1)", "AI Act Art. 4",
                  "Providers and deployers shall support the development of AI literacy of their staff.")
    schedule = _chunk("aiact.en.art113", "AI Act Art. 113", "AI Act Art. 113", ART113)
    answer = "AI literacy applies from 2 February 2025.\nProviders must support staff AI literacy."
    model = FakeLLM(lambda _: json.dumps({"status": "answered", "answer": answer, "sources": ["S1"]}))

    def check(messages):
        body = json.loads(messages[-1]["content"])
        assert body["cited"] == ["S1", "S2"] and ART113 in body["law"]["S2"]
        return '{"verdict":"supported","coverage":"complete","sources":{"L1":["S1"],"L2":["S1"]}}'

    res = answer_question("Which staff need AI literacy?", lang="en", index=BM25Index([duty, schedule]),
                          llm=model, reviewer=FakeLLM(check))
    assert res.status == "verified" and res.line_sources == [["S1", "S2"], ["S1"]]
    assert res.citations[1]["quote"] == ART113
    labels = {"S1": duty, "S2": schedule}
    assert dates.schedule_sources("Depuis le 2 février 2025.", ["S1"], labels, "en") == ["S2"]
    assert not dates.schedule_sources("From 2 August 2026.", ["S1"], labels, "en")
    wrong = schedule | {"text": "Chapter V shall apply from 2 February 2025."}
    for chunks in ([duty], [duty, wrong]):
        reviewer = FakeLLM(lambda _: pytest.fail("No review when the statutory basis for the date is missing"))
        result = answer_question("Which staff need AI literacy?", lang="en", index=BM25Index(chunks),
                                 llm=model, reviewer=reviewer)
        assert result.status == "unverified" and not result.citations


def test_trailing_citations_label_is_dropped(index):
    # gpt-5-mini ended its answer with "Citations:", and every quotation was then pasted into the prose.
    res, _ = _ask(index, "Deployers must follow the instructions for use from 2 December 2027 (Annex III).\n\nCitations:")
    assert res.status == "verified" and res.answer.endswith("(Annex III).") and "«" not in res.answer


def test_source_labels_and_citation_pointer_are_dropped(index):
    # gpt-5-mini, 2026-12-09: "[S7]" after items and a closing "Citations: see attached exact quotes ...".
    res, _ = _ask(index, "Keep the logs for at least six months from 2 December 2027. [S7][S23]\n"
                         "Citations: see attached exact quotes supporting each duty.")
    assert res.answer == "Keep the logs for at least six months from 2 December 2027."


def test_quotes_of_the_amendment_note_are_dropped(index):
    # gpt-5-mini, 2026-12-09: cited the AMENDMENTS note (our summary, not law) next to Art. 113.
    answer = ("Deployers must follow the instructions for use from 2 December 2027 (postponed from 2 August 2026) "
              "(Art. 26(1); AMENDMENTS).")
    llm = FakeLLM(lambda m: json.dumps({"status": "answered", "answer": answer, "citations": [
        {"source": "S1", "quote": QUOTE26},
        {"source": "AMENDMENTS", "quote": "apply from 2 December 2027 (before the amendment: 2 August 2026)."}]}))
    res = answer_question("What must deployers of high-risk AI systems do?", index=index, llm=llm, lang="en",
                          full_articles=False, expand_opening=False)
    assert res.status == "verified" and not res.rejected
    assert res.answer.endswith("(postponed from 2 August 2026).") and "AMENDMENTS" not in res.answer
    assert without_bracket_refs("They were postponed. (Art. 113).") == "They were postponed."


def test_gdpr_answer_gets_no_ai_act_dates():
    idx = BM25Index([_chunk("gdpr.en.art33.1", "GDPR Art. 33(1)", "GDPR Art. 33", ART26, doc="gdpr"),
                     _chunk("aiact.en.art113", "AI Act Art. 113", "AI Act Art. 113", ART113)])
    res, llm = _ask(idx, "Deployers must follow instructions; this applies from 2 August 2026.",
                    question="deployers organisational measures instructions")
    assert [s["ref"] for s in res.sources] == ["GDPR Art. 33(1)"] and "AMENDMENTS" not in llm.calls[0][-1]["content"]
    assert res.status == "verified" and res.law[0]["as_of"] is None and res.law[0]["celex"] == "32016R0679"


# ---------------------------------------------------------------- yes / no opener


@pytest.mark.parametrize("question,yes_no", [
    ("We are a 300-person company about to buy a SaaS tool that ranks CVs. What do we have to do as the deployer?", False),
    ("Do we have to train our staff on AI under the AI Act, and since when?", True),
    ("When do the obligations apply? Has that date been postponed?", True),
    ("Under GDPR, can a controller take three months to respond to a complicated access request?", True),
    ("Under the EU AI Act what duties apply?", False),
    ("Selon le RGPD, peut-on refuser cette demande ?", True),
    ("Selon le RGPD, quels délais s’appliquent ?", False),
    ("Devons-nous former notre personnel ?", True),
    ("Quelles obligations pour le déployeur ?", False),
])
def test_is_yes_no(question, yes_no):
    assert is_yes_no(question) is yes_no


def test_verdict_dropped_only_for_open_questions():
    assert without_false_verdict("Yes. As the deployer, you must ...", "What do we have to do?") == "As the deployer, you must ..."
    assert without_false_verdict("Oui, vous devez ...", "Que devons-nous faire ?") == "Vous devez ..."
    assert without_false_verdict("Yes. You must ...", "Must we train staff?") == "Yes. You must ..."
    assert without_false_verdict("No personal data is needed.", "What data is needed?") == "No personal data is needed."


# ---------------------------------------------------------------- the consolidated text


CONSOLIDATED = """<html><body>
<div class="eli-subdivision" id="art_5"><p class="title-article-norm">Article 5</p>
<div class="eli-title" id="art_5.tit_1"><p class="stitle-article-norm">Pratiques interdites</p></div>
<div class="norm"><span class="no-parag">1. </span><div class="norm inline-element">Les pratiques suivantes sont interdites:</div></div>
<p class="modref"><a title="32026R1744: INSERTED">▼M1</a></p>
<div class="grid-container grid-list"><div class="list"><span>b bis) </span></div><div><p class="norm">la génération d'images intimes</p></div></div>
<div class="norm"><span class="no-parag">1 bis. </span><div class="norm inline-element">Aux fins du paragraphe 1, ►M1 point b bis) ◄</div></div>
</div>
<div class="eli-subdivision" id="art_4a"><p class="title-article-norm">Article 4 bis</p>
<div class="eli-title" id="art_4a.tit_1"><p class="stitle-article-norm">Biais</p></div>
<div class="norm"><span class="no-parag">1. </span><div class="norm inline-element">Les fournisseurs peuvent traiter.</div></div>
</div>
<div class="eli-subdivision" id="art_105"><p class="title-article-norm">Article 105</p>
<p class="norm">La directive est modifiée:</p>
<div class="norm"><span class="no-parag">‘5. </span><div class="norm inline-element">Texte cité d'un autre acte.</div></div>
</div></body></html>"""


def test_parse_consolidated_text():
    rows = {r["chunk_id"]: r for r in eurlex.parse(CONSOLIDATED, "aiact", "fr", celex="02024R1689-20260727")}
    assert set(rows) == {"aiact.fr.art5.1", "aiact.fr.art5.1a", "aiact.fr.art4a.1", "aiact.fr.art105"}
    assert rows["aiact.fr.art5.1"]["text"] == "1. Les pratiques suivantes sont interdites: b bis) la génération d'images intimes"
    assert rows["aiact.fr.art5.1a"]["ref"] == "AI Act Art. 5(1a)" and "►" not in rows["aiact.fr.art5.1a"]["text"]
    assert rows["aiact.fr.art4a.1"]["header"].startswith("Règlement IA — Article 4 bis") and rows["aiact.fr.art4a.1"]["article"] == 4
    assert rows["aiact.fr.art105"]["paragraph"] is None  # a quoted "‘5." amends another act: not a paragraph here
    assert {r["source_celex"] for r in rows.values()} == {"02024R1689-20260727"}
    assert eurlex.parse(CONSOLIDATED, "aiact", "fr", kinds=("recital",)) == []


def test_latest_consolidated_picks_the_newest_version():
    def handler(request):
        rows = ["02024R1689-20240712", "02024R1689-20260727", "02024R1689"]
        return httpx.Response(200, json={"results": {"bindings": [{"celex": {"value": v}} for v in rows]}})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert eurlex.latest_consolidated("aiact", client) == "02024R1689-20260727"
    assert eurlex.as_of("02024R1689-20260727") == "2026-07-27" and eurlex.as_of("32024R1689") is None


def test_deployer_duties_bring_art_4_and_art_113():
    from copilot.answer import with_application_dates
    from copilot.retrieval import Hit
    by_id = {c["chunk_id"]: c for c in (
        {"chunk_id": f"aiact.en.art{n}.1", "article_ref": f"AI Act Art. {n}", "doc": "aiact", "kind": "article",
         "lang": "en"} for n in (4, 5, 26, 113))}
    refs = lambda hits: [h.chunk["article_ref"] for h in with_application_dates(hits, by_id)]  # noqa: E731
    assert refs([Hit(by_id["aiact.en.art26.1"], 1.0)]) == ["AI Act Art. 26", "AI Act Art. 113", "AI Act Art. 4"]
    assert refs([Hit(by_id["aiact.en.art5.1"], 1.0)]) == ["AI Act Art. 5", "AI Act Art. 113"]  # not a duty article


def test_non_breaking_hyphen_is_read_as_a_hyphen():
    # gpt-5-mini, 2026-12-09: "high‑risk" with U+2011 hid the topic, so a wrong date passed unchecked.
    assert dates.topics_of("a high\u2011risk AI system for recruitment") == dates.topics_of("a high-risk AI system for recruitment")
    assert dates.check_answer("Your CV tool is a high\u2011risk AI system, so these duties apply from 2 August 2026.")
    assert not dates.check_answer("Your CV tool is a high\u2011risk AI system, so these duties apply from 2 December "
                                  "2027. You must already support AI literacy.\nBefore go\u2011live (from 2 December 2027):")


def test_layout_is_tidied():
    from copilot.answer import tidy_layout
    # gpt-5-mini, 2026-12-09: heading glued to the opening sentence, quotes and "(S3)" labels inside the items.
    raw = ("It is high-risk; duties apply from 2 December 2027. Before go-live: \n"
           "- Assign human oversight: \"shall assign human oversight to natural persons who have\" (S3).\n"
           "- Keep logs for at least six months.")
    assert tidy_layout(raw) == ("It is high-risk; duties apply from 2 December 2027.\n\nBefore go-live:\n"
                                "- Assign human oversight.\n- Keep logs for at least six months.")
    assert tidy_layout("- The ban covers “emotion recognition”.") == "- The ban covers “emotion recognition”."


def test_penalties_and_testing_only_when_asked():
    from copilot.answer import without_unasked
    from copilot.retrieval import Hit
    hits = [Hit({"chunk_id": f"aiact.en.art{n}.1", "article_ref": f"AI Act Art. {n}"}, 1.0) for n in (26, 60, 99)]
    refs = lambda q: [h.chunk["article_ref"] for h in without_unasked(hits, q)]  # noqa: E731
    assert refs("What must we do as deployer of a CV-ranking tool?") == ["AI Act Art. 26"]
    assert refs("What fines apply to a deployer?") == ["AI Act Art. 26", "AI Act Art. 99"]
    assert refs("Can we test it with real applicants first?") == ["AI Act Art. 26", "AI Act Art. 60"]
    assert refs("What does Article 99 of the AI Act say?") == ["AI Act Art. 26", "AI Act Art. 99"]
    assert refs("Que dit l’article 60 ?") == ["AI Act Art. 26", "AI Act Art. 60"]
    assert refs("Que dit l’article 60 du RGPD ?") == ["AI Act Art. 26"]


def test_note_gives_the_model_the_art_50_date():
    # gpt-5-mini, live 2026-12-09/10: "Must a chatbot tell users that it is an AI?" answered "applies from
    # 2 February 2025 (Chapters I and II)" in 4 of 5 runs; the note now names Art. 50's chapter and date.
    note = dates.amendment_note()
    assert "Chapters I and II are Articles 1 to 5 only" in note
    assert "including the transparency duties of Art. 50, applies from 2 August 2026 (AI Act Art. 113" in note
    assert all(m.what["en"][1:] in note for m in dates.MILESTONES)


def test_note_line_attributed_to_a_source_is_dropped(index):
    # gpt-5-mini, 2026-12-10: quoted the note's Art. 50 date line as if it were Art. 113, which made a correct
    # answer "partially_verified".
    answer = "Deployers must follow the instructions for use from 2 December 2027 (Annex III)."
    llm = FakeLLM(lambda m: json.dumps({"status": "answered", "answer": answer, "citations": [
        {"source": "S1", "quote": QUOTE26},
        {"source": "S2", "quote": "The rest of the AI Act, including the transparency duties of Art. 50, applies "
                                  "from 2 August 2026"}]}))
    res = answer_question("When must deployers of high-risk AI systems comply?", index=index, llm=llm, lang="en",
                          full_articles=False, expand_opening=False)
    assert res.status == "verified" and not res.rejected and len(res.citations) == 1
