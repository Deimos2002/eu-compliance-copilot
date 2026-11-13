import os
import subprocess
import sys

import pytest

from copilot import telemetry
from copilot.config import CHUNKS

needs_corpus = pytest.mark.skipif(not CHUNKS.exists(), reason="run `python -m copilot.ingest` first")


@needs_corpus
def test_gate_passes_with_committed_floors():
    import json

    from copilot.evals.gate import GATES, evaluate

    results = evaluate(json.loads(GATES.read_text(encoding="utf-8")))
    assert results and all(r["ok"] for r in results)


@needs_corpus
def test_gate_fails_on_regression():
    from copilot.evals.gate import evaluate

    cfg = {"retriever": "bm25_div", "split": "all", "floors": {"draft": {"hit@6": 0.999, "mrr": 0.0}}}
    results = evaluate(cfg)
    assert [r["ok"] for r in results] == [False, True]


def test_telemetry_is_noop_without_connection_string(monkeypatch):
    monkeypatch.delenv("APPLICATIONINSIGHTS_CONNECTION_STRING", raising=False)
    assert telemetry.setup() is False
    with telemetry.span("x", a=1) as s:
        assert s is None
    telemetry.set_attrs(None, a=1)  # must not raise


def test_data_and_cache_dirs_are_overridable(tmp_path):
    env = dict(os.environ, COPILOT_DATA_DIR=str(tmp_path / "d"), COPILOT_CACHE_DIR=str(tmp_path / "c"))
    out = subprocess.run(
        [sys.executable, "-c", "from copilot import config; print(config.CHUNKS); print(config.CACHE)"],
        env=env, capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    assert out[0].startswith(str(tmp_path / "d")) and out[1] == str(tmp_path / "c")


def test_app_emits_its_own_info_logs():
    """Uvicorn configures only its own loggers, so without this the request log line
    (id, language, status, latency) and every other copilot INFO record is dropped in the container."""
    import logging

    from copilot.api import create_app

    create_app(index=object(), llm=object())
    assert logging.getLogger("copilot.api").isEnabledFor(logging.INFO)
    assert logging.getLogger("copilot").handlers
