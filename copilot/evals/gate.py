"""CI evaluation gate: fail the build if retrieval quality regresses below the floors in
eval/gates.json. Keyless (keyword retrieval), so it runs on every push without API secrets.

    python -m copilot.evals.gate
"""
from __future__ import annotations

import json
import os
import statistics
import sys

from copilot.config import EVAL_DIR
from copilot.evals import dataset, metrics
from copilot.index import build_index

GATES = EVAL_DIR / "gates.json"


def evaluate(cfg: dict) -> list[dict]:
    index = build_index(cfg["retriever"])
    results = []
    for name, floors in cfg["floors"].items():
        qs = [q for q in dataset.load(name, split=cfg["split"]) if q["gold_refs"]]
        rows = [metrics.retrieval_row(q, index.search(q["question"], q["lang"], 6)) for q in qs]
        got = {"hit@6": statistics.fmean(r["hit@6"] for r in rows), "mrr": statistics.fmean(r["rr"] for r in rows)}
        for metric, floor in floors.items():
            results.append({"dataset": name, "n": len(qs), "metric": metric, "value": round(got[metric], 3), "floor": floor, "ok": got[metric] >= floor})
    return results


def main() -> None:
    cfg = json.loads(GATES.read_text(encoding="utf-8"))
    results = evaluate(cfg)
    lines = [f"### Retrieval gate ({cfg['retriever']}, split {cfg['split']})", "", "| dataset | n | metric | value | floor | |", "|---|---:|---|---:|---:|---|"]
    lines += [f"| {r['dataset']} | {r['n']} | {r['metric']} | {r['value']:.3f} | {r['floor']:.2f} | {'✅' if r['ok'] else '❌'} |" for r in results]
    report = "\n".join(lines)
    print(report)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(report + "\n")
    if not all(r["ok"] for r in results):
        sys.exit(1)


if __name__ == "__main__":
    main()
