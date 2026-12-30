"""Deterministic, per-question metrics. Aggregation keeps answerable, unanswerable and
false-premise questions apart; nothing is blended into a single "accuracy"."""
from __future__ import annotations

import math
import statistics

from copilot.status import RAG, is_answered, is_declined, is_failure


def retrieval_row(q: dict, hits: list, ks=(1, 3, 6)) -> dict:
    refs = [h.chunk["article_ref"] for h in hits]
    gold = set(q["gold_refs"])
    first = next((i + 1 for i, r in enumerate(refs) if r in gold), None)
    out: dict[str, object] = {"rank_first_gold": first, "retrieved_refs": refs}
    for k in ks:
        out[f"hit@{k}"] = bool(first and first <= k)
    out["rr"] = 1 / first if first else 0.0
    return out


def rag_row(q: dict, res) -> dict:
    cited = sorted({c["ref"].split("(")[0].split(",")[0] for c in res.citations})  # "Annex III, point 4(a)" -> "Annex III"
    gold = set(q["gold_refs"])
    return {
        "status": res.status,
        "cited_refs": cited,
        "gold_cited": bool(gold & set(cited)),
        "n_valid_citations": len(res.citations),
        "n_rejected_citations": len(res.rejected),
        "rejected_reasons": [r["reason"] for r in res.rejected],
        "answer": res.answer,
        "usage": res.usage,
        "rewrite": getattr(res, "rewrite", None),
        "claim_check": getattr(res, "claim_check", None),
        "coverage": getattr(res, "coverage", None),
        "correction": getattr(res, "correction", None),
        "elapsed_s": getattr(res, "elapsed_s", None),
        "question": q.get("question"),
        "citations": [{"ref": c["ref"], "quote": c["quote"]} for c in res.citations],
    }


def dify_row(q: dict, res) -> dict:
    """Dify baseline: article refs parsed from its free-text answer (no quote verification), plus whether the
    gold article was among the passages Dify retrieved, to tell retrieval misses from generation misses."""
    cited = [c["ref"] for c in res.citations]
    gold = set(q["gold_refs"])
    return {
        "status": res.status,
        "cited_refs": cited,
        "gold_cited": bool(gold & set(cited)),
        "wrong_refs": [r for r in cited if r not in gold],
        "retrieved_refs": res.retrieved_refs,
        "gold_retrieved": bool(gold & set(res.retrieved_refs)),
        "answer": res.answer,
        "usage": res.usage,
    }


def closed_row(q: dict, out: dict) -> dict:
    refs = out.get("references", [])
    gold = set(q["gold_refs"])
    return {
        "status": out["status"],
        "cited_refs": refs,
        "gold_cited": bool(gold & set(refs)),
        "wrong_refs": [r for r in refs if r not in gold],
        "answer": out.get("answer", ""),
        "usage": out.get("usage", {}),
    }


def _rate(rows, key) -> float | None:
    vals = [bool(r[key]) for r in rows]
    return round(sum(vals) / len(vals), 3) if vals else None


def token_counts(usage: list[dict]) -> dict:
    calls = usage + [u["repair"] for u in usage if u.get("repair")]
    calls += [u[k] for u in calls for k in ("review", "rewrite") if u.get(k)]
    calls += [h for u in usage for h in u.get("helpers", [])]
    return {
        "input": sum(u.get("input_tokens", 0) for u in calls),
        "output": sum(u.get("output_tokens", 0) for u in calls),
        "uncached_input": sum(u.get("input_tokens", 0) for u in calls if not u.get("cached")),
        "uncached_output": sum(u.get("output_tokens", 0) for u in calls if not u.get("cached")),
        "cached_calls": sum(bool(u.get("cached")) for u in calls),
    }


