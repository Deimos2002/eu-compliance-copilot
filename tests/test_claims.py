import json

import pytest

from copilot import guides
from copilot.answer import AnswerResult, answer_question, with_linked_provisions, without_bracket_refs
from copilot.claims import Feedback, fallback_passages, issue, qualifications, screen
from copilot.config import CHUNKS, EVAL_DIR
from copilot.llm import BudgetExhausted, FakeLLM, LLMError
from copilot.retrieval import BM25Index, Hit

BASELINE = [json.loads(row) for row in (EVAL_DIR / "benchmarks/claim-failures.jsonl").read_text("utf8").splitlines()]
QUOTE = "The controller shall document any personal data breaches, comprising the facts relating to the personal data breach."
CHUNK = {"chunk_id": "gdpr.en.art33.5", "ref": "GDPR Art. 33(5)", "doc": "gdpr", "lang": "en",
         "kind": "article", "article_ref": "GDPR Art. 33", "paragraph": 5, "header": "Breach", "text": QUOTE}


def test_live_failures_are_detected_despite_matching_quotes():
    assert {q["id"]: issue(q["question"], q["answer"], {c["ref"].split("(")[0] for c in q["citations"]}) for q in BASELINE} == {
        "q009": "effects", "q010": "contract", "q027": "incident"}


def test_scope_and_deadline_controls():
    refs = {"AI Act Art. 73"}
    answer = ("Report immediately once a causal link is established or reasonably likely, within 15 days of awareness.\n"
              "Widespread infringement or serious and irreversible disruption of critical infrastructure: immediately, within two days.\n"
              "Death: immediately upon establishing or suspecting a causal link, within ten days.")
    assert issue("When must I report?", answer, refs) is None
    for wrong in ("Death: 15 days.", "Serious incident: two days.", "Incident grave : 2 jours.", "Critical infrastructure: 10 days."):
        assert issue("When must I report?", answer + "\n" + wrong, refs) == "incident"
    assert issue("Décision automatisée ?", "Effets juridiques ou impact similaire significatif.", {"GDPR Art. 22"}) is None
    assert issue("What must the contract contain?", "Controller rights and obligations; opportunity to object.",
                 {"GDPR Art. 28"}) is None
    assert without_bracket_refs("Les mesures (sécurité) (Art. 28(3))).") == "Les mesures (sécurité)."


@pytest.mark.parametrize("q,answer,expected", [
    ("Death?", "On death, report within ten days instead of the usual 15 days.", None),
    ("Quel délai en cas de décès ?", "Dans les 10 jours au lieu de 15 jours.", None),
    ("When must I report a death?", "Within 12 days.", "incident"),
    ("Un décès ?", "Dans les douze jours.", "incident"),
    ("Death?", "Within 15 days.", "incident"),
    ("Death?", "Death: ten days. Death: 12 days.", "incident"),
    ("Death?", "Death: 10 hours.", "incident"),
    ("Décès ?", "Dans les dix heures.", "incident"),
    ("Timing?", "Death: 10 days, widespread infringement: 2 days.", None),
    ("Timing?", "Death: 2 days, widespread infringement: 10 days.", "incident"),
    ("Quel délai pour une violation à grande échelle ?", "Quinze jours.", "incident"),
    ("Quel délai pour une violation à grande échelle ?", "Deux jours.", None),
    ("Widespread infringement?", "Within 10 days.", "incident"),
    ("What is the general rule?", "Report within 15 days.", None),
])
def test_limit_association(q, answer, expected):
    assert issue(q, answer, {"AI Act Art. 73"}) == expected


def test_material_terms_accept_rewording():
    assert issue("What must the contract contain?", "Obligations and the rights of the controller; right to object.",
                 {"GDPR Art. 28"}) is None
    assert issue("Que doit prévoir le contrat ?", "Les droits ainsi que les obligations et la possibilité de s’opposer.",
                 {"GDPR Art. 28"}) is None
    assert issue("Which safeguards for automated decisions?", "Human intervention.", {"GDPR Art. 22"}) is None


def test_breach_risk_exception_cannot_be_replaced_by_a_different_threshold():
    q = "When must a controller notify the supervisory authority?"
    a = "Notify within 72 hours of awareness."
    assert issue(q, a, {"GDPR Art. 33"}) == "breach"
    assert issue(q, a + " Tell people in case of high risk.", {"GDPR Art. 33"}) == "breach"
    assert issue(q, a + " This does not apply if risk is unlikely.", {"GDPR Art. 33"}) is None
    assert issue("Quand notifier l’autorité ?", "Dans les 72 heures.", {"GDPR Art. 33"}) == "breach"


def test_portability_conditions_and_fallback_order():
    q = "When can I have data sent directly to another controller?"
    refs = {"GDPR Art. 20"}
    assert issue(q, "Automated processing based on consent or contract.", refs) == "portability"
    assert issue(q, "Data you provided. Automated processing based on consent and contract.", refs) == "portability"
    assert issue(q, "Data you provided. Automated processing based on consent or contract.", refs) is None
    chunks = [{"ref": f"GDPR Art. 20({p})"} for p in (2, 1, 4, 3)]
    assert [c["ref"] for c in fallback_passages(q, chunks)] == sorted(c["ref"] for c in chunks)


@pytest.mark.parametrize("ref,q,partial,missing", [
    ("GDPR Art. 16", "Puis-je faire compléter des données incomplètes ?",
     "Oui, y compris par une déclaration complémentaire.", " Il faut tenir compte des finalités du traitement."),
    ("GDPR Art. 16", "Can incomplete data be completed?",
     "Yes, taking account of processing purposes.", " You may provide a supplementary statement."),
    ("GDPR Art. 20", "When can I send data directly to another controller?",
     "Where technically feasible, respecting others' rights and excluding public tasks.", " Erasure rights remain intact."),
    ("GDPR Art. 20", "Quelles conditions pour la portabilité ?",
     "Si possible, sauf mission publique et sous réserve des droits des tiers.", " Le droit à l’effacement est préservé."),
    ("GDPR Art. 8", "L’âge du consentement pour un enfant est-il de 16 ans ?",
     "En principe 16 ans, mais la loi nationale peut descendre à 13 ans.", " En dessous, accord du titulaire de l’autorité parentale."),
    ("AI Act Art. 4", "Which staff need AI literacy?",
     "Staff of providers and deployers need literacy.", " Those organisations must take measures to support it."),
])
def test_missing_qualifications_trigger_precise_repairs(ref, q, partial, missing):
    reminder = qualifications(q, {ref})
    assert reminder and qualifications(q, {ref}, partial) == reminder
    assert not qualifications(q, {ref}, partial + missing)
    assert qualifications(q, {ref}, partial + missing, {"GDPR Art. 6"}) == reminder
    assert not qualifications(q, {"GDPR Art. 3"}, partial)


