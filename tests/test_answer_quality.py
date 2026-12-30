"""Regressions from the 10 Dec 2026 live re-check of the product review questions. Synthetic chunks: runs without
the ingested corpus."""
import json

from copilot.answer import answer_question, grounding_issue, tidy_layout, uncited_provisions, with_linked_provisions
from copilot.llm import FakeLLM
from copilot.retrieval import BM25Index, Hit, expand_query
from copilot.verify import check_citation


def _chunk(cid, ref, text, doc="gdpr", kind="article", lang="en", article=None, paragraph=None):
    article_ref = ref.split("(")[0]
    return {"chunk_id": cid, "ref": ref, "article_ref": article_ref, "doc": doc, "kind": kind, "lang": lang,
            "article": article, "paragraph": paragraph, "header": f"{article_ref} header", "text": text}


A33_1 = _chunk("gdpr.en.art33.1", "GDPR Art. 33(1)", "In the case of a personal data breach, the controller shall "
               "without undue delay and, where feasible, not later than 72 hours after having become aware of it, notify "
               "the personal data breach to the supervisory authority.", article=33, paragraph=1)
A33_5 = _chunk("gdpr.en.art33.5", "GDPR Art. 33(5)", "The controller shall document any personal data breaches, "
               "comprising the facts relating to the personal data breach, its effects and the remedial action taken.",
               article=33, paragraph=5)
A34_1 = _chunk("gdpr.en.art34.1", "GDPR Art. 34(1)", "When the personal data breach is likely to result in a high risk "
               "to the rights and freedoms of natural persons, the controller shall communicate the personal data breach "
               "to the data subject without undue delay.", article=34, paragraph=1)
A22_1 = _chunk("gdpr.en.art22.1", "GDPR Art. 22(1)", "The data subject shall have the right not to be subject to a "
               "decision based solely on automated processing.", article=22, paragraph=1)
A26_1 = _chunk("aiact.en.art26.1", "AI Act Art. 26(1)", "Deployers of high-risk AI systems shall take appropriate "
               "technical and organisational measures.", doc="aiact", article=26, paragraph=1)
A26_11 = _chunk("aiact.en.art26.11", "AI Act Art. 26(11)", "deployers of high-risk AI systems referred to in Annex III "
                "that make decisions or assist in making decisions related to natural persons shall inform the natural "
                "persons that they are subject to the use of the high-risk AI system.", doc="aiact", article=26,
                paragraph=11)
A50_1 = _chunk("aiact.en.art50.1", "AI Act Art. 50(1)", "Providers shall ensure that AI systems intended to interact "
               "directly with natural persons are designed and developed in such a way that the natural persons concerned "
               "are informed that they are interacting with an AI system.", doc="aiact", article=50, paragraph=1)
ALL = [A33_1, A33_5, A34_1, A22_1, A26_1, A26_11, A50_1]
BY_ID = {c["chunk_id"]: c for c in ALL}


def test_incomplete_or_malformed_evidence():
    q = "How do the GDPR and AI Act apply together?"
    assert grounding_issue(q, [A22_1]) == "missing_regulation"
    assert grounding_issue(q, [A22_1, A26_1]) is None
    valid = [{"source": "S1", "quote": A33_1["text"]}]
    for raw, answer in [([None], "Claim"), ({"source": "S1"}, "Claim"), (valid, ""), (valid, "(Art. 33).")]:
        llm = FakeLLM(lambda _, r=raw, a=answer: json.dumps({"answer": a, "citations": r}))
        res = answer_question("Personal data breach?", index=BM25Index([A33_1]), llm=llm)
        assert res.status == "unverified" and res.answer != answer and not res.citations


def test_inserted_articles_are_distinct():
    for text in ("See (AI Act Art. 4a).", "Voir (article 4 bis du règlement sur l’IA)."):
        assert uncited_provisions(text, [{"ref": "AI Act Art. 4"}]) == ["AI Act Art. 4a"]
        assert not uncited_provisions(text, [{"ref": "AI Act Art. 4a"}])


def test_annex_classification_includes_rule_and_exception():
    annex = _chunk("aiact.en.anxIII", "AI Act Annex III", "Hiring", "aiact", "annex")
    parts = [_chunk(f"aiact.en.art6.{n}", f"AI Act Art. 6({n})", "Rule", "aiact", paragraph=n) for n in (1, 2, 3)]
    hits = with_linked_provisions([Hit(annex, 1)], {c["chunk_id"]: c for c in parts}, "Is it high-risk?")
    assert [h.chunk for h in hits] == [annex, *parts[1:]]


def _ids(hits):
    return [h.chunk["chunk_id"] for h in hits]


# ---------------------------------------------------------------- 6. formatting


