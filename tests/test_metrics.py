from copilot.evals.metrics import summarize


def _row(status: str, qtype: str = "answerable") -> dict:
    return {"type": qtype, "gold_refs": ["GDPR Art. 17"], "status": status, "gold_cited": status == "verified",
            "n_valid_citations": 1 if status == "verified" else 0, "n_rejected_citations": 0}


def test_only_real_answers_count_as_answered():
    rows = [_row("verified"), _row("unverified"), _row("unavailable"), _row("refused")]
    assert summarize("rag", rows)["answerable"]["answered_rate"] == 0.25


def test_completion_excludes_partial_answers_and_accounts_for_all_repair_calls():
    usage = {"input_tokens": 1, "review": {"input_tokens": 2}, "repair": {"input_tokens": 3, "review": {"input_tokens": 4}}}
    rows = [_row("verified") | {"coverage": c, "elapsed_s": i} for i, c in enumerate(("complete", "partial", "conditional"), 1)]
    rows[0].update(usage=usage, correction="incomplete")
    s = summarize("rag", rows + [_row("unverified")])
    assert s["answerable"]["completion_rate"] == .25 and s["answerable"]["corrected_complete"] == 1
    assert s["end_to_end_s"] == {"median": 2, "p95": 3} and s["tokens"]["input"] == 10


def test_helper_and_review_generated_replacement_usage_is_counted_once():
    usage = {"input_tokens": 10, "output_tokens": 5, "cached": True,
             "helpers": [{"input_tokens": 7, "output_tokens": 2}],
             "review": {"input_tokens": 15, "output_tokens": 12},
             "repair": {"from_review": True, "review": {"input_tokens": 20, "output_tokens": 6}}}
    totals = summarize("rag", [_row("verified") | {"usage": usage}])["tokens"]
    assert totals == {"input": 52, "output": 25, "uncached_input": 42, "uncached_output": 20, "cached_calls": 1}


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
