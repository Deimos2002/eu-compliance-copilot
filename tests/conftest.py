"""The fake models of the tests answer the question itself; only tests/test_locate.py exercises the article picker."""
import pytest


@pytest.fixture(autouse=True)
def _no_article_picker(request, monkeypatch):
    if request.module.__name__.rpartition(".")[2] != "test_locate":
        monkeypatch.setattr("copilot.locate.pick", lambda *a, **k: [])