def test_inline_list_is_split_into_lines():
    """Live, 10 Dec: "Before you sign: - Confirm ..." came back on one line (EN) or glued to the heading (FR)."""
    en = ("It is high-risk, so the duties apply from 2 December 2027. Before you sign: - Check the instructions. "
          "Before go-live: - Assign human oversight. - Keep the logs.")
    assert tidy_layout(en) == ("It is high-risk, so the duties apply from 2 December 2027.\n\nBefore you sign:\n"
                               "- Check the instructions.\n\nBefore go-live:\n- Assign human oversight.\n- Keep the logs.")
    fr = "Vous devez notifier l'autorité.\n\nAvant toute chose: - Évaluer le risque.\n- Notifier «dans les meilleurs délais»."
    assert tidy_layout(fr) == ("Vous devez notifier l'autorité.\n\nAvant toute chose:\n- Évaluer le risque.\n"
                               "- Notifier «dans les meilleurs délais».")
    assert tidy_layout("- When to act:\n- - Carry out a DPIA.") == "- When to act:\n  - Carry out a DPIA."
    for keep in ("A well-known rule - in force since 2018.", "Art. 5 - prohibited practices", "Duties:\n- One\n- Two"):
        assert tidy_layout(keep) == keep


# ---------------------------------------------------------------- 3. verifier: provisions named but not quoted


def test_uncited_provisions():
    cited = [A33_1]
    assert uncited_provisions("Notify the authority (Art. 33(1)). Tell the people (Art. 34(1)).", cited) == ["Art. 34"]
    assert uncited_provisions("Notify (GDPR Art. 33(1)).", cited) == []
    assert uncited_provisions("Inform applicants (Art. 26(11) AI Act; Art. 22 GDPR).", [A26_11]) == ["GDPR Art. 22"]
    assert uncited_provisions("Notify (AI Act Art. 33).", cited) == ["AI Act Art. 33"]  # right number, wrong law
    assert uncited_provisions("No brackets: Article 34 applies.", cited) == []


def _breach_llm(quotes):
    answer = ("Notify the authority without undue delay and where feasible within 72 hours of awareness "
              "unless risk to rights and freedoms is unlikely (Art. 33(1)).\n\nPeople affected:\n"
              "- Tell them if the risk is high (Art. 34(1)).")
    return FakeLLM(lambda m: json.dumps({"status": "answered", "answer": answer,
                                         "citations": [{"source": s, "quote": q} for s, q in quotes]}))


def test_answer_naming_an_unquoted_provision_is_only_partially_verified():
    """Live, 10 Dec: Art. 34 advice quoted only Art. 33(1), 33(3) and Recital 85, and was still "verified"."""
    index = BM25Index([A33_1, A34_1])
    q33, q34 = "not later than 72 hours after having become aware of it", "likely to result in a high risk to the rights"
    ask = "How fast must we report a personal data breach?"
    res = answer_question(ask, index=index, llm=_breach_llm([]), lang="en", full_articles=False, expand_opening=False)
    labels = {s["ref"]: s["label"] for s in res.sources}
    s33, s34 = labels["GDPR Art. 33(1)"], labels["GDPR Art. 34(1)"]
    res = answer_question(ask, index=index, llm=_breach_llm([(s33, q33)]), lang="en", full_articles=False,
                          expand_opening=False)
    assert res.status == "partially_verified" and res.grounding_issue == "uncited_provision" and res.uncited == ["Art. 34"]
    assert "(Art." not in res.answer  # the brackets are still dropped from the text shown
    res = answer_question(ask, index=index, llm=_breach_llm([(s33, q33), (s34, q34)]), lang="en", full_articles=False,
                          expand_opening=False)
    assert res.status == "verified" and res.uncited == []


# ---------------------------------------------------------------- 2, 4, 5. what else is triggered


def test_breach_brings_the_breach_log_and_art_34():
    hits = with_linked_provisions([Hit(A33_1, 1.0)], BY_ID, "Un salarié a envoyé un fichier par erreur")
    assert _ids(hits) == ["gdpr.en.art33.1", "gdpr.en.art33.5", "gdpr.en.art34.1"]


def test_misdirected_file_is_searched_as_a_breach():
    q = "Un salarié a envoyé par erreur un fichier contenant les salaires de 40 collègues à un prestataire externe."
    assert "violation de données" in expand_query(q, "fr")


def test_deployer_brings_informing_applicants_and_gdpr_art_22():
    hits = with_linked_provisions([Hit(A26_1, 1.0)], BY_ID, "We are buying an AI CV ranking tool. What must we do?")
    assert _ids(hits) == ["aiact.en.art26.1", "aiact.en.art26.11", "gdpr.en.art22.1"]
    # Live, 10 Dec: the same link on "since when must we train staff?" put GDPR Art. 22 in an AI-literacy answer.
    for q in ("Do we have to train our staff on AI under the AI Act?", "When do the high-risk obligations apply?"):
        assert _ids(with_linked_provisions([Hit(A26_1, 1.0)], BY_ID, q)) == ["aiact.en.art26.1"]


def test_chatbot_brings_art_50():
    hits = with_linked_provisions([Hit(A26_1, 1.0)], BY_ID, "We built a customer-service chatbot on GPT")
    assert "aiact.en.art50.1" in _ids(hits)
    assert "aiact.en.art50.1" not in _ids(with_linked_provisions([Hit(A22_1, 1.0)], BY_ID, "Automated decisions?"))


