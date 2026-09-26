import httpx
import pytest

from copilot import dify
from copilot.evals import metrics
from copilot.evals.export_dify import DELIMITER, blocks

REPLY = {
    "answer": "Yes. The data subject may obtain erasure without undue delay [GDPR Art. 17(1)], subject to exceptions [RGPD, article 17(3)].",
    "metadata": {
        "usage": {"prompt_tokens": 900, "completion_tokens": 60},
        "retriever_resources": [
            {"content": "[GDPR Art. 17(1)] GDPR — Article 17\n1. The data subject shall have the right...", "score": 0.8},
            {"content": "[GDPR Recital 65] GDPR — Recital 65\nA data subject should have...", "score": 0.6},
            {"content": "no header here", "score": 0.1},
        ],
    },
}
Q = {"gold_refs": ["GDPR Art. 17"]}


def test_parse_reply_maps_refs_status_usage():
    res = dify.parse_reply("q", "en", REPLY)
    assert res.status == "answered"
    assert res.citations == [{"ref": "GDPR Art. 17"}]  # both bracket forms normalised, deduplicated
    assert res.retrieved_refs == ["GDPR Art. 17"]  # recitals are not article refs
    assert res.usage == {"input_tokens": 900, "output_tokens": 60}
    row = metrics.dify_row(Q, res)
    assert row["gold_cited"] and row["gold_retrieved"] and row["wrong_refs"] == []


def test_insufficient_marker_is_a_refusal_and_empty_is_an_error():
    res = dify.parse_reply("q", "fr", {"answer": "INSUFFICIENT_SOURCES Les sources ne couvrent pas ce point."})
    assert res.status == "refused" and res.answer.startswith("Les sources")
    assert dify.parse_reply("q", "fr", {"answer": ""}).status == "error"


def test_refs_found_in_prose_when_no_brackets():
    res = dify.parse_reply("q", "en", {"answer": "Under AI Act Article 50, providers must inform users."})
    assert res.citations == [{"ref": "AI Act Art. 50"}]


def test_client_caches_and_stops_on_client_error(monkeypatch, tmp_path):
    monkeypatch.setattr(dify, "CACHE", tmp_path)
    calls = []

    def fake_post(url, **kw):
        calls.append(kw["json"]["query"])
        if kw["json"]["query"] == "bad":
            return httpx.Response(401, text="invalid key")
        return httpx.Response(200, json=REPLY)

    monkeypatch.setattr(dify.httpx, "post", fake_post)
    client = dify.DifyClient(api_key="app-test")
    assert client.ask("q", "en").status == "answered"
    again = client.ask("q", "en")
    assert again.usage.get("cached") and calls == ["q"]
    with pytest.raises(dify.DifyError, match="401"):
        client.ask("bad", "en")
    assert calls == ["q", "bad"]  # 401 is not retried


def test_export_blocks_start_with_ref_header():
    chunks = [{"doc": "gdpr", "lang": "en", "ref": "GDPR Art. 17(1)", "header": "GDPR — Article 17", "text": " 1. Erasure. "}]
    out = blocks(chunks)
    assert out == {"gdpr_en.txt": ["[GDPR Art. 17(1)] GDPR — Article 17\n1. Erasure."]}
    assert DELIMITER not in out["gdpr_en.txt"][0]
