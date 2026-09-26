from collections import Counter

from copilot.evals.review import _public, agreement, cohen_kappa, stratified_sample


def _cand(i, verdict, run):
    return {"item_id": f"{run}::q{i}", "run": run, "judge_verdict": verdict, "qid": f"q{i}", "mode": "rag",
            "judge_rationale": "r", "judge_model": "m"}


CANDS = ([_cand(i, "correct", f"run{i % 4}") for i in range(40)]
         + [_cand(100 + i, "partially_correct", f"run{i % 4}") for i in range(6)]
         + [_cand(200 + i, "incorrect", f"run{i % 4}") for i in range(30)])


def test_sample_is_stratified_topped_up_and_deterministic():
    s = stratified_sample(CANDS, 30, seed=1)
    counts = Counter(c["judge_verdict"] for c in s)
    assert len(s) == 30 and len({c["item_id"] for c in s}) == 30
    assert counts["partially_correct"] == 6  # short class: all of it, rest topped up from the others
    assert counts["correct"] >= 10 and counts["incorrect"] >= 10
    assert len({c["run"] for c in s if c["judge_verdict"] == "incorrect"}) == 4  # spread over runs
    assert [c["item_id"] for c in s] == [c["item_id"] for c in stratified_sample(CANDS, 30, seed=1)]


def test_kappa_perfect_chance_and_empty():
    assert cohen_kappa([("correct", "correct"), ("incorrect", "incorrect")]) == 1.0
    assert abs(cohen_kappa([("correct", "correct"), ("correct", "incorrect"),
                            ("incorrect", "correct"), ("incorrect", "incorrect")])) < 1e-9
    assert cohen_kappa([]) is None


def test_agreement_counts_and_disagreements():
    sample = [_cand(1, "correct", "a"), _cand(2, "incorrect", "a"), _cand(3, "partially_correct", "a")]
    human = {"a::q1": {"label": "correct"}, "a::q2": {"label": "partially_correct", "note": "minor"},
             "a::q3": {"label": "partially_correct"}}
    r = agreement(sample, human)
    assert r["n_labelled"] == 3 and r["exact_agreement"] == round(2 / 3, 3)
    assert r["confusion"]["incorrect"]["partially_correct"] == 1
    assert r["incorrect_vs_not_agreement"] == round(2 / 3, 3)
    assert [d["qid"] for d in r["disagreements"]] == ["q2"] and r["disagreements"][0]["human_note"] == "minor"


def test_public_items_hide_the_judge():
    item = _cand(1, "correct", "a") | {"question": "q", "answer": "x"}
    pub = _public(item)
    assert "judge_verdict" not in pub and "judge_rationale" not in pub and "mode" not in pub
    assert pub["question"] == "q"
