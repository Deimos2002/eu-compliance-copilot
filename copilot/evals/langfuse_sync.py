"""Publish the gpt-5-mini benchmark to Langfuse: the question set as a dataset, one run per configuration
(RAG copilot, closed-book), a trace per question and its scores.

Nothing is re-asked: the answers come from the saved runs and the verdicts from the committed labels
(eval/benchmarks/), so publishing costs no model call. The live API is not traced; its users' questions are
never sent anywhere.

    python -m copilot.evals.langfuse_sync

Needs LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY and LANGFUSE_HOST in .env and the `langfuse` extra.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any, TypeVar

from copilot.config import EVAL_DIR, RESULTS, load_dotenv
from copilot.evals import dataset, metrics
from copilot.status import is_declined

DATASET = "copilot-benchmark"
RUNS_DIR = RESULTS / "evals" / "runs"
RAG_RUN = "20260927-004531_draft_live_gpt5mini_all"          # live Azure deployment (revision v9), answers.jsonl
CLOSED_RUN = "20260927-011030_draft_closed_book_bm25_all"   # gpt-5-mini without retrieval, rows.jsonl
LABELS = {"rag": EVAL_DIR / "benchmarks" / "gpt5mini_live_draft.claude-opus-5-5.jsonl",
          "closed_book": EVAL_DIR / "benchmarks" / "gpt5mini_closed_book_draft.claude-opus-5-5.jsonl"}
# Grade as a number, for averages in Langfuse; the categorical verdict is kept alongside.
VERDICT_SCORE = {"correct": 1.0, "correct_refusal": 1.0, "partially_correct": 0.5, "incorrect": 0.0, "refused": 0.0,
                 "answered_out_of_scope": 0.0}   # an out-of-scope question answered instead of declined

Score = tuple[str, Any, str, str | None]   # (name, value, data type, comment)


@dataclass
class Answer:
    """One saved answer, whatever the configuration."""
    text: str
    status: str
    model: str
    usage: dict
    scores: list[Score]
    output: dict = field(default_factory=dict)


# --- dataset items ------------------------------------------------------------------------------------------

def items(questions: list[dict]) -> dict[str, tuple[dict, dict, dict]]:
    """{question id: (input, expected output, metadata)}."""
    out = {}
    for q in questions:
        doc = "AI Act" if any(r.startswith("AI Act") for r in q["gold_refs"]) else "GDPR" if q["gold_refs"] else None
        out[q["id"]] = ({"question": q["question"], "lang": q["lang"]},
                        {"expected": q["expected"], "gold_refs": q["gold_refs"]},
                        {"type": q["type"], "slice": q.get("slice"), "doc": doc})
    return out


# --- scores -------------------------------------------------------------------------------------------------

def verdict_scores(label: dict | None) -> list[Score]:
    """The second model's verdict (Claude Opus 5.5 against the article text; a model, not a lawyer)."""
    if not label:
        return []
    comment = label.get("note") or None
    return [("judge_verdict", label["label"], "CATEGORICAL", comment),
            ("judge_score", VERDICT_SCORE.get(label["label"], 0.0), "NUMERIC", comment)]


def usage_scores(usage: dict) -> list[Score]:
    counts = metrics.token_counts([usage])
    return [("tokens", float(counts["input"] + counts["output"]), "NUMERIC", None),
            ("latency_s", float(usage.get("latency_s", 0.0)), "NUMERIC", None)]


def rag_answer(q: dict, saved: dict) -> Answer:
    """An answer of the live copilot, scored with the same metrics as the evaluation runner."""
    res = SimpleNamespace(status=saved["status"], citations=saved.get("citations") or [],
                          rejected=saved.get("rejected") or [], answer=saved.get("answer", ""), usage=saved.get("usage") or {})
    row = metrics.rag_row(q, res)
    scores: list[Score] = [("verified", float(row["status"] == "verified"), "BOOLEAN", row["status"])]
    if q["gold_refs"]:
        scores.append(("gold_cited", float(row["gold_cited"]), "BOOLEAN", ", ".join(row["cited_refs"]) or None))
    total = row["n_valid_citations"] + row["n_rejected_citations"]
    if total:
        scores.append(("citation_validity", row["n_valid_citations"] / total, "NUMERIC",
                       "; ".join(row["rejected_reasons"]) or None))
    if q["type"] == "unanswerable":
        scores.append(("declined", float(is_declined(row["status"])), "BOOLEAN", None))
    output = {"answer": res.answer, "status": res.status,
              "citations": [{"ref": c["ref"], "quote": c.get("quote", "")} for c in res.citations]}
    return Answer(res.answer, res.status, saved.get("model", "gpt-5-mini"), res.usage, scores + usage_scores(res.usage), output)


def closed_answer(q: dict, row: dict) -> Answer:
    scores: list[Score] = []
    if q["gold_refs"]:
        scores.append(("gold_cited", float(bool(row.get("gold_cited"))), "BOOLEAN", ", ".join(row.get("cited_refs") or []) or None))
        scores.append(("wrong_refs", float(len(row.get("wrong_refs") or [])), "NUMERIC", ", ".join(row.get("wrong_refs") or []) or None))
    if q["type"] == "unanswerable":
        scores.append(("declined", float(is_declined(row.get("status", ""))), "BOOLEAN", None))
    usage = row.get("usage") or {}
    output = {"answer": row.get("answer", ""), "status": row.get("status"), "cited_refs": row.get("cited_refs")}
    return Answer(row.get("answer", ""), row.get("status", ""), "gpt-5-mini", usage, scores + usage_scores(usage), output)


# --- loading the saved runs ---------------------------------------------------------------------------------

def _jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]


