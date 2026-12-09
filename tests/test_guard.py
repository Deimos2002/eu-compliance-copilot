import json

import pytest
from fastapi.testclient import TestClient

from copilot.api import create_app
from copilot.config import CHUNKS
from copilot.evals import dataset
from copilot.guard import assess, has_domain_terms, is_about, is_noise
from copilot.lakehouse import read_chunks
from copilot.llm import FakeLLM, LLMError
from copilot.retrieval import BM25Index


@pytest.fixture(scope="module")
def index():
    return BM25Index(read_chunks(CHUNKS))


def _llm(in_scope=None, relevant=None, fail=False):
    calls = []

    def respond(messages):
        calls.append(messages)
        system = messages[0]["content"]
        if fail:
            raise LLMError("mistral HTTP 429: quota")
        if "input filter" in system:
            return json.dumps({"in_scope": in_scope})
        if "standalone question" in system:
            return json.dumps({"relevant": relevant, "question": "What are the testing obligations under the AI Act?"})
        return json.dumps({"status": "answered", "answer": "x", "citations": []})

    return FakeLLM(respond), calls


def test_noise_and_vocabulary():
    for text in ["test", "ok", "merci !", "hello", "asdfgh", "???", "Bonjour"]:
        assert is_noise(text), text
    for text in ["Quand faut-il désigner un DPO ?", "Must a chatbot say it is an AI?", "Délai de notification d'une violation ?",
                 "Which practices are prohibited under the AI Act?", "Qu'est-ce qu'un système d'IA à haut risque ?"]:
        assert not is_noise(text) and has_domain_terms(text), text
    assert not has_domain_terms("could you write me a hello world script in python")


def test_no_benchmark_question_is_treated_as_noise():
    qs = dataset.load("draft", "all") + dataset.load("claimrag", "all")
    assert not [q["question"] for q in qs if is_noise(q["question"])]
    assert sum(has_domain_terms(q["question"]) for q in qs) / len(qs) > 0.95  # the rest goes to the classifier


def test_off_topic_is_declined_by_the_classifier():
    llm, calls = _llm(in_scope=False)
    assert assess("could you write me a hello world script in python", history=[], llm=llm).kind == "off_topic"
    assert len(calls) == 1


def test_classifier_failure_fails_open():
    llm, _ = _llm(fail=True)
    assert assess("Quelle est la capitale de l'Australie ?", history=[], llm=llm).kind == "ok"


def test_noise_in_a_conversation_is_not_turned_into_a_legal_question(index):
    # The reported failure: "test" after a first exchange was condensed into an AI Act testing question.
    llm, calls = _llm(relevant=True)
    client = TestClient(create_app(index=index, llm=llm))
    r = client.post("/api/ask", json={"question": "test", "lang": "en", "history": [
        {"role": "user", "content": "could you write me a hello world script in python"},
        {"role": "assistant", "content": "The sources do not cover programming."}]}).json()
    assert r["status"] == "clarify" and not r["sources"] and not r["standalone_question"] and calls == []


@pytest.mark.parametrize("text", [
    "what can you do?", "Hi! What can you do for me?", "who are you?", "What is this tool?", "how can you help me?",
    "help", "What are your capabilities?", "what can I ask you?", "Que peux-tu faire ?", "Qu'est-ce que tu peux faire ?",
    "Qui es-tu ?", "À quoi sers-tu ?", "Comment pouvez-vous m'aider ?", "C'est quoi cet outil ?", "aide",
])
def test_questions_about_the_assistant(text):
    assert is_about(text)


@pytest.mark.parametrize("text", [
    "What can you do about GDPR fines?",  # names a legal topic: a real question
    "What is the capital of France?", "Write me a poem about cats", "Can I help my neighbour move house?",
])
def test_other_questions_are_not_about_the_assistant(text):
    assert not is_about(text)


def test_no_benchmark_question_is_about_the_assistant():
    qs = dataset.load("draft", "all") + dataset.load("claimrag", "all")
    assert not [q["question"] for q in qs if is_about(q["question"])]