def test_missing_governing_source_cannot_bypass_child_consent_check():
    chunks = {key: CHUNK | {"chunk_id": key, "ref": ref + "(1)", "article_ref": ref}
              for key, ref in [("basis", "GDPR Art. 6"), ("child", "GDPR Art. 8")]}
    res = AnswerResult("Can a child consent online at age 14 under GDPR?", "en", "verified", "Consent is sufficient.",
                       citations=[{"ref": "GDPR Art. 6(1)", "label": "S1"}],
                       sources=[{"label": "S1", "chunk_id": "basis"}, {"label": "S2", "chunk_id": "child"}])
    feedback = Feedback()
    screen(res, chunks, FakeLLM(lambda _: pytest.fail("the governing article was omitted")), feedback)
    assert res.status == "unverified" and "GDPR 8" in feedback.fix


@pytest.mark.skipif(not CHUNKS.exists(), reason="run python -m copilot.ingest")
def test_cross_references_for_conditions_are_available_to_generator():
    from copilot.index import build_index
    index = build_index("bm25_div")
    for key, q, expected in [
        ("gdpr.fr.art8.1", "Quel âge pour un enfant ?", {"GDPR Art. 6(1)"}),
        ("gdpr.en.art20.3", "When is data portability available?", {"GDPR Art. 6(1)", "GDPR Art. 17(1)"}),
        ("gdpr.fr.art30.5", "Une PME doit-elle tenir un registre ?", {"GDPR Art. 9(1)", "GDPR Art. 10"}),
    ]:
        chunk = index.by_id[key]
        hits = with_linked_provisions([Hit(chunk, 1)], index.by_id, q)
        assert {h.chunk["ref"] for h in hits[1:]} == expected
        assert all(h.chunk["lang"] == chunk["lang"] for h in hits)
        assert len(with_linked_provisions(hits, index.by_id, q)) == len(hits)
    assert without_bracket_refs("Consentement (article 6, paragraphe 1, point a)) et service.") == "Consentement et service."
    assert without_bracket_refs("Données (exemple (Art. 6)) et service.") == "Données (exemple) et service."


@pytest.mark.parametrize("fixed", [True, False])
def test_unquoted_reference_needs_a_new_grounded_review(fixed):
    def generate(messages):
        if "REPAIR:" in messages[-1]["content"]:
            assert "Art. 34" in messages[-1]["content"]
            if fixed:
                return '{"status":"answered","answer":"The controller must document the breach.","sources":["S1"]}'
        return '{"status":"answered","answer":"Notify everyone (Art. 34).","sources":["S1"]}'

    model = FakeLLM(generate)
    reviewer = FakeLLM(lambda _: '{"verdict":"supported","coverage":"complete","sources":{"L1":["S1"]}}')
    res = answer_question("Document a breach?", index=BM25Index([CHUNK]), llm=model, reviewer=reviewer)
    assert len(model.calls) == 2 and res.correction == "incomplete" and "Notify everyone" not in str(res.to_dict())
    assert len(reviewer.calls) == int(fixed)
    assert res.status == ("verified" if fixed else "unverified")


@pytest.mark.skipif(not CHUNKS.exists(), reason="run python -m copilot.ingest")
def test_fallback_starts_with_the_relevant_law():
    from copilot.lakehouse import read_chunks
    chunks = [c for c in read_chunks(CHUNKS) if c["lang"] == "fr"]
    for q, expected in [
        ("Incident grave avec décès ?", "AI Act Art. 73(4)"),
        ("Un classement des candidatures à haut risque ?", "AI Act Annex III"),
        ("Retirer son consentement ?", "GDPR Art. 7(3)"),
    ]:
        primary = fallback_passages(q, chunks)
        assert primary[0]["ref"] == expected
        if "candidatures" in q:
            assert "AI Act Art. 6(3)" in [c["ref"] for c in primary]


def ask(reviewer):
    model = FakeLLM(lambda _: json.dumps({"answer": "Document the breach.\nRecord the facts.",
                                         "citations": [{"source": "S1", "quote": QUOTE}]}))
    return answer_question("Document a breach?", index=BM25Index([CHUNK]), llm=model, reviewer=reviewer)


def test_line_check_uses_complete_source_and_retains_labels():
    reviewer = FakeLLM(lambda _: '{"verdict":"supported","sources":{"L1":["S1"],"L2":["S1"]}}')
    result = ask(reviewer)
    assert result.status == "verified" and result.line_sources == [["S1"], ["S1"]]
    assert result.usage["review"]["model"] == reviewer.model
    assert QUOTE in reviewer.calls[0][1]["content"]
    assert result.detail_format is None


@pytest.mark.parametrize("layout", ["details", "timeline", "checklist", "comparison", "unknown", ["details"], None])
def test_only_reviewer_can_enable_details(layout):
    text = "Document the breach.\n\n- Record the facts."
    model = FakeLLM(lambda _: json.dumps({"answer": text, "status": "answered", "sources": ["S1"],
                                         "detail_format": "timeline"}))

    def review(messages):
        body = json.loads(messages[-1]["content"])
        assert body["lines"] == {"L1": "Document the breach.", "L2": "- Record the facts."}
        return json.dumps({"verdict": "supported", "coverage": "complete", "detail_format": layout,
                           "sources": {"L2": ["S1"], "L1": ["S1"]}})

    reviewer = FakeLLM(review)
    result = answer_question("Document a breach?", index=BM25Index([CHUNK]), llm=model, reviewer=reviewer)
    assert len(model.calls) == len(reviewer.calls) == 1
    assert result.answer == text and result.line_sources == [["S1"], ["S1"]]
    assert result.to_dict()["detail_format"] == (layout if layout in ("details", "timeline", "checklist", "comparison") else None)