# ---------------------------------------------------------------- 4. citation label names the Annex III point

ANNEX = ("4. Employment, workers' management and access to self-employment: (a) AI systems intended to be used for "
         "the recruitment or selection of natural persons, in particular to place targeted job advertisements; (b) AI "
         "systems intended to be used to make decisions affecting terms of work-related relationships. 5. Access to "
         "essential private services: (a) AI systems intended to be used by public authorities to evaluate eligibility.")
ANNEX_FR = ("4. Emploi, gestion de la main-d'œuvre et accès à l'emploi indépendant: a) systèmes d'IA destinés à être "
            "utilisés pour le recrutement ou la sélection de personnes physiques, en particulier pour publier des offres")


def test_annex_citation_names_its_point():
    src = {"S1": _chunk("aiact.en.anxIII.3", "AI Act Annex III", ANNEX, doc="aiact", kind="annex"),
           "S2": _chunk("aiact.fr.anxIII.3", "AI Act Annex III", ANNEX_FR, doc="aiact", kind="annex", lang="fr")}
    assert check_citation("S1", "intended to be used for the recruitment or selection of natural persons", src).ref \
        == "AI Act Annex III, point 4(a)"
    assert check_citation("S1", "used to make decisions affecting terms of work-related relationships", src).ref \
        == "AI Act Annex III, point 4(b)"
    assert check_citation("S1", "public authorities to evaluate eligibility", src).ref == "AI Act Annex III, point 5(a)"
    assert check_citation("S1", "Employment, workers' management and access to self-employment", src).ref \
        == "AI Act Annex III, point 4"
    # Live, 10 Dec: a quote that starts on the point's heading lost the point.
    assert check_citation("S1", "4. Employment, workers' management and access to self-employment: (a) AI systems "
                                "intended to be used for the recruitment", src).ref == "AI Act Annex III, point 4(a)"
    assert check_citation("S2", "destinés à être utilisés pour le recrutement ou la sélection", src).ref \
        == "AI Act Annex III, point 4(a)"
    article = {"S1": A33_1}
    assert check_citation("S1", "not later than 72 hours after having become aware of it", article).ref == "GDPR Art. 33(1)"


def test_square_bracket_references_are_read_and_dropped_too():
    """Live, 10 Dec: "- Keep the logs. [AI Act Art. 26(6)]" kept the bracket in the text and escaped the check."""
    text = tidy_layout("- Keep the logs. [AI Act Art. 26(6)]\n- Tell applicants. [AI Act Art. 26(11); GDPR Art. 22]")
    assert "[" not in text and uncited_provisions(text, [A26_1]) == ["GDPR Art. 22"]
    assert tidy_layout("See [S2] and the list [a), b)].") == "See and the list [a), b)]."


def test_also_check_names_linked_duties_only_where_flagged():
    def ask(question, chunks):
        llm = FakeLLM(lambda m: json.dumps({"status": "answered", "answer": "x", "citations": []}))
        answer_question(question, index=BM25Index(chunks), llm=llm, lang="en", full_articles=False,
                        expand_opening=False)
        return llm.calls[0][-1]["content"]

    assert "ALSO CHECK: AI Act Art. 50(1)" in ask("We built a chatbot: what must we do as deployer?", [A26_1, A50_1])
    assert "ALSO CHECK" not in ask("A personal data breach: what must we do?", [A33_1, A33_5, A34_1])


def test_unquoted_annex_or_recital_named_for_context_is_not_counted():
    assert uncited_provisions("Deployers follow the instructions for use (Annex III; Recital 85).", [A26_1]) == []


def test_date_heading_is_checked_against_the_items_under_it():
    """Live, 10 Dec: "Ongoing (already in force from 2 February 2025):" over "- AI literacy." was checked against the
    high-risk topic named earlier, and a correct answer lost its "verified" status."""
    from copilot import dates

    assert dates.check_answer("The tool is high-risk; duties apply from 2 December 2027.\n\n"
                              "Ongoing (already in force from 2 February 2025):\n- AI literacy.") == []
    wrong = dates.check_answer("The tool is high-risk.\n\nBefore go-live (from 2 August 2026):\n- Assign human oversight.")
    assert [i.date for i in wrong] == ["2026-08-02"]


def test_closing_citations_pointer_is_dropped():
    """Live, 10 Dec: an HR answer ended with "Citations provided below." (the quotations are cards below it)."""
    from copilot.answer import _TRAILING_LABEL

    for tail in ("Citations provided below.", "See the quotes below.", "Sources ci-dessous.", "Citations:",
                 "Voir les extraits ci-dessous", "Citations: see attached exact quotes."):
        assert _TRAILING_LABEL.sub("", f"- Keep the logs.\n\n{tail}") == "- Keep the logs.", tail
    for keep in ("Sources of law differ by Member State.", "Citations to the GDPR are shown with each card, too."):
        assert _TRAILING_LABEL.sub("", f"- Keep the logs.\n\n{keep}").endswith(keep), keep