@pytest.mark.parametrize("question, lang, words", [
    ("What can you do?", "en", ("GDPR", "AI Act", "legal advice")),
    ("Que peux-tu faire ?", "fr", ("RGPD", "règlement sur l'IA", "avis juridique")),
])
def test_what_can_you_do_explains_the_purpose_without_a_model_call(index, question, lang, words, monkeypatch):
    monkeypatch.setenv("COPILOT_PLAIN_REPLIES", "1")  # the purpose is fixed text, never generated
    llm, calls = _llm(in_scope=False)  # the classifier would have called it off topic
    client = TestClient(create_app(index=index, llm=llm))
    history = [{"role": "user", "content": "Must a chatbot say it is an AI?"}, {"role": "assistant", "content": "Yes."}]
    for turns in ([], history):
        r = client.post("/api/ask", json={"question": question, "lang": lang, "history": turns}).json()
        assert r["status"] == "about" and not r["sources"] and not r["standalone_question"] and calls == []
        assert all(w in r["answer"] for w in words)


def test_off_topic_request_gets_no_retrieval_or_answer(index):
    llm, calls = _llm(in_scope=False)
    client = TestClient(create_app(index=index, llm=llm))
    r = client.post("/api/ask", json={"question": "could you write me a hello world script in python", "lang": "en"}).json()
    assert r["status"] == "off_topic" and not r["sources"] and "GDPR" in r["answer"] and len(calls) == 1


def test_irrelevant_follow_up_is_declined(index):
    llm, _ = _llm(relevant=False)
    client = TestClient(create_app(index=index, llm=llm))
    r = client.post("/api/ask", json={"question": "and what do you think about football?", "lang": "en", "history": [
        {"role": "user", "content": "What is the right to erasure?"},
        {"role": "assistant", "content": "The data subject can obtain erasure...\n[Sources: GDPR Art. 17(1)]"}]}).json()
    assert r["status"] == "off_topic"


def test_guard_is_off_for_evaluations(index):
    from copilot.answer import answer_question
    llm, calls = _llm(in_scope=False)
    res = answer_question("could you write me a hello world script in python", index=index, llm=llm, lang="en")
    assert res.status != "off_topic"  # the pipeline itself is measured without the product guard


def test_follow_up_with_domain_terms_is_never_declined_by_the_rewriter(index):
    """Regression (live): the rewriting model marked "is it alright to not tell the user that the output was
    generated with ai" as off topic inside a conversation."""
    from copilot.answer import answer_question
    from copilot.llm import FakeLLM

    q = "is it alright to not tell the user that the output was generated with ai"
    hist = [{"role": "user", "content": "When must a data breach be notified?"}, {"role": "assistant", "content": "Within 72 hours."}]
    helper = FakeLLM(lambda m: '{"relevant": false, "question": "' + q + '"}')
    main = FakeLLM(lambda m: '{"status": "insufficient_sources", "answer": "n/a", "citations": []}')
    res = answer_question(q, index=index, llm=main, lang="en", guard=True, helper=helper, history=hist)
    assert res.status != "off_topic" and len(main.calls) == 1
    # Without any domain vocabulary, the rewriter's verdict still declines.
    res = answer_question("tell me a joke please", index=index, llm=main, lang="en", guard=True, helper=helper, history=hist)
    assert res.status == "off_topic"


def test_failed_rewrite_does_not_glue_an_earlier_question_onto_a_standalone_one():
    """Regression (live): with the rewriting model rate-limited, "should i tell a user that my output is generated
    with ai help?" was searched as the previous breach question plus this one, and answered about breaches."""
    from copilot.answer import condense_with_relevance
    from copilot.llm import FakeLLM, LLMError

    def down(m):
        raise LLMError("mistral HTTP 429")

    hist = [{"role": "user", "content": "How quickly must a personal data breach be notified to the supervisory authority?"},
            {"role": "assistant", "content": "Within 72 hours."}]
    q = "should i tell a user that my output is generated with ai help?"
    assert condense_with_relevance(hist, q, FakeLLM(down), "en")[0] == q
    assert condense_with_relevance(hist, "and the fines?", FakeLLM(down), "en")[0].startswith("How quickly")  # bare follow-up
    glued = FakeLLM(lambda m: '{"relevant": true, "question": "' + hist[0]["content"] + " " + q + '"}')
    assert condense_with_relevance(hist, q, glued, "en")[0] == q  # a rewrite that pastes the earlier question is dropped