@pytest.mark.parametrize("coverage", ["partial", "conditional"])
def test_review_cannot_hide_a_coverage_warning_or_question(coverage):
    result = ask(FakeLLM(lambda _: json.dumps({"verdict": "supported", "coverage": coverage, "detail_format": "details",
                                              "sources": {"L1": ["S1"], "L2": ["S1"]}})))
    assert result.coverage == coverage and result.detail_format is None


@pytest.mark.parametrize("text,expected", [
    ("Document the breach.", None),
    ("Yes.\nDocument the breach.", None),
    ("The controller must notify the authority within 72 hours.\nThis does not apply if risk is unlikely.", None),
    ("Notify the authority.\nThe deadline is 72 hours unless risk is unlikely.", None),
    ("The rule applies.\nIt applies from 2 August 2026.", None),
    ("File the form.\nYou have six weeks.", None),
    ("Le délégué peut exercer d’autres missions.\nElles ne doivent pas entraîner de conflit d’intérêts.", None),
    ("Apply the rule.\nAn exception applies to courts.", None),
    ("Oui.\nLa prolongation doit être motivée dans un délai d’un mois.", None),
    ("Yes, the controller can extend the deadline by two months if necessary given the complexity and number of requests."
     "\nExplain the extension within one month of receipt.", None),
    ("Le délai est d’un mois. Expliquez les motifs de la prolongation de deux mois dans le premier mois."
     "\nCette prolongation doit être nécessaire compte tenu de la complexité et du nombre de demandes.", None),
    ("Le délai est d’un mois après réception. Une prolongation de deux mois est possible si nécessaire, selon la "
     "complexité et le nombre de demandes. Expliquez les motifs au cours du premier mois."
     "\nÀ réception : le délai commence.", "timeline"),
])
def test_lead_cannot_rely_on_hidden_qualifications(text, expected):
    # Simulate an overconfident reviewer. Only the presentation should change.
    article = "GDPR Art. 12" if "mois" in text or "months" in text else "GDPR Art. 33"
    chunk = CHUNK | {"article_ref": article}
    res = AnswerResult("What should the controller do?", "fr" if "mois" in text else "en", "verified", text,
                       sources=[{"label": "S1", "chunk_id": chunk["chunk_id"]}],
                       citations=[{"label": "S1", "quote": QUOTE, "ref": article}])
    groups = {f"L{i}": ["S1"] for i in range(1, len(text.splitlines()) + 1)}
    review = {"verdict": "supported", "coverage": "complete", "detail_format": "timeline", "sources": groups}
    screen(res, {chunk["chunk_id"]: chunk}, FakeLLM(lambda _: json.dumps(review)))
    assert res.claim_check == "supported" and res.answer == text and res.detail_format == expected


@pytest.mark.parametrize("lang,question,lead,detail", [
    ("en", "May the controller make it harder to withdraw consent?", "You can withdraw consent at any time.",
     "Withdrawal must be as easy as giving consent."),
    ("fr", "Le retrait du consentement peut-il être plus difficile ?", "Vous pouvez retirer votre consentement à tout moment.",
     "Le retrait doit être aussi simple que le consentement."),
])
def test_withdrawal_condition_in_details_stays_visible(lang, question, lead, detail):
    text = f"{lead}\n{detail}"
    chunk = CHUNK | {"chunk_id": f"gdpr.{lang}.art7.3", "lang": lang, "article_ref": "GDPR Art. 7",
                     "ref": "GDPR Art. 7(3)", "paragraph": 3, "text": text}
    model = FakeLLM(lambda _: json.dumps({"answer": text, "status": "answered", "sources": ["S1"]}))
    reviewer = FakeLLM(lambda _: '{"verdict":"supported","coverage":"complete","detail_format":"details",'
                                '"sources":{"L1":["S1"],"L2":["S1"]}}')
    result = answer_question(question, index=BM25Index([chunk]), lang=lang, llm=model, reviewer=reviewer)
    assert result.claim_check == "supported" and result.answer == text and result.detail_format is None


@pytest.mark.parametrize("groups", [
    {"L2": ["S1"], "L1": ["S1"]}, {"L1": ["S1"]}, {"L2": ["S1"], "L3": ["S1"]},
    {"L1": ["S1"], "L2": ["S9"]}, {"L1": ["S1"], "L2": []}, {"L1": ["S1"], "L2": "S1"},
])
def test_review_must_map_every_numbered_line(groups):
    def review(messages):
        body = json.loads(messages[-1]["content"])
        assert body["lines"] == {"L1": "Document the breach.", "L2": "Record the facts."}
        return json.dumps({"verdict": "supported", "coverage": "complete", "sources": groups, "detail_format": "details"})

    res = ask(FakeLLM(review))
    if groups == {"L1": ["S1"], "L2": ["S1"]}:
        assert res.status == "verified" and res.line_sources == [["S1"], ["S1"]]
    else:
        assert res.status == "unverified" and not res.coverage and not res.line_sources and res.detail_format is None


@pytest.mark.parametrize("marks", ["«»", "“”", '""', "‘’", "''"])
def test_inline_paraphrase_cannot_be_passed_off_as_a_quotation(marks):
    false = f"{marks[0]}The controller shall ignore any personal data breaches{marks[1]}"
    model = FakeLLM(lambda _: json.dumps({"status": "answered", "answer": false, "sources": ["S1"]}))
    reviewer = FakeLLM(lambda _: pytest.fail("The quotation contradicts the actual text"))
    result = answer_question("Document a breach?", index=BM25Index([CHUNK]), llm=model, reviewer=reviewer)
    assert len(model.calls) == 2 and result.status == "unverified" and false not in str(result.to_dict())
    assert "quotation" in model.calls[1][-1]["content"]
    valid = f"{marks[0]}{QUOTE}{marks[1]}"
    model = FakeLLM(lambda _: json.dumps({"status": "answered", "answer": valid, "sources": ["S1"]}))
    result = answer_question("Document a breach?", index=BM25Index([CHUNK]), llm=model,
                             reviewer=FakeLLM(lambda _: '{"verdict":"supported","sources":{"L1":["S1"]}}'))
    assert result.status == "verified"


