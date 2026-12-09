from copilot.evals.metrics import summarize


def _row(status: str, qtype: str = "answerable") -> dict:
    return {"type": qtype, "gold_refs": ["GDPR Art. 17"], "status": status, "gold_cited": status == "verified",
            "n_valid_citations": 1 if status == "verified" else 0, "n_rejected_citations": 0}


def test_only_real_answers_count_as_answered():
    rows = [_row("verified"), _row("unverified"), _row("unavailable"), _row("refused")]
    assert summarize("rag", rows)["answerable"]["answered_rate"] == 0.25


def test_provider_outages_are_errors_and_every_status_is_counted():
    rows = [_row("verified"), _row("unavailable"), _row("error"), _row("off_topic", "unanswerable")]
    s = summarize("rag", rows)
    assert s["errors"] == 2
    assert s["status_counts"] == {"verified": 1, "partially_verified": 0, "unverified": 0, "refused": 0,
                                  "off_topic": 1, "clarify": 0, "about": 0, "unavailable": 1, "error": 1}


def test_an_unknown_status_is_not_counted_as_answered():
    assert summarize("rag", [_row("verifed")])["answerable"]["answered_rate"] == 0.0


def test_unverified_counts_as_a_refusal_of_an_unanswerable_question():
    rows = [_row("refused", "unanswerable"), _row("unverified", "unanswerable"), _row("verified", "unanswerable")]
    assert summarize("rag", rows)["unanswerable"]["refusal_rate"] == 0.667