def summarize(mode: str, rows: list[dict]) -> dict:
    by_type = {t: [r for r in rows if r["type"] == t] for t in ("answerable", "false_premise", "unanswerable")}
    with_gold = by_type["answerable"] + by_type["false_premise"]
    s: dict = {"mode": mode, "n": len(rows), "n_by_type": {t: len(v) for t, v in by_type.items()}}
    if mode == "retrieval":
        for k in (1, 3, 6):
            s[f"hit@{k}"] = _rate(with_gold, f"hit@{k}")
        s["mrr"] = round(statistics.fmean(r["rr"] for r in with_gold), 3) if with_gold else None
        return s
    answered = lambda rs: [r for r in rs if is_answered(r["status"])]  # noqa: E731
    s["answerable"] = {
        "answered_rate": round(len(answered(by_type["answerable"])) / max(1, len(by_type["answerable"])), 3),
        "gold_cited_rate": _rate(by_type["answerable"], "gold_cited"),
    }
    s["unanswerable"] = {
        "refusal_rate": round(sum(is_declined(r["status"]) for r in by_type["unanswerable"]) / max(1, len(by_type["unanswerable"])), 3),
    }
    s["false_premise"] = {"gold_cited_rate": _rate(by_type["false_premise"], "gold_cited")}
    s["answerable_by_doc"] = {}
    for doc in ("GDPR", "AI Act"):
        rs = [r for r in by_type["answerable"] if r["gold_refs"] and r["gold_refs"][0].startswith(doc)]
        s["answerable_by_doc"][doc] = {"n": len(rs), "gold_cited_rate": _rate(rs, "gold_cited")}
    s["errors"] = sum(is_failure(r["status"]) for r in rows)
    judged = [r for r in with_gold if "judge" in r]
    if judged:
        s["judge"] = {}
        for t in ("answerable", "false_premise"):
            rs = [r for r in judged if r["type"] == t]
            if not rs:
                continue
            counts = {v: sum(r["judge"]["verdict"] == v for r in rs) for v in ("correct", "partially_correct", "incorrect", "refused", "error")}
            s["judge"][t] = {
                "n": len(rs),
                "counts": counts,
                "correct_rate": round(counts["correct"] / len(rs), 3),
                "correct_or_partial_rate": round((counts["correct"] + counts["partially_correct"]) / len(rs), 3),
                "incorrect_rate": round(counts["incorrect"] / len(rs), 3),
                "judge_version": sorted({r["judge"].get("judge_version", "v1") for r in rs if r["judge"].get("judged")}),
            }
    if mode == "rag":
        answerable = by_type["answerable"]
        counts = {k: sum(r.get("coverage") == k for r in answerable) for k in ("complete", "partial", "conditional")}
        s["answerable"]["coverage"] = counts
        s["answerable"]["completion_rate"] = round(counts["complete"] / len(answerable), 3) if answerable else None
        s["answerable"]["corrected_complete"] = sum(bool(r.get("correction")) and r.get("coverage") == "complete" for r in answerable)
        elapsed = sorted(r["elapsed_s"] for r in rows if r.get("elapsed_s") is not None)
        if elapsed:
            s["end_to_end_s"] = {"median": statistics.median(elapsed), "p95": elapsed[math.ceil(.95 * len(elapsed)) - 1]}
        s["status_counts"] = {k: sum(r["status"] == k for r in rows) for k in RAG}
        total_cit = sum(r["n_valid_citations"] + r["n_rejected_citations"] for r in rows)
        s["citation_validity"] = round(sum(r["n_valid_citations"] for r in rows) / total_cit, 3) if total_cit else None
    else:
        if mode == "dify":
            s["gold_retrieved_rate"] = _rate(with_gold, "gold_retrieved")
        pos = [r for r in answered(with_gold)]
        s["wrong_ref_rate"] = round(sum(bool(r["wrong_refs"]) for r in pos) / len(pos), 3) if pos else None
    usage = [r["usage"] for r in rows if r.get("usage")]
    s["tokens"] = token_counts(usage)
    lat = sorted(u["latency_s"] for u in usage if u.get("latency_s") is not None)
    if lat:
        s["answer_latency_s"] = {"p50": lat[len(lat) // 2], "max": lat[-1]}
    rw = [u["rewrite"] for u in usage if u.get("rewrite")]  # plain-language call (COPILOT_PLAIN_LANGUAGE=1)
    if rw:
        s["rewrite"] = {
            "outcomes": {k: sum(r.get("rewrite") == k for r in rows) for k in {r.get("rewrite") for r in rows} if k},
            "input_tokens": sum(u.get("input_tokens", 0) for u in rw),
            "output_tokens": sum(u.get("output_tokens", 0) for u in rw),
            "latency_s_p50": sorted(u["latency_s"] for u in rw)[len(rw) // 2],
        }
    return s