@pytest.mark.parametrize("quote", ["shall not apply", "controller shall\ndocument any personal data breaches"])
def test_short_or_multiline_quote_cannot_escape_line_checks(quote):
    model = FakeLLM(lambda _: json.dumps({"status": "answered", "answer": f"«{quote}»", "sources": ["S1"]}))
    reviewer = FakeLLM(lambda _: pytest.fail("The quotation cannot be supported on this line"))
    res = answer_question("Document a breach?", index=BM25Index([CHUNK]), llm=model, reviewer=reviewer)
    assert res.status == "unverified" and not res.citations


@pytest.mark.parametrize("reply", ['{"verdict":"unsupported"}', '{"verdict":"incomplete"}', "invalid", "[]",
                                   '{"verdict":"supported","sources":{"L1":[{}],"L2":["S1"]}}',
                                   '{"verdict":"supported","sources":{"L1":["S8"],"L1":["S1"],"L2":["S1"]}}',
                                   '{"verdict":"supported","sources":[["S1"],["S1"]]}', None])
def test_review_failure_withholds_claim_and_shows_law(reply):
    def respond(_):
        if reply is None:
            raise LLMError("private provider error")
        return reply
    result = ask(FakeLLM(respond))
    assert result.status == "unverified" and not result.citations
    assert "Document the breach" not in result.answer and "private" not in result.answer
    assert result.extracts[0]["text"] == QUOTE


@pytest.mark.parametrize("outcome", ["complete", "partial", "conditional", "bad_quote", "bad_label", "refused",
                                     "rejected", "offline", "invalid"])
def test_one_repair_has_to_pass_both_checks(outcome):
    def generate(messages):
        repairing = "REPAIR:" in messages[-1]["content"]
        if repairing:
            assert "missing actor" in messages[-1]["content"] and QUOTE in messages[-1]["content"]
            if outcome == "offline":
                raise LLMError("unavailable")
            if outcome == "invalid":
                return "[]"
        return json.dumps({"status": "insufficient_sources" if repairing and outcome == "refused" else "answered",
                           "answer": "The controller documents the facts." if repairing else "Suspect first draft.",
                           "citations": [{"source": "S1", "quote": "invented" if repairing and outcome == "bad_quote" else QUOTE}]})

    def review(messages):
        if "Suspect first" in messages[-1]["content"] or outcome == "rejected":
            return '{"verdict":"incomplete","fix":"missing actor"}'
        return json.dumps({"verdict": "supported", "coverage": "complete" if outcome == "bad_label" else outcome,
                           "sources": {"L1": ["S2" if outcome == "bad_label" else "S1"]}})

    model, reviewer = FakeLLM(generate), FakeLLM(review)
    res = answer_question("Document a breach?", index=BM25Index([CHUNK]), llm=model, reviewer=reviewer)
    assert len(model.calls) == 2 and res.correction == "incomplete"
    assert "Suspect first" not in str(res.to_dict()) and "missing actor" not in str(res.to_dict())
    if outcome in ("complete", "partial", "conditional"):
        assert res.status == "verified" and res.coverage == outcome and res.line_sources == [["S1"]]
        assert res.answer == "The controller documents the facts." and len(reviewer.calls) == 2
        assert "review" in res.usage and "review" in res.usage["repair"]
    else:
        assert res.status == "unverified" and not res.citations and not res.coverage and res.extracts
        assert "The controller documents the facts." not in res.answer
        assert len(reviewer.calls) == (2 if outcome in ("bad_label", "rejected") else 1)


def test_no_retry_for_review_outage_or_partial_support():
    for reply in ("{}", '{"verdict":"supported","coverage":"partial","sources":{"L1":["S1"],"L2":["S1"]}}'):
        reviewer = FakeLLM(lambda _, reply=reply: reply)
        result = ask(reviewer)
        assert result.correction is None and len(reviewer.calls) == 1
        assert result.coverage != "complete"


@pytest.mark.parametrize("final", ["supported", "unsupported", "missing", "unknown", "bad_type", "unchanged"])
def test_review_can_propose_one_replacement_but_never_approve_it(final):
    original = "Record only the date."
    corrected = "The controller documents the facts of the breach."
    model = FakeLLM(lambda _: json.dumps({"status": "answered", "answer": original, "sources": ["S1"]}))

    def review(messages):
        body = json.loads(messages[-1]["content"])
        if body["lines"] == {"L1": original}:
            assert "replacement" in messages[0]["content"]
            ids = {"missing": [], "unknown": ["S2"], "bad_type": [{}]}.get(final, ["S1"])
            return json.dumps({"verdict": "unsupported",
                               "replacement": {"answer": original if final == "unchanged" else corrected,
                                               "sources": ids, "quote": "fake text"}})
        assert body["lines"] == {"L1": corrected} and QUOTE in body["law"]["S1"]
        assert "replacement" not in messages[0]["content"]
        return json.dumps({"verdict": final, "coverage": "complete", "sources": {"L1": ["S1"]}})

    reviewer = FakeLLM(review)
    res = answer_question("How should a breach be documented?", index=BM25Index([CHUNK]), llm=model, reviewer=reviewer)
    assert len(model.calls) == 1 and res.usage["repair"]["from_review"]
    assert len(reviewer.calls) == (2 if final in ("supported", "unsupported") else 1)
    assert original not in str(res.to_dict()) and "fake text" not in str(res.to_dict())
    if final == "supported":
        assert res.status == "verified" and res.coverage == "complete" and res.answer == corrected
        assert res.citations[0]["quote"] == QUOTE and "review" in res.usage["repair"]
    else:
        assert res.status == "unverified" and corrected not in res.answer and not res.citations


