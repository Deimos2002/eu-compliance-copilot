"""Build results/evals/RESULTS.md from the latest run of each configuration
(dataset, mode, split, provider, model, retriever).

    python -m copilot.evals.report

The table is generated from run summaries; do not edit RESULTS.md by hand.
"""
from __future__ import annotations

import json

from copilot.config import RESULTS

RUNS = RESULTS / "evals" / "runs"
OUT = RESULTS / "evals" / "RESULTS.md"


def _latest() -> dict[tuple, dict]:
    latest: dict[tuple, dict] = {}
    for path in sorted(RUNS.glob("*/summary.json")):
        s = json.loads(path.read_text(encoding="utf-8"))
        s["run"] = path.parent.name
        # Older runs predate --dataset / --retriever: they used the draft set and BM25.
        s["dataset"] = s.get("dataset", "draft")
        s["retriever"] = "none" if s["mode"] == "closed_book" else s.get("retriever", "bm25")
        latest[(s["dataset"], s["mode"], s["split"], s.get("provider"), s.get("model"), s["retriever"])] = s
    return latest


def _pct(x) -> str:
    return "—" if x is None else f"{x:.2f}"


def main() -> None:
    latest = _latest()
    lines = ["# Evaluation results (generated)", "", "Latest run per configuration. Source: `results/evals/runs/*/summary.json`.", ""]

    retr = [s for s in latest.values() if s["mode"] == "retrieval"]
    if retr:
        lines += [
            "## Retrieval",
            "",
            "| dataset | split | retriever | n (with gold) | hit@1 | hit@3 | hit@6 | MRR | run |",
            "|---|---|---|---:|---:|---:|---:|---:|---|",
        ]
        for s in sorted(retr, key=lambda s: (s["dataset"], s["split"], s["retriever"])):
            n = s["n_by_type"]["answerable"] + s["n_by_type"]["false_premise"]
            lines.append(
                f"| {s['dataset']} | {s['split']} | {s['retriever']} | {n} | {_pct(s['hit@1'])} | {_pct(s['hit@3'])} | "
                f"{_pct(s['hit@6'])} | {_pct(s['mrr'])} | {s['run']} |"
            )
        lines.append("")

    gen = [s for s in latest.values() if s["mode"] in ("rag", "closed_book")]
    if gen:
        lines += [
            "## RAG vs closed-book",
            "",
            "*Gold cited*: the answer cites the expected article (RAG: via a verified quote; closed-book: in its reference list). "
            "*Wrong refs*: closed-book answers citing an article outside the gold set (may include legitimate extra refs).",
            "",
            "| dataset | split | model | mode | retriever | answerable: answered | answerable: gold cited | unanswerable: refused | "
            "false premise: gold cited | citation validity | wrong refs | errors | tokens in/out |",
            "|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|",
        ]
        order = lambda s: (s["dataset"], s["split"], s.get("model") or "", s["mode"], s["retriever"])  # noqa: E731
        for s in sorted(gen, key=order):
            unans = s["unanswerable"]["refusal_rate"] if s["n_by_type"]["unanswerable"] else None
            lines.append(
                f"| {s['dataset']} | {s['split']} | {s.get('provider')}/{s.get('model')} | {s['mode']} | {s['retriever']} | "
                f"{_pct(s['answerable']['answered_rate'])} | {_pct(s['answerable']['gold_cited_rate'])} | {_pct(unans)} | "
                f"{_pct(s['false_premise']['gold_cited_rate'])} | {_pct(s.get('citation_validity'))} | {_pct(s.get('wrong_ref_rate'))} | "
                f"{s['errors']} | {s['tokens']['input']}/{s['tokens']['output']} |"
            )
        lines.append("")
        lines += [
            "### Gold article cited, by regulation (answerable questions)",
            "",
            "| dataset | split | model | mode | retriever | GDPR | AI Act |",
            "|---|---|---|---|---|---:|---:|",
        ]
        for s in sorted(gen, key=order):
            bd = s.get("answerable_by_doc", {})
            cell = lambda d, bd=bd: f"{_pct(bd[d]['gold_cited_rate'])} (n={bd[d]['n']})" if bd.get(d, {}).get("n") else "—"  # noqa: E731
            lines.append(
                f"| {s['dataset']} | {s['split']} | {s.get('provider')}/{s.get('model')} | {s['mode']} | {s['retriever']} | "
                f"{cell('GDPR')} | {cell('AI Act')} |"
            )
        lines.append("")
        judged = [s for s in gen if s.get("judge")]
        if judged:
            lines += [
                "### Answer correctness (judge grades the answer against the official provision text)",
                "",
                "*Refused* counts pipeline refusals and unverified answers. ⚠ marks runs where the judge is the answering model.",
                "",
                "| dataset | split | model | mode | retriever | judge | type | n | correct | correct or partial | incorrect | refused |",
                "|---|---|---|---|---|---|---|---:|---:|---:|---:|---:|",
            ]
            for s in sorted(judged, key=order):
                flag = " ⚠" if s.get("judge_is_same_model") else ""
                for t, j in s["judge"].items():
                    lines.append(
                        f"| {s['dataset']} | {s['split']} | {s.get('provider')}/{s.get('model')} | {s['mode']} | {s['retriever']} | "
                        f"{s.get('judge_model')}{flag} | {t} | {j['n']} | {_pct(j['correct_rate'])} | {_pct(j['correct_or_partial_rate'])} | "
                        f"{_pct(j['incorrect_rate'])} | {j['counts']['refused']} |"
                    )
            lines.append("")
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(OUT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
