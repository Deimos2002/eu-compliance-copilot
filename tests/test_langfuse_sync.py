"""Langfuse publishing of the benchmark, offline: a fake client records what would be sent."""
import contextlib

import pytest

from copilot.evals import langfuse_sync as sync

QUESTIONS = [
    {"id": "q001", "lang": "en", "type": "answerable", "slice": "text", "question": "Breach notification deadline?",
     "gold_refs": ["GDPR Art. 33"], "expected": "answer"},
    {"id": "q031", "lang": "fr", "type": "unanswerable", "slice": "scope", "question": "Taux de TVA ?",
     "gold_refs": [], "expected": "refuse"},
]
RUNS = {
    "rag": {
        "q001": {"status": "verified", "answer": "Within 72 hours.", "model": "gpt-5-mini-2025-08-07",
                 "citations": [{"ref": "GDPR Art. 33(1)", "quote": "not later than 72 hours"}], "rejected": [],
                 "usage": {"input_tokens": 1700, "output_tokens": 180, "latency_s": 1.8}},
        "q031": {"status": "refused", "answer": "", "citations": [], "rejected": [], "usage": {}},
    },
    "closed_book": {
        "q001": {"id": "q001", "status": "answered", "answer": "72 hours.", "cited_refs": ["GDPR Art. 34"],
                 "gold_cited": False, "wrong_refs": ["GDPR Art. 34"], "usage": {"input_tokens": 170, "output_tokens": 170}},
    },
}
LABELS = {"rag": {"q001": {"qid": "q001", "label": "correct", "note": "72h", "labeler": "claude-opus-5-5 (model, not human)"},
                  "q031": {"qid": "q031", "label": "correct_refusal", "note": "", "labeler": "m"}},
          "closed_book": {"q001": {"qid": "q001", "label": "partially_correct", "note": "wrong article", "labeler": "m"}}}


class FakeRoot:
    def __init__(self):
        self.trace, self.scores = {}, []

    def update_trace(self, **fields):
        self.trace.update(fields)

    def score_trace(self, **score):
        self.scores.append(score)


class FakeItem:
    def __init__(self, client, spec):
        self.client, self.id, self.input, self.metadata = client, spec["id"], spec["input"], spec["metadata"]

    @contextlib.contextmanager
    def run(self, run_name, run_metadata=None, run_description=None):
        root = FakeRoot()
        self.client.runs.append((run_name, self.metadata["qid"], root))
        yield root


class FakeLangfuse:
    def __init__(self):
        self.items, self.runs, self.generations, self.flushed = [], [], [], False

    def create_dataset(self, **_):
        pass

    def create_dataset_item(self, *, dataset_name, id, input, expected_output, metadata):
        self.items.append({"id": id, "input": input, "expected_output": expected_output, "metadata": metadata})

    def get_dataset(self, name):
        class Dataset:
            items = [FakeItem(self, i) for i in self.items]
        return Dataset()

    @contextlib.contextmanager
    def start_as_current_observation(self, **fields):
        self.generations.append(fields)
        yield None

    def flush(self):
        self.flushed = True


def _scores(root):
    return {s["name"]: s for s in root.scores}


def test_publish_items_runs_and_scores():
    fake = FakeLangfuse()
    summary = sync.publish(fake, QUESTIONS, RUNS, LABELS, {"rag": "rag-run", "closed_book": "cb-run"}, {"k": "v"})

    assert [i["id"] for i in fake.items] == ["copilot-benchmark-q001", "copilot-benchmark-q031"]
    assert fake.items[0]["expected_output"] == {"expected": "answer", "gold_refs": ["GDPR Art. 33"]}
    assert fake.items[0]["metadata"]["doc"] == "GDPR"
    runs = {(name, qid): root for name, qid, root in fake.runs}
    assert set(runs) == {("rag-run", "q001"), ("rag-run", "q031"), ("cb-run", "q001")}  # q031 has no closed-book row

    rag = _scores(runs[("rag-run", "q001")])
    assert rag["verified"]["value"] == 1.0 and rag["gold_cited"]["value"] == 1.0  # Art. 33(1) counts as Art. 33
    assert rag["judge_verdict"] == {"name": "judge_verdict", "value": "correct", "data_type": "CATEGORICAL",
                                    "comment": "72h", "metadata": {"labeler": "claude-opus-5-5 (model, not human)"}}
    assert rag["judge_score"]["value"] == 1.0 and rag["tokens"]["value"] == 1880.0
    assert _scores(runs[("rag-run", "q031")])["declined"]["value"] == 1.0

    cb = _scores(runs[("cb-run", "q001")])
    assert cb["gold_cited"]["value"] == 0.0 and cb["wrong_refs"]["value"] == 1.0 and cb["judge_score"]["value"] == 0.5
    assert fake.generations[0]["model"] == "gpt-5-mini-2025-08-07" and fake.generations[0]["as_type"] == "generation"
    assert summary["rag-run"] == {"items": 2, "judged": 2, "correct": 1, "correct_refusal": 1} and fake.flushed


def test_committed_labels_load():
    labels = sync.load_labels()
    assert labels["rag"] and labels["closed_book"]
    assert all(lab["label"] in sync.VERDICT_SCORE for mode in labels.values() for lab in mode.values())


def test_saved_runs_match_the_question_set():
    if not (sync.RUNS_DIR / sync.RAG_RUN).exists():
        pytest.skip("saved runs are not committed (results/ is git-ignored)")
    from copilot.evals import dataset

    runs, ids = sync.load_runs(), {q["id"] for q in dataset.load("draft")}
    assert set(runs["rag"]) == ids and set(runs["closed_book"]) == ids


def test_unverified_answer_to_an_unanswerable_question_is_declined():
    runs = {"rag": {"q031": {"status": "unverified", "answer": "", "citations": [], "rejected": [], "usage": {}}}, "closed_book": {}}
    fake = FakeLangfuse()
    sync.publish(fake, QUESTIONS, runs, LABELS, {"rag": "rag-run", "closed_book": "cb-run"}, {})
    roots = {qid: root for _, qid, root in fake.runs}
    assert _scores(roots["q031"])["declined"]["value"] == 1.0


class RateLimited(Exception):
    status_code = 429
    body = {"message": "Rate limit exceeded", "details": {"retryAfterSeconds": 51}}


class RateLimitedLangfuse(FakeLangfuse):
    """Rejects the first dataset item and the first run item, as Langfuse does past its per-minute limit."""

    def __init__(self):
        super().__init__()
        self.rejections = {"item": 1, "run": 1}

    def reject(self, kind):
        if self.rejections[kind]:
            self.rejections[kind] -= 1
            raise RateLimited()

    def create_dataset_item(self, **fields):
        self.reject("item")
        super().create_dataset_item(**fields)

    def get_dataset(self, name):
        client = self

        class Item(FakeItem):
            @contextlib.contextmanager
            def run(self, **fields):
                client.reject("run")
                with super().run(**fields) as root:
                    yield root

        class Dataset:
            items = [Item(self, i) for i in self.items]
        return Dataset()


def test_rate_limited_calls_wait_as_told_and_retry():
    fake, waits = RateLimitedLangfuse(), []
    sync.publish(fake, QUESTIONS, RUNS, LABELS, {"rag": "rag-run", "closed_book": "cb-run"}, {}, sleep=waits.append)
    assert len(fake.items) == 2 and len(fake.runs) == 3
    assert waits == [52, 52]  # retryAfterSeconds plus a second of margin