@pytest.mark.parametrize("sources", ["S1", [], ["S2"], ["S1", "S2"], [None], [{}]])
def test_referenced_passages_must_exist_in_this_request(sources):
    model = FakeLLM(lambda _: json.dumps({"status": "answered", "answer": "Invalid.", "sources": sources}))
    reviewer = FakeLLM(lambda _: pytest.fail("invalid source labels cannot proceed to review"))
    res = answer_question("Document a breach?", index=BM25Index([CHUNK]), llm=model, reviewer=reviewer)
    assert not res.citations and "Invalid." not in res.answer
    assert res.extracts[0]["text"] == QUOTE


@pytest.mark.parametrize("approve", [True, False])
@pytest.mark.parametrize("neighbour", [True, False])
def test_citation_only_repair_requires_fresh_review(approve, neighbour):
    other = CHUNK | {"chunk_id": "gdpr.en.art33.2", "paragraph": 2, "ref": "GDPR Art. 33(2)",
                     "text": "The processor shall notify the controller without undue delay after becoming aware of a personal data breach."}
    text = "The controller must document the facts of each breach."
    model = FakeLLM(lambda _: json.dumps({"status": "answered", "answer": text, "sources": ["S1"]}))

    def review(messages):
        body = json.loads(messages[-1]["content"])
        assert body["lines"] == {"L1": text} and QUOTE in body["law"]["S2"]
        if body["cited"] == ["S1"]:
            if neighbour:
                # The French hiring review marked the answer supported using a previously uncited neighbour.
                return '{"verdict":"supported","coverage":"complete","sources":{"L1":["S2"]}}'
            return json.dumps({"verdict": "unsupported", "replacement": {"answer": text, "sources": ["S2"]}})
        assert body["cited"] == ["S2"]
        return json.dumps({"verdict": "supported" if approve else "unsupported", "coverage": "complete", "sources": {"L1": ["S2"]}})

    reviewer = FakeLLM(review)
    res = answer_question("Document a breach?", index=BM25Index([other, CHUNK]), llm=model, reviewer=reviewer)
    assert len(model.calls) == 1 and len(reviewer.calls) == 2
    if approve:
        assert res.status == "verified" and res.line_sources == [["S2"]] and res.citations[0]["quote"] == QUOTE
    else:
        assert res.status == "unverified" and not res.citations and text not in res.answer


@pytest.mark.parametrize("groups", [
    [["S1"], ["S1"]], [["S1"]], [["S1"], []], [["S1"], ["S2"]], [["S1"], "S1"], ["S1", ["S1"]], [["S1"], [{}]],
])
def test_reviewer_replacement_may_group_sources_per_line(groups):
    # Production Article 73 review used nested sources on its proposed correction.
    fixed = "Document the breach.\nRecord the facts."
    model = FakeLLM(lambda _: '{"status":"answered","answer":"Ignore the facts.","sources":["S1"]}')

    def review(messages):
        body = json.loads(messages[-1]["content"])
        if body["lines"] == {"L1": "Ignore the facts."}:
            return json.dumps({"verdict": "unsupported", "replacement": {"answer": fixed, "sources": groups}})
        assert list(body["lines"].values()) == fixed.splitlines() and body["cited"] == ["S1"]
        return '{"verdict":"supported","coverage":"complete","sources":{"L1":["S1"],"L2":["S1"]}}'

    reviewer = FakeLLM(review)
    res = answer_question("Document a breach?", index=BM25Index([CHUNK]), llm=model, reviewer=reviewer)
    assert len(model.calls) == 1
    if groups == [["S1"], ["S1"]]:
        assert res.status == "verified" and len(reviewer.calls) == 2 and res.line_sources == groups
    else:
        assert res.status == "unverified" and len(reviewer.calls) == 1 and not res.citations


@pytest.mark.skipif(not CHUNKS.exists(), reason="run python -m copilot.ingest")
def test_hiring_classification_context_is_narrow_and_complete():
    from copilot.answer import _hiring_sources
    from copilot.index import build_index
    index = build_index("bm25_div")
    for lang, q in [("en", "Is ranking job applicants high risk?"), ("fr", "Une IA de tri des CV est-elle à haut risque ?")]:
        model = FakeLLM(lambda _: "{}")
        res = answer_question(q, lang=lang, index=index, llm=model, reviewer=model)
        assert len(model.calls) == 1 and res.usage.get("guide")
        assert res.status == "unverified"  # empty reviewer output
        assert {s["ref"] for s in res.sources} == {
            "AI Act Annex III", "AI Act Art. 6(2)", "AI Act Art. 6(3)", "AI Act Art. 6(4)", "AI Act Art. 49(2)", "AI Act Art. 113"}
        assert all(index.by_id[s["chunk_id"]]["lang"] == lang for s in res.sources)
        for source in res.sources:
            key = source["chunk_id"]
            changed = index.by_id | {key: index.by_id[key] | {"text": "amended"}}
            assert guides.hiring_draft(q, lang, _hiring_sources(q, lang, changed)) is None
        missing = {k: c for k, c in index.by_id.items() if c["ref"] != "AI Act Art. 6(3)"}
        assert not _hiring_sources(q, lang, missing)
        for more in (" if a human reviews every file?", " si le tri est purement administratif ?"):
            specific = q.rstrip(" ?") + more
            assert guides.hiring_draft(specific, lang, _hiring_sources(specific, lang, index.by_id)) is None
    for q in ["Are high-risk recruitment tools also subject to GDPR?", "What duties apply to high-risk applicant ranking?",
              "Is ranking loan applicants high-risk?", "Is screening university applicants high-risk?",
              "Quel employeur peut utiliser un outil de recrutement à haut risque ?", "Is biometric recruitment high-risk?"]:
        assert not _hiring_sources(q, "fr" if q.startswith("Quel") else "en", index.by_id)


