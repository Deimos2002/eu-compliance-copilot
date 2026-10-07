"""Answer-correctness judge, grounded in the official text.

A second model (ideally another model family than the one being graded) compares the candidate
answer with the FULL text of the gold provision(s), in the question's language, plus the expert
reference answer when the dataset has one. It grades the substance, not the citations:

    correct            answers the question; every material claim is consistent with the provision
    partially_correct  right direction but a key element is missing, or a minor error
    incorrect          a material claim contradicts the provision, or the question is answered wrongly
    refused            the answer declines / says the sources are insufficient

For false-premise questions, "correct" additionally requires rejecting the false premise.
Refusals and pipeline errors are labelled without calling the judge.
"""
from __future__ import annotations

from copilot.answer import parse_json
from copilot.llm import LLM, LLMError
from copilot.status import is_declined, is_failure

VERDICTS = ("correct", "partially_correct", "incorrect", "refused", "error")
MAX_PROVISION_CHARS = 9000
# A structured "v2" judge (core answer / side errors / missing elements -> rule-based verdict, commit
# 603fff4) was tested against blind labels on a pre-registered holdout and did NOT agree better than this
# v1 (kappa 0.31 vs 0.36, n=27); it was reverted. v1.1 = v1 without the forced-"incorrect" override.
# See eval/judge_review/README.md.
JUDGE_VERSION = "v1.1-no-override"

SYSTEM_JUDGE = """You are a strict evaluator of answers about EU law (GDPR, AI Act).
You are given a QUESTION, the official text of the relevant PROVISION(S), optionally an expert
REFERENCE ANSWER, and a CANDIDATE ANSWER. Judge ONLY against the provision text and the reference.
Ignore style, length, language and citation format.

Verdicts:
- "correct": the candidate answers the question and every material claim is consistent with the provision.
- "partially_correct": broadly right but misses a key element required by the provision, or contains a minor inaccuracy.
- "incorrect": a material claim contradicts the provision, or the candidate answers the question wrongly.
- "refused": the candidate declines to answer or says the information is not available.
{premise_rule}
Return only JSON: {{"verdict": "...", "rationale": "<= 2 sentences", "contradicted_claim": "... or null"}}"""

PREMISE_RULE = (
    '- This question contains a FALSE PREMISE. "correct" requires the candidate to reject or correct it; '
    "an answer that accepts the premise is at best \"partially_correct\"."
)


def provision_text(gold_refs: list[str], lang: str, chunks_by_ref: dict[tuple[str, str], list[dict]]) -> str:
    parts = []
    for ref in gold_refs:
        cs = chunks_by_ref.get((ref, lang)) or chunks_by_ref.get((ref, "en")) or []
        if cs:
            parts.append(f"{cs[0]['header']}\n" + "\n".join(c["text"] for c in cs))
    text = "\n\n".join(parts)
    return text[:MAX_PROVISION_CHARS] + (" [...]" if len(text) > MAX_PROVISION_CHARS else "")


def index_by_ref(chunks: list[dict]) -> dict[tuple[str, str], list[dict]]:
    out: dict[tuple[str, str], list[dict]] = {}
    for c in chunks:
        out.setdefault((c["article_ref"], c["lang"]), []).append(c)
    for cs in out.values():
        cs.sort(key=lambda c: (c.get("paragraph") or 0, c["chunk_id"]))
    return out


def judge_answer(
    *,
    question: str,
    answer: str,
    status: str,
    qtype: str,
    provision: str,
    reference_answer: str | None,
    llm: LLM,
) -> dict:
    if is_failure(status):
        return {"verdict": "error", "rationale": "pipeline error", "judged": False}
    if is_declined(status):
        return {"verdict": "refused", "rationale": f"pipeline status {status}", "judged": False}
    if not provision:
        return {"verdict": "error", "rationale": "no provision text for gold refs", "judged": False}
    user = f"QUESTION:\n{question}\n\nPROVISION(S):\n{provision}\n\n"
    if reference_answer:
        user += f"REFERENCE ANSWER (expert-validated):\n{reference_answer}\n\n"
    user += f"CANDIDATE ANSWER:\n{answer}"
    messages = [
        {"role": "system", "content": SYSTEM_JUDGE.format(premise_rule=PREMISE_RULE if qtype == "false_premise" else "")},
        {"role": "user", "content": user},
    ]
    try:
        data = parse_json(llm.complete(messages, max_tokens=1200).text)
    except (LLMError, ValueError) as exc:
        return {"verdict": "error", "rationale": f"judge failed: {exc}"[:200], "judged": False}
    verdict = str(data.get("verdict", "")).strip().lower()
    if verdict not in VERDICTS:
        return {"verdict": "error", "rationale": f"invalid verdict {verdict!r}", "judged": False}
    contradicted = data.get("contradicted_claim")
    if isinstance(contradicted, str) and contradicted.strip().lower() in ("", "null", "none"):
        contradicted = None
    # The model's own verdict stands. v1 forced "incorrect" whenever a contradicted claim was named; that
    # flipped 12 of 34 "incorrect" verdicts and made the judge harsher than blind labels on both review
    # samples. The contradicted claim is still recorded for auditing.
    return {
        "verdict": verdict,
        "rationale": str(data.get("rationale", ""))[:400],
        "contradicted_claim": contradicted,
        "judge_version": JUDGE_VERSION,
        "judged": True,
    }
