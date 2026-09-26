import pytest

from copilot.pii import redact


@pytest.mark.parametrize(
    "text, label, leaked",
    [
        ("Contact me at jean.dupont@example.fr please", "EMAIL", "jean.dupont@example.fr"),
        ("Mon numéro est 06 12 34 56 78.", "PHONE", "06 12 34 56 78"),
        ("Call +33 6 12 34 56 78 tomorrow", "PHONE", "+33 6 12 34 56 78"),
        ("IBAN FR76 3000 6000 0112 3456 7890 189 pour le virement", "IBAN", "FR76 3000 6000 0112 3456 7890 189"),
        ("Mon NIR est 1 85 05 78 006 084 91", "NIR", "1 85 05 78 006 084 91"),
        ("NIR avec clé erronée 1 85 05 78 006 084 36", "NIR", "1 85 05 78 006 084 36"),  # typo in key: still redacted
        ("Card 4539 1488 0343 6467 was charged", "CARD", "4539 1488 0343 6467"),
        ("The server 192.168.10.25 logged it", "IP", "192.168.10.25"),
        ("Je m'appelle Claire Martin et je veux mes données", "NAME", "Claire Martin"),
        ("Mme Durand demande l'effacement", "NAME", "Durand"),
        ("My name is John Smith", "NAME", "John Smith"),
    ],
)
def test_redacts_personal_data(text, label, leaked):
    out, found = redact(text)
    assert leaked not in out
    assert f"[{label}]" in out
    assert label in found


@pytest.mark.parametrize(
    "text",
    [
        "Under Article 83(5), fines can reach EUR 20 000 000 or 4 % of turnover.",
        "Regulation (EU) 2016/679 (CELEX 32016R0679) applies from 25 May 2018.",
        "Notify within 72 hours under Article 33(1); see also Article 6(1)(f).",
        "Le règlement (UE) 2024/1689 s'applique à partir du 2 août 2026.",
        "Quelles sont les obligations de l'article 50, paragraphe 1 ?",
        "My name is used in the register of processing activities.",
        "FR76 3000 6000 0112 3456 7890 180 is not a valid IBAN",
        "1234 5678 9012 3456 fails the Luhn check",
    ],
)
def test_leaves_legal_text_and_invalid_numbers_alone(text):
    out, found = redact(text)
    assert out == text and found == []


def test_answer_pipeline_never_sends_pii_to_llm():
    import json

    from copilot.answer import answer_question
    from copilot.llm import FakeLLM
    from copilot.retrieval import BM25Index

    chunks = [{"chunk_id": "gdpr.en.art17.1", "lang": "en", "header": "GDPR — Article 17: Right to erasure",
               "text": "The data subject shall have the right to obtain from the controller the erasure of personal data",
               "ref": "GDPR Art. 17(1)", "article_ref": "GDPR Art. 17", "kind": "article"}]
    llm = FakeLLM(lambda m: json.dumps({"status": "answered", "answer": "x", "citations": [
        {"source": "S1", "quote": "the right to obtain from the controller the erasure of personal data"}]}))
    res = answer_question("My name is John Smith (john@example.com): right to erasure?", index=BM25Index(chunks), llm=llm, lang="en")
    sent = json.dumps(llm.calls)
    assert "John Smith" not in sent and "john@example.com" not in sent
    assert res.redactions == ["EMAIL", "NAME"]
    assert "john@example.com" not in res.question
