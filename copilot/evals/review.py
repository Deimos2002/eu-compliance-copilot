"""Human validation of the LLM judge.

1. `sample`: pick N judged answers from the evaluation runs, stratified by the judge's verdict
   (correct / partially_correct / incorrect) and spread across runs; deterministic (seeded).
2. `serve`: a local page shows each item with exactly what the judge saw (question, official
   provision text, expert reference answer, candidate answer) but NOT the judge's verdict. The
   reviewer labels it blind; labels are saved to disk on every click.
3. `report`: agreement between reviewer and judge (exact, Cohen's kappa, and "incorrect vs not"),
   confusion matrix and the list of disagreements, written to eval/judge_review/AGREEMENT.md.

    python -m copilot.evals.review sample --runs results/evals/runs/<run1> <run2> ...
    python -m copilot.evals.review serve          # http://127.0.0.1:8010
    python -m copilot.evals.review report
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from copilot.config import CHUNKS, ROOT
from copilot.evals import dataset

LABELS = ("correct", "partially_correct", "incorrect")
REVIEW_DIR = ROOT / "eval" / "judge_review"
SAMPLE = REVIEW_DIR / "sample.jsonl"
HUMAN = REVIEW_DIR / "labels.jsonl"
REPORT = REVIEW_DIR / "AGREEMENT.md"
PAGE = Path(__file__).parent / "review.html"


def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _run_info(run_dir: Path) -> dict:
    s = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    return {"run": run_dir.name, "mode": s["mode"], "dataset": s["dataset"], "judge_model": s.get("judge_model")}


def stratified_sample(candidates: list[dict], n: int, seed: int = 7) -> list[dict]:
    """~n/3 per verdict (fewer if a class is short, topped up from the others), round-robin over runs."""
    rng = random.Random(seed)
    by_verdict: dict[str, dict[str, list[dict]]] = {v: defaultdict(list) for v in LABELS}
    for c in candidates:
        by_verdict[c["judge_verdict"]][c["run"]].append(c)
    pools = {}
    for v, runs in by_verdict.items():
        for items in runs.values():
            rng.shuffle(items)
        order = sorted(runs)
        rng.shuffle(order)
        pool, i = [], 0
        while any(runs[r] for r in order):  # interleave runs so each class covers all of them
            r = order[i % len(order)]
            if runs[r]:
                pool.append(runs[r].pop())
            i += 1
        pools[v] = pool
    picked: list[dict] = []
    quota = {v: n // len(LABELS) + (1 if k < n % len(LABELS) else 0) for k, v in enumerate(LABELS)}
    for v in LABELS:
        picked += pools[v][: quota[v]]
        pools[v] = pools[v][quota[v]:]
    leftovers = [c for v in LABELS for c in pools[v]]
    rng.shuffle(leftovers)
    picked += leftovers[: n - len(picked)]
    rng.shuffle(picked)  # presentation order must not reveal the verdict
    return picked


def build_sample(run_dirs: list[Path], n: int = 30, seed: int = 7, exclude: frozenset[str] | set[str] = frozenset()) -> list[dict]:
    from copilot.judge import MAX_PROVISION_CHARS, index_by_ref, provision_text
    from copilot.lakehouse import read_chunks

    by_ref = index_by_ref(read_chunks(CHUNKS))
    candidates = []
    for d in run_dirs:
        info = _run_info(d)
        questions = {q["id"]: q for q in dataset.load(info["dataset"], split="all")}
        for row in _read_jsonl(d / "rows.jsonl"):
            verdict = (row.get("judge") or {}).get("verdict")
            if verdict not in LABELS:
                continue
            q = questions[row["id"]]
            candidates.append({
                # opaque id: the run name would reveal the mode (closed-book vs RAG) to the reviewer
                "item_id": hashlib.sha1(f"{info['run']}::{row['id']}".encode()).hexdigest()[:12],
                "run": info["run"], "mode": info["mode"], "dataset": info["dataset"],
                "judge_model": info["judge_model"],
                "qid": row["id"], "lang": q["lang"], "type": q["type"], "gold_refs": q["gold_refs"],
                "question": q["question"],
                "provision": provision_text(q["gold_refs"], q["lang"], by_ref)[:MAX_PROVISION_CHARS],
                "reference_answer": q.get("reference_answer"),
                "answer": row["answer"],
                "judge_verdict": verdict,
                "judge_rationale": row["judge"].get("rationale", ""),
            })
    candidates = [c for c in candidates if c["item_id"] not in exclude]
    return stratified_sample(candidates, n, seed)


def rejudge(sample: list[dict], llm) -> list[dict]:
    """Re-grade each sampled answer with the current judge; returns copies with the new verdict."""
    from copilot.judge import JUDGE_VERSION, judge_answer

    out = []
    for i, item in enumerate(sample, 1):
        j = judge_answer(question=item["question"], answer=item["answer"], status="verified", qtype=item["type"],
                         provision=item["provision"], reference_answer=item.get("reference_answer"), llm=llm)
        out.append(item | {"judge_verdict": j["verdict"], "judge_rationale": j.get("rationale", ""),
                           "judge_model": f"{llm.model} ({JUDGE_VERSION})", "judge_detail": j})
        print(f"[{i}/{len(sample)}] {item['qid']} -> {j['verdict']}", flush=True)
    return out


def _round(x: float | None) -> float | None:
    return None if x is None else round(x, 3)


def cohen_kappa(pairs: list[tuple[str, str]], labels=LABELS) -> float | None:
    n = len(pairs)
    if n == 0:
        return None
    po = sum(a == b for a, b in pairs) / n
    ca, cb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum(ca[lab] * cb[lab] for lab in labels) / (n * n)
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def agreement(sample: list[dict], human: dict[str, dict]) -> dict:
    rows = [(s, human[s["item_id"]]["label"]) for s in sample if s["item_id"] in human]
    pairs = [(h, s["judge_verdict"]) for s, h in rows]
    binary = [("incorrect" if h == "incorrect" else "ok", "incorrect" if j == "incorrect" else "ok") for h, j in pairs]
    per_class = {}
    for v in LABELS:
        sub = [(h, j) for h, j in pairs if j == v]
        per_class[v] = {"n": len(sub), "human_agrees": sum(h == j for h, j in sub)}
    return {
        "n_labelled": len(pairs), "n_sample": len(sample),
        "exact_agreement": round(sum(h == j for h, j in pairs) / len(pairs), 3) if pairs else None,
        "cohen_kappa": _round(cohen_kappa(pairs)),
        "incorrect_vs_not_agreement": round(sum(a == b for a, b in binary) / len(binary), 3) if binary else None,
        "incorrect_vs_not_kappa": _round(cohen_kappa(binary, ("incorrect", "ok"))),
        "by_judge_verdict": per_class,
        "confusion": {j: {h: sum(1 for hh, jj in pairs if hh == h and jj == j) for h in LABELS} for j in LABELS},
        "disagreements": [
            {"item_id": s["item_id"], "qid": s["qid"], "mode": s["mode"], "judge": s["judge_verdict"], "human": h,
             "judge_rationale": s["judge_rationale"], "human_note": human[s["item_id"]].get("note", "")}
            for s, h in rows if h != s["judge_verdict"]
        ],
    }


def latest_labels(path: Path = HUMAN) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for rec in _read_jsonl(path):  # append-only log; the last label for an item wins
        out[rec["item_id"]] = rec
    return out


def write_report(result: dict, sample: list[dict], labeler: str = "human reviewer", out: Path = REPORT) -> str:
    judge_models = sorted({s["judge_model"] for s in sample})
    lines = [
        f"# Judge validation: {labeler} vs LLM judge",
        "",
        f"Judge: {', '.join(judge_models)}. Labeller: {labeler}, blind (judge verdict and run hidden). "
        f"Sample: {result['n_sample']} judged answers, stratified by the judge's verdict (~equal thirds), "
        "so the numbers describe agreement per verdict class, not the population mix.",
        "",
        "| Metric | Value |",
        "|---|---:|",
        f"| Items labelled | {result['n_labelled']} / {result['n_sample']} |",
        f"| Exact agreement (3 classes) | {result['exact_agreement']} |",
        f"| Cohen's kappa (3 classes) | {result['cohen_kappa']} |",
        f"| Agreement on \"incorrect\" vs not | {result['incorrect_vs_not_agreement']} |",
        f"| Cohen's kappa, \"incorrect\" vs not | {result['incorrect_vs_not_kappa']} |",
        "",
        "Rows: judge verdict. Columns: human label.",
        "",
        "| judge \\ human | " + " | ".join(LABELS) + " |",
        "|---|" + "---:|" * len(LABELS),
    ]
    for j in LABELS:
        lines.append(f"| {j} | " + " | ".join(str(result["confusion"][j][h]) for h in LABELS) + " |")
    lines += ["", "## Disagreements", ""]
    if not result["disagreements"]:
        lines.append("None.")
    for d in result["disagreements"]:
        note = f" Reviewer note: {d['human_note']}" if d["human_note"] else ""
        lines.append(f"- `{d['qid']}` ({d['mode']}): judge **{d['judge']}**, human **{d['human']}**. "
                     f"Judge: {d['judge_rationale']}{note}")
    text = "\n".join(lines) + "\n"
    out.write_text(text, encoding="utf-8")
    return text


def _public(item: dict) -> dict:
    hidden = {"judge_verdict", "judge_rationale", "judge_model", "run", "mode"}
    return {k: v for k, v in item.items() if k not in hidden}


class _Handler(BaseHTTPRequestHandler):
    sample: list[dict] = []

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):  # noqa: N802
        if self.path == "/":
            return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        if self.path == "/api/items":
            labels = latest_labels()
            return self._json({"items": [_public(s) for s in self.sample],
                               "labels": {k: {"label": v["label"], "note": v.get("note", "")} for k, v in labels.items()}})
        if self.path == "/api/result":
            labels = latest_labels()
            if len([s for s in self.sample if s["item_id"] in labels]) < len(self.sample):
                return self._json({"error": "label every item first"}, 409)
            result = agreement(self.sample, labels)
            write_report(result, self.sample)
            return self._json(result)
        self._send(404, b"not found", "text/plain")

    def do_POST(self):  # noqa: N802
        if self.path != "/api/label":
            return self._send(404, b"not found", "text/plain")
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        ids = {s["item_id"] for s in self.sample}
        if body.get("item_id") not in ids or body.get("label") not in LABELS:
            return self._json({"error": "bad item_id or label"}, 400)
        rec = {"item_id": body["item_id"], "label": body["label"], "note": str(body.get("note", ""))[:1000],
               "labelled_at": datetime.now(UTC).isoformat(timespec="seconds")}
        with HUMAN.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self._json({"ok": True})

    def log_message(self, *args):  # keep the console quiet
        pass


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample")
    s.add_argument("--runs", nargs="+", required=True, type=Path)
    s.add_argument("--n", type=int, default=30)
    s.add_argument("--seed", type=int, default=7)
    s.add_argument("--force", action="store_true", help="overwrite an existing sample")
    s.add_argument("--out", type=Path, default=SAMPLE)
    s.add_argument("--exclude", nargs="*", type=Path, default=[], help="samples whose items must not be reused")
    rj = sub.add_parser("rejudge", help="re-grade a sample with the current judge")
    rj.add_argument("--sample", type=Path, default=SAMPLE)
    rj.add_argument("--out", type=Path, required=True)
    rj.add_argument("--judge-provider", required=True)
    rj.add_argument("--judge-model", required=True)
    v = sub.add_parser("serve")
    v.add_argument("--port", type=int, default=8010)
    rp = sub.add_parser("report")
    rp.add_argument("--labels", type=Path, default=HUMAN, help="labels file (default: the human labels)")
    rp.add_argument("--labeler", default="human reviewer")
    rp.add_argument("--out", type=Path, default=REPORT)
    rp.add_argument("--sample", type=Path, default=SAMPLE, help="sample whose judge verdicts are compared")
    args = ap.parse_args()

    REVIEW_DIR.mkdir(parents=True, exist_ok=True)
    if args.cmd == "sample":
        if args.out.exists() and not args.force:
            sys.exit(f"{args.out} exists (labels may refer to it); use --force to replace")
        excluded = {i["item_id"] for f in args.exclude for i in _read_jsonl(f)}
        items = build_sample(args.runs, args.n, args.seed, excluded)
        args.out.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items), encoding="utf-8")
        print(f"{len(items)} items -> {args.out}")
        print("judge verdicts:", dict(Counter(i["judge_verdict"] for i in items)))
        print("runs:", dict(Counter(i["run"] for i in items)))
    elif args.cmd == "serve":
        _Handler.sample = _read_jsonl(SAMPLE)
        if not _Handler.sample:
            sys.exit("no sample; run `python -m copilot.evals.review sample --runs ...` first")
        print(f"review page: http://127.0.0.1:{args.port}  ({len(_Handler.sample)} items)", flush=True)
        ThreadingHTTPServer(("127.0.0.1", args.port), _Handler).serve_forever()
    elif args.cmd == "rejudge":
        from copilot.config import load_dotenv
        from copilot.llm import OpenAICompatLLM

        load_dotenv()
        items = rejudge(_read_jsonl(args.sample), OpenAICompatLLM(args.judge_provider, args.judge_model))
        args.out.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items), encoding="utf-8")
        print(f"-> {args.out}", dict(Counter(i["judge_verdict"] for i in items)))
    else:
        sample = _read_jsonl(args.sample)
        result = agreement(sample, latest_labels(args.labels))
        print(write_report(result, sample, args.labeler, args.out))


if __name__ == "__main__":
    main()