@pytest.mark.skipif(not CHUNKS.exists(), reason="run python -m copilot.ingest")
@pytest.mark.parametrize("lang,q", [
    ("en", "Under the AI Act, is a tool that ranks job applicants high-risk?"),
    ("fr", "Une IA qui filtre les CV pour un recrutement est-elle classée à haut risque ?"),
    ("fr", "Une IA qui trie des CV est-elle classée à haut risque ?"),
    ("fr", "Le classement des candidatures par IA relève-t-il des systèmes à haut risque ?"),
])
def test_hiring_draft_includes_qualifications_and_evidence(lang, q):
    from copilot.index import build_index
    index = build_index("bm25_div")

    def review(messages):
        body = json.loads(messages[-1]["content"])
        labels = {passage.split(":")[0]: label for label, passage in body["law"].items()}
        exception = [labels["AI Act Art. 6(3)"]]
        groups = dict.fromkeys(body["lines"], exception)
        groups["L1"] = [labels["AI Act Annex III"], labels["AI Act Art. 6(2)"]]
        groups["L9"] = [labels["AI Act Art. 6(4)"]]
        groups["L10"] = [labels["AI Act Art. 49(2)"]]
        return json.dumps({"verdict": "supported", "coverage": "complete", "sources": dict(reversed(groups.items()))})

    res = answer_question(q, lang=lang, index=index, llm=FakeLLM(lambda _: pytest.fail("unexpected generation")),
                          reviewer=FakeLLM(review))
    assert res.status == "verified" and res.usage["guide"]
    refs = {c["label"]: c["ref"] for c in res.citations}
    assert {refs[k] for k in res.line_sources[0]} == {"AI Act Annex III", "AI Act Art. 6(2)", "AI Act Art. 113"}
    assert [refs[g[0]] for g in res.line_sources[-2:]] == ["AI Act Art. 6(4)", "AI Act Art. 49(2)"]
    for term in (("2 décembre 2027", "profilage", "par exemple", "sans examen humain approprié", "sur demande", "mandataire")
                 if lang == "fr" else ("2 December 2027", "profiles", "example", "without proper human review",
                                       "on request", "authorised representative")):
        assert term in res.answer


@pytest.mark.parametrize("question,ref,text,expected", [
    ("Le RGPD autorise-t-il des frais ?", "GDPR Art. 12(2)",
     "Il incombe au responsable du traitement de démontrer que la demande est manifestement infondée ou excessive.\n"
     "Lorsque le responsable du traitement n'est pas en mesure d'identifier la personne concernée, il peut refuser "
     "de donner suite à la demande.", "12(2)"),
    ("How soon must a provider report a serious incident involving a high-risk AI system if someone died?",
     "AI Act Art. 73(4)",
     "The provider must report immediately after it has established, or as soon as it suspects, a causal relationship "
     "between the high‑risk AI system and the death, and in any event not later than 10 days after the provider or, "
     "where applicable, the deployer, becomes aware of the serious incident.", "73(4)"),
    ("Quel délai en cas de décès ?", "AI Act Art. 73(4)",
     "Immédiatement dès que le fournisseur ou le déployeur établit ou soupçonne un lien de causalité, "
     "dans les 10 jours après prise de connaissance.", "73(9)"),
    ("Le classement des candidatures par IA relève-t-il des systèmes à haut risque ?", "AI Act Art. 6(3)",
     "détection de constantes sans se substituer ou influencer l’évaluation humaine", "6(3)(c)"),
    ("Is screening job candidates high-risk?", "AI Act Art. 6(3)",
     "Detection of decision patterns without influencing a human assessment.", "6(3)(c)"),
])
def test_review_cannot_accept_known_omissions(question, ref, text, expected):
    chunk = CHUNK | {"ref": ref, "article_ref": ref.split("(")[0], "chunk_id": "test"}
    res = AnswerResult(question, "en", "verified", text, citations=[{"ref": ref, "label": "S1"}],
                       sources=[{"label": "S1", "chunk_id": "test"}])
    feedback = Feedback()
    screen(res, {"test": chunk}, FakeLLM(lambda _: pytest.fail("known omission reached reviewer")), feedback)
    assert res.status == "unverified" and res.claim_check == "incomplete" and expected in feedback.fix
    assert text not in res.answer and not res.citations


@pytest.mark.skipif(not CHUNKS.exists(), reason="run python -m copilot.ingest")
def test_fatal_trigger_names_both_actors_before_the_awareness_limit():
    from copilot.claims import _missing_qualification
    from copilot.index import build_index
    from copilot.retrieval import fold
    index = build_index("bm25_div")
    for lang, q, actors, rights in [
        ("en", "When must I report a death?", "provider or the deployer", "fundamental rights"),
        ("fr", "Quel délai en cas de décès ?", "fournisseur ou le déployeur", "droits fondamentaux"),
    ]:
        # Paragraph 4 overrides paragraph 2. Keep the deployer in the awareness clause in both cases.
        original = " ".join(index.by_id[f"aiact.{lang}.art73.{p}"]["text"] for p in (4, 9, 10)) + " " + rights
        missing_actor = original.replace(actors, actors.split()[0], 1)
        assert not _missing_qualification(fold(q), fold(original), {"AI Act Art. 73"})
        assert "73(4)" in _missing_qualification(fold(q), fold(missing_actor), {"AI Act Art. 73"})


@pytest.mark.skipif(not CHUNKS.exists(), reason="run python -m copilot.ingest")
@pytest.mark.parametrize("repair", [True, False])
def test_specific_hiring_question_needs_review_after_repair(repair):
    from copilot.index import build_index
    index = build_index("bm25_div")
    q = "Is screening job applicants high-risk if the tool detects decision patterns?"
    bad = "Detecting decision patterns is enough for the exception."
    fixed = ("Detecting decision patterns alone is insufficient. The system must not be intended to replace "
             "or influence the completed human assessment without proper human review.")

    def generate(messages):
        repairing = "REPAIR:" in messages[-1]["content"]
        if repairing:
            assert "6(3)(c)" in messages[-1]["content"]
        return json.dumps({"status": "answered", "answer": fixed if repairing and repair else bad,
                           "sources": [f"S{i}" for i in range(1, 7)]})

    def review(messages):
        body = json.loads(messages[-1]["content"])
        assert body["lines"] == {"L1": fixed}
        label = next(k for k, text in body["law"].items() if text.startswith("AI Act Art. 6(3):"))
        return json.dumps({"verdict": "supported", "coverage": "partial", "sources": {"L1": [label]}})

    model, reviewer = FakeLLM(generate), FakeLLM(review)
    res = answer_question(q, lang="en", index=index, llm=model, reviewer=reviewer)
    assert len(model.calls) == 2 and res.correction == "incomplete" and not res.usage.get("guide")
    assert bad not in str(res.to_dict()) and len(reviewer.calls) == int(repair)
    if repair:
        assert res.coverage == "partial" and res.answer == fixed
    else:
        assert res.status == "unverified" and res.extracts and not res.citations