def load_runs(runs_dir: Path = RUNS_DIR) -> dict[str, dict[str, dict]]:
    """{"rag": {qid: saved answer}, "closed_book": {qid: saved row}}."""
    rag = {a["q"]["id"]: a["r"] for a in _jsonl(runs_dir / RAG_RUN / "answers.jsonl")}
    closed = {r["id"]: r for r in _jsonl(runs_dir / CLOSED_RUN / "rows.jsonl")}
    return {"rag": rag, "closed_book": closed}


def load_labels() -> dict[str, dict[str, dict]]:
    return {mode: {label["qid"]: label for label in _jsonl(path)} for mode, path in LABELS.items()}


# --- publishing (client-agnostic, tested with a fake) --------------------------------------------------------

T = TypeVar("T")
RATE_LIMIT_ATTEMPTS = 6


def _rate_limited(sleep: Callable[[float], None], call: Callable[..., T], *args: Any, **kwargs: Any) -> T:
    """Langfuse caps API calls per minute (100 on the free plan) and a full publish needs more:
    on a 429, wait as long as it says and try again."""
    for attempt in range(RATE_LIMIT_ATTEMPTS):
        try:
            return call(*args, **kwargs)
        except Exception as exc:
            if getattr(exc, "status_code", None) != 429 or attempt == RATE_LIMIT_ATTEMPTS - 1:
                raise
            body = getattr(exc, "body", None)
            details = body.get("details") if isinstance(body, dict) else None
            sleep(float((details or {}).get("retryAfterSeconds") or 60) + 1)
    raise AssertionError("unreachable")


def _enter(stack: contextlib.ExitStack, open_context: Callable[..., Any], **kwargs: Any) -> Any:
    """A fresh context each attempt: a context manager whose entry failed cannot be entered again."""
    return stack.enter_context(open_context(**kwargs))


def publish(client, questions: list[dict], runs: dict[str, dict[str, dict]], labels: dict[str, dict[str, dict]],
            run_names: dict[str, str], metadata: dict, sleep: Callable[[float], None] = time.sleep) -> dict[str, dict]:
    """Create the dataset, then one dataset run per configuration with a generation and the scores per item."""
    by_id = {q["id"]: q for q in questions}
    _rate_limited(sleep, client.create_dataset, name=DATASET, metadata=metadata,
                  description="GDPR and EU AI Act questions (FR/EN): answerable, unanswerable and false-premise, "
                              "with the expected articles.")
    for qid, (inp, expected, meta) in items(questions).items():
        _rate_limited(sleep, client.create_dataset_item, dataset_name=DATASET, id=f"{DATASET}-{qid}", input=inp,
                      expected_output=expected, metadata=meta | {"qid": qid})
    ds = _rate_limited(sleep, client.get_dataset, DATASET)
    build: dict[str, Callable[[dict, dict], Answer]] = {"rag": rag_answer, "closed_book": closed_answer}
    summary: dict[str, dict] = {}
    for mode, run_name in run_names.items():
        counts: dict[str, int] = {"items": 0, "judged": 0}
        for item in ds.items:
            key = (item.metadata or {}).get("qid")
            if key not in by_id or key not in runs[mode]:
                continue  # an item left from an earlier version of the question set, or no answer in this run
            q, label = by_id[key], labels[mode].get(key)
            ans = build[mode](q, runs[mode][key])
            with contextlib.ExitStack() as stack:
                # the run item is created on entering the run, before it yields: a rejected entry is safe to retry
                root = _rate_limited(sleep, _enter, stack, item.run, run_name=run_name, run_metadata=metadata | {"mode": mode})
                with client.start_as_current_observation(
                        name="answer", as_type="generation", model=ans.model, input=item.input, output=ans.output,
                        usage_details={"input": int(ans.usage.get("input_tokens", 0)),
                                       "output": int(ans.usage.get("output_tokens", 0))},
                        metadata={"original_latency_s": ans.usage.get("latency_s"), "status": ans.status}):
                    pass
                root.update_trace(name=f"{DATASET}/{key}", input=item.input, output=ans.output,
                                  tags=[mode, q["type"]], metadata={"source": "saved run", "type": q["type"]})
                for name, value, data_type, comment in ans.scores + verdict_scores(label):
                    root.score_trace(name=name, value=value, data_type=data_type, comment=comment,
                                     metadata={"labeler": label.get("labeler")} if name.startswith("judge") and label else None)
            counts["items"] += 1
            counts["judged"] += label is not None
            if label:
                counts[label["label"]] = counts.get(label["label"], 0) + 1
        summary[run_name] = counts
    client.flush()
    return summary


def main() -> None:
    load_dotenv()
    if not (os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY")):
        sys.exit("Langfuse is not configured: set LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY and LANGFUSE_HOST in .env.")
    try:
        from langfuse import get_client
    except ImportError:
        sys.exit("Install the extra first: pip install -e .[langfuse]")
    client = get_client()
    if not client.auth_check():
        sys.exit("Langfuse rejected the keys (check LANGFUSE_HOST: https://cloud.langfuse.com for the EU region).")
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M")
    questions = dataset.load("draft")
    run_names = {"rag": f"rag · gpt-5-mini · live v9 · {stamp}", "closed_book": f"closed-book · gpt-5-mini · {stamp}"}
    metadata = {"dataset_hash": dataset.dataset_hash("draft"), "judge": "claude-opus-5-5 (model, not human)",
                "rag_run": RAG_RUN, "closed_book_run": CLOSED_RUN, "published_at": stamp}
    print(json.dumps(publish(client, questions, load_runs(), load_labels(), run_names, metadata), indent=1))


if __name__ == "__main__":
    main()
