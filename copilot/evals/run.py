"""Evaluation runner.

    python -m copilot.evals.run --mode retrieval            # no LLM needed
    python -m copilot.evals.run --mode rag --split dev
    python -m copilot.evals.run --mode closed_book --split dev
    python -m copilot.evals.run --mode dify --split dev    # off-the-shelf baseline, docs/04-dify-baseline.md

Every run writes results/evals/runs/<timestamp>_<mode>_<split>/{rows.jsonl,summary.json} with the
dataset hash, corpus hash, model and pipeline version, so numbers can be traced to code and data.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from typing import Any

from copilot.answer import answer_question, closed_book
from copilot.config import CHUNKS, RESULTS
from copilot.evals import dataset, metrics
from copilot.index import KINDS, build_index

PIPELINE_VERSION = "{retriever}-verbatim-opening-v8"  # v8: articles picked from titles (copilot.locate), stricter exception and duty-bearer rules, rules sent only when relevant, low reasoning effort for answers; v7: linked provisions (breach 33+34, deployer 26(11) + GDPR Art. 22, chatbot Art. 50), bracketed provisions must be quoted, inline lists split; v6: fines articles added whole for penalty questions, bracketed article references stripped from answer text; v5: concise answers, quotations only in citations, one-topic follow-ups; v4: whole text of the two best-ranked articles in context, list-completeness rule; v2: opening paragraph of each retrieved article added; v3: sibling paragraphs, prompt rules (answer first, all exceptions, recitals not binding), decorated quotes cleaned


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["retrieval", "rag", "closed_book", "dify"], required=True,
                    help="dify: the off-the-shelf Dify app baseline (DIFY_API_KEY; see docs/04-dify-baseline.md)")
    ap.add_argument("--split", choices=["dev", "test", "all"], default="dev")
    ap.add_argument("--k", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--provider", help="override LLM_PROVIDER")
    ap.add_argument("--model", help="override LLM_MODEL (pin an exact version for published runs)")
    ap.add_argument("--retriever", choices=KINDS, default="bm25")
    ap.add_argument("--dataset", choices=sorted(dataset.DATASETS), default="draft")
    ap.add_argument("--judge", action="store_true", help="grade answers against the gold provision text")
    ap.add_argument("--judge-provider", help="override JUDGE_PROVIDER")
    ap.add_argument("--judge-model", help="override JUDGE_MODEL")
    args = ap.parse_args()

    questions = dataset.load(args.dataset, split=args.split)
    if args.limit:
        questions = questions[: args.limit]
    index: Any = build_index(args.retriever) if args.mode != "dify" else None
    llm: Any = None
    dify: Any = None
    if args.mode == "dify":
        from copilot.dify import DifyClient

        dify = DifyClient()
    elif args.mode != "retrieval":
        from copilot.llm import OpenAICompatLLM, from_env

        llm = from_env("answer")
        if args.provider or args.model:
            llm = OpenAICompatLLM(args.provider or llm.provider, args.model or llm.model)

    judge_llm: Any = None
    by_ref: Any = None
    if args.judge and args.mode != "retrieval":
        from copilot.judge import index_by_ref
        from copilot.lakehouse import read_chunks
        from copilot.llm import OpenAICompatLLM, from_env

        judge_llm = from_env("judge")
        if args.judge_provider or args.judge_model:
            judge_llm = OpenAICompatLLM(args.judge_provider or judge_llm.provider, args.judge_model or judge_llm.model)
        by_ref = index_by_ref(read_chunks(CHUNKS))

    rows = []
    for i, q in enumerate(questions, 1):
        base = {k: q[k] for k in ("id", "lang", "slice", "type", "gold_refs", "expected")}
        if args.mode == "retrieval":
            row = base | metrics.retrieval_row(q, index.search(q["question"], q["lang"], args.k))
        elif args.mode == "dify":
            from copilot.dify import DifyError

            try:
                res = dify.ask(q["question"], q["lang"])
            except DifyError as exc:
                print(f"stopping: {exc}", flush=True)  # quota or config problem: keep what we have, rerun resumes from cache
                break
            row = base | metrics.dify_row(q, res)
        elif args.mode == "rag":
            row = base | metrics.rag_row(q, answer_question(q["question"], index=index, llm=llm, lang=q["lang"],
                                                           k=args.k, reviewer=llm))
        else:
            row = base | metrics.closed_row(q, closed_book(q["question"], llm=llm, lang=q["lang"]))
        if judge_llm is not None and q["gold_refs"]:
            from copilot.judge import judge_answer, provision_text

            row["judge"] = judge_answer(
                question=q["question"],
                answer=row["answer"],
                status=row["status"],
                qtype=q["type"],
                provision=provision_text(q["gold_refs"], q["lang"], by_ref),
                reference_answer=q.get("reference_answer"),
                llm=judge_llm,
            )
        rows.append(row)
        verdict = row.get("judge", {}).get("verdict", "")
        print(f"[{i}/{len(questions)}] {q['id']} {row.get('status', row.get('rank_first_gold'))} {verdict}", flush=True)

    summary = metrics.summarize(args.mode, rows) | {
        "split": args.split,
        "k": args.k,
        "retriever": args.retriever,
        "pipeline_version": (f"{args.retriever}-review-passages-v16" if args.mode == "rag" else
                             "dify-app" if args.mode == "dify" else PIPELINE_VERSION.format(retriever=args.retriever)),
        "dataset": args.dataset,
        "dataset_hash": dataset.dataset_hash(args.dataset),
        "corpus_hash": hashlib.sha256(CHUNKS.read_bytes()).hexdigest()[:16],
        "provider": "dify" if dify else getattr(llm, "provider", None),
        "model": os.environ.get("DIFY_APP_MODEL") if dify else getattr(llm, "model", None),  # set in Dify's UI, not visible via the API
        "judge_provider": getattr(judge_llm, "provider", None),
        "judge_model": getattr(judge_llm, "model", None),
        "judge_is_same_model": bool(judge_llm and llm and judge_llm.model == llm.model),
        "generated_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
    }
    out = RESULTS / "evals" / "runs" / f"{dt.datetime.now():%Y%m%d-%H%M%S}_{args.dataset}_{args.mode}_{args.retriever}_{args.split}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "rows.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    print(f"-> {out}")


if __name__ == "__main__":
    main()