@pytest.mark.skipif(not CHUNKS.exists(), reason="run python -m copilot.ingest")
def test_french_recruitment_quotation_requires_the_article():
    from copilot.claims import _unmatched_quote
    from copilot.index import build_index
    index = build_index("bm25_div")
    citations = [{"quote": index.by_id["aiact.fr.anxIII.3"]["text"]}]
    assert _unmatched_quote("Cas d’usage « recrutement ou sélection ».", citations)
    assert not _unmatched_quote("Cas d’usage « recrutement ou la sélection ».", citations)


def test_no_paid_rewording_of_a_reviewed_refusal(monkeypatch):
    monkeypatch.setenv("COPILOT_PLAIN_REPLIES", "1")
    model = FakeLLM(lambda _: '{"status":"insufficient_sources","answer":"untrusted","sources":[]}')
    res = answer_question("Document a breach?", index=BM25Index([CHUNK]), llm=model, reviewer=model)
    assert res.status == "refused" and "untrusted" not in res.answer and len(model.calls) == 1


@pytest.mark.skipif(not CHUNKS.exists(), reason="run python -m copilot.ingest")
def test_selected_full_passages_preserve_literal_punctuation():
    from copilot.lakehouse import read_chunks
    from copilot.verify import check_citation

    for chunk in read_chunks(CHUNKS):
        check = check_citation("S1", chunk["text"], {"S1": chunk})
        assert check.valid and check.reason == "ok" and check.quote == chunk["text"], chunk["chunk_id"]


def test_mixed_formats_do_not_rescue_a_false_quotation():
    model = FakeLLM(lambda _: json.dumps({"status": "answered", "answer": "Invalid.", "sources": ["S1"],
                                         "citations": [{"source": "S1", "quote": "invented"}]}))
    result = answer_question("Document a breach?", index=BM25Index([CHUNK]), llm=model, reviewer=model)
    assert result.status == "unverified" and not result.citations and len(model.calls) == 1


@pytest.mark.parametrize("stage", ["draft", "review", "repair", "recheck"])
def test_daily_limit_returns_law_and_reset_time(stage):
    def send(messages):
        reviewing = messages[0]["content"].startswith("Review")
        if reviewing:
            if stage == "review" or len(reviewer.calls) > 1:
                raise BudgetExhausted("private error")
            return '{"verdict":"incomplete","fix":"missing actor"}'
        if stage == "draft" or (stage == "repair" and len(model.calls) > 1):
            raise BudgetExhausted("private error")
        return json.dumps({"status": "answered", "answer": f"Draft {len(model.calls)}", "sources": ["S1"]})

    model, reviewer = FakeLLM(send), FakeLLM(send)
    result = answer_question("Document a breach?", index=BM25Index([CHUNK]), lang="en", llm=model, reviewer=reviewer)
    assert result.error_kind == "budget" and "00:00 UTC" in result.answer and "private" not in result.answer
    assert not result.citations and result.extracts[0]["text"] == QUOTE


@pytest.mark.skipif(not CHUNKS.exists(), reason="run python -m copilot.ingest")
@pytest.mark.parametrize("question,refs,terms", [
    ("Un chatbot doit-il indiquer qu’il utilise l’IA ?",
     {"AI Act Art. 50(1)", "AI Act Art. 50(5)", "AI Act Art. 50(6)", "AI Act Art. 113"},
     ["2 août 2026", "évident", "première interaction", "accessibilité", "signalement", "chapitre III", "déployeurs"]),
    ("Quelles pratiques le règlement sur l’IA interdit-il ?",
     {"AI Act Art. 5(1)", "AI Act Art. 5(1a)", "AI Act Art. 5(1b)", "AI Act Art. 5(3)", "AI Act Art. 113"},
     ["2 février 2025", "2 décembre 2026", "notation sociale", "biométrique", "strictement nécessaire"]),
    ("Quand puis-je demander l’effacement de mes données ?",
     {"GDPR Art. 17(1)", "GDPR Art. 17(2)", "GDPR Art. 17(3)", "GDPR Art. 21(1)", "GDPR Art. 21(2)", "GDPR Art. 8(1)"},
     ["autre fondement", "prospection", "liberté d’expression", "recherche", "justice"]),
])
def test_french_examples_supply_qualifications_but_cannot_bypass_review(question, refs, terms):
    from copilot.index import build_index
    index = build_index("bm25_div")
    reviewer = FakeLLM(lambda _: "{}")
    result = answer_question(question, lang="fr", index=index, llm=FakeLLM(lambda _: pytest.fail("unexpected generation")),
                             reviewer=reviewer)
    assert result.usage["guide"] and len(reviewer.calls) == 1
    payload = json.loads(reviewer.calls[0][-1]["content"])
    assert refs <= {text.split(":")[0] for text in payload["law"].values()}
    assert all(t in "\n".join(payload["lines"].values()) for t in terms)
    assert result.status == "unverified" and not result.citations
    supported = {"verdict": "supported", "coverage": "complete",
                 "sources": dict.fromkeys(payload["lines"], payload["cited"])}
    checked = answer_question(question, lang="fr", index=index, llm=FakeLLM(lambda _: pytest.fail("unexpected generation")),
                              reviewer=FakeLLM(lambda _: json.dumps(supported)))
    assert checked.status == "verified" and checked.claim_check == "supported"
    assert len(checked.line_sources) == len(payload["lines"]) and not checked.date_issues
    assert all(c["quote"] == index.by_id[c["chunk_id"]]["text"] for c in checked.citations)
    for source in result.sources:
        key = source["chunk_id"]
        assert guides.draft(question, "fr", index.by_id | {key: index.by_id[key] | {"text": "amended"}}) is None


def test_french_overviews_do_not_replace_specific_questions():
    for q in ["Quand puis-je demander l’effacement de mes données de santé ?",
              "Quelles pratiques le règlement sur l’IA interdit-il dans les écoles ?",
              "Quand puis-je demander l’effacement de mes données et dans quel délai ?"]:
        assert guides.topic(q) is None


