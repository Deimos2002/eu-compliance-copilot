import json

import pytest

from copilot.answer import AnswerResult, answer_question, with_linked_provisions, without_bracket_refs
from copilot.claims import issue, screen
from copilot.config import CHUNKS, EVAL_DIR
from copilot.llm import FakeLLM, LLMError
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


def ask(reviewer):
    model = FakeLLM(lambda _: json.dumps({"answer": "Document the breach.\nRecord the facts.",
                                         "citations": [{"source": "S1", "quote": QUOTE}]}))
    return answer_question("Document a breach?", index=BM25Index([CHUNK]), llm=model, reviewer=reviewer)


def test_line_check_uses_complete_source_and_retains_labels():
    reviewer = FakeLLM(lambda _: '{"verdict":"supported","sources":[["S1"],["S1"]]}')
    result = ask(reviewer)
    assert result.status == "verified" and result.line_sources == [["S1"], ["S1"]]
    assert result.usage["review"]["model"] == reviewer.model
    assert QUOTE in reviewer.calls[0][1]["content"]


@pytest.mark.parametrize("reply", ['{"verdict":"unsupported"}', '{"verdict":"incomplete"}', "invalid", "[]",
                                   '{"verdict":"supported","sources":[[{}],["S1"]]}',
                                   '{"verdict":"supported","sources":[["S1"]]}',
                                   '{"verdict":"supported","sources":[["S1"],["S8"]]}', None])
def test_review_failure_withholds_claim_and_shows_law(reply):
    def respond(_):
        if reply is None:
            raise LLMError("private provider error")
        return reply
    result = ask(FakeLLM(respond))
    assert result.status == "unverified" and not result.citations
    assert "Document the breach" not in result.answer and "private" not in result.answer
    assert result.extracts[0]["text"] == QUOTE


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