@pytest.mark.skipif(not CHUNKS.exists(), reason="run python -m copilot.ingest")
def test_bilingual_drafts_require_sources_and_review():
    from copilot.index import build_index
    index = build_index("bm25_div")
    cases = [(r["question"], r["lang"]) for r in BASELINE] + [
        ("Does GDPR set one age of consent for online services offered to children?", "en"),
        ("Quel âge pour le consentement d’un enfant à un service en ligne selon le RGPD ?", "fr"),
        ("Can the controller charge a fee for additional copies of my data under GDPR?", "en"),
        ("Le RGPD autorise-t-il des frais pour une demande d’accès répétitive ?", "fr"),
        ("Which risks must human oversight prevent for high-risk AI?", "en"),
        ("Quels risques le contrôle humain des systèmes d’IA à haut risque doit-il prévenir ?", "fr"),
        ("Le RGPD permet-il de refuser une décision automatisée ?", "fr"),
        ("What must a data processor agreement under GDPR cover?", "en"),
        ("Quand le fournisseur d’IA à haut risque doit-il signaler un incident grave ?", "fr"),
        ("When should a high-risk AI provider report a serious incident causing death?", "en"),
        ("How soon must a provider report a serious incident involving a high-risk AI system if someone died?", "en"),
        ("Quel délai pour signaler un incident grave d’IA à haut risque pour le fournisseur si une personne décède ?", "fr"),
        ("Quand le fournisseur d’IA à haut risque doit-il signaler un incident grave avec décès ?", "fr"),
        ("Must a chatbot tell users it is AI?", "en"),
        ("Un chatbot doit-il indiquer qu’il utilise l’IA ?", "fr"),
        ("What is the controller's deadline for reporting a personal data breach?", "en"),
        ("Quel délai pour notifier une violation de données à l’autorité ?", "fr"),
    ]

    def check(messages):
        payload = json.loads(messages[-1]["content"])
        assert all(label in payload["law"] for label in payload["cited"])
        return json.dumps({"verdict": "supported", "coverage": "complete",
                           "sources": dict.fromkeys(payload["lines"], payload["cited"])})
    for q, lang in cases:
        reviewer = FakeLLM(check)
        res = answer_question(q, lang=lang, index=index, llm=FakeLLM(lambda _: pytest.fail("unexpected generation")),
                              reviewer=reviewer)
        assert res.status == "verified" and res.coverage == "complete" and len(reviewer.calls) == 1
        assert res.usage["guide"] and len(res.citations) in (2, 3, 4, 5, 6, 8)
        if guides.topic(q) == "death":
            assert "10 " in res.answer and "15 " not in res.answer
            assert "N’attendez pas" not in res.answer and "Do not wait" not in res.answer
            assert "2017/745" in res.answer and "2017/746" in res.answer
            assert all(x in res.answer for x in (("soupçonne", "connaissance", "droits fondamentaux") if lang == "fr"
                                                  else ("suspects", "aware", "fundamental rights")))
        if guides.topic(q) == "child_consent":
            assert {"GDPR Art. 8(1)", "GDPR Art. 8(2)", "GDPR Art. 8(3)", "GDPR Art. 6(1)"} == {c["ref"] for c in res.citations}
            assert all(x in res.answer for x in ("13", "16", "parental"))
        if guides.topic(q) == "access_fees":
            assert {"GDPR Art. 12(4)", "GDPR Art. 12(5)", "GDPR Art. 15(3)", "GDPR Art. 15(4)"} == {c["ref"] for c in res.citations}
            assert all(x in res.answer for x in ("administrati", "excessi", "manifest"))
        if guides.topic(q) == "oversight":
            assert "AI Act Art. 14(2)" in {c["ref"] for c in res.citations}
            assert ("raisonnablement prévisible" if lang == "fr" else "reasonably foreseeable misuse") in res.answer
        if guides.topic(q) == "interaction":
            assert "AI Act Art. 113" in {c["ref"] for c in res.citations}
            assert ("2 août 2026" if lang == "fr" else "2 August 2026") in res.answer
        source = res.sources[0]["chunk_id"]
        assert guides.draft(q, lang, index.by_id | {source: index.by_id[source] | {"text": "amended"}}) is None
    for q in ("What if our processor contract is verbal?", "What is the deadline for death?",
              "Under GDPR what is the age of consent for children online in Ireland?",
              "Quel âge pour le consentement d'un enfant en ligne en France selon le RGPD ?",
              "Does GDPR permit a €50 fee for a second copy?", "Can I charge repeated requests for deletion under GDPR?",
              "Under the AI Act, which risks should human oversight of high-risk AI minimise? Who is liable for misuse?",
              "What must a processor contract include under GDPR and the AI Act?",
              "When must a provider report a high-risk AI serious incident involving critical infrastructure?"):
        assert guides.topic(q) is None


@pytest.mark.skipif(not CHUNKS.exists(), reason="run python -m copilot.ingest")
def test_real_incident_definition():
    from copilot.lakehouse import read_chunks
    by_id = {c["chunk_id"]: c for c in read_chunks(CHUNKS)}
    for lang in ("fr", "en"):
        rule = by_id[f"aiact.{lang}.art73.3"]
        hits = with_linked_provisions([Hit(rule, 1)], by_id, "Incident?")
        assert any("49)" in h.chunk["text"] and "infrastructure" in h.chunk["text"] for h in hits)
        assert all(h.chunk["lang"] == lang for h in hits)
        r = AnswerResult("Incident?", lang, "verified", "Serious incident: two days.",
                         citations=[{"ref": rule["ref"], "label": "S1"}],
                         sources=[{"label": f"S{i}", "chunk_id": h.chunk["chunk_id"]} for i, h in enumerate(hits, 1)])
        reviewer = FakeLLM(lambda _: pytest.fail("No paid call for known errors"))
        screen(r, by_id, reviewer)
        assert r.status == "unverified" and r.claim_check == "incident"
        assert any("infrastructure" in e["text"] for e in r.extracts)
