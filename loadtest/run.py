"""Keep N questions in flight for a while, then report latency, errors and wrong results.

    python -m loadtest.run --url http://127.0.0.1:8000 --users 25 --seconds 30 --out result.json

Each question first runs alone; its status and sources are the reference. Under load, another status counts as
failed (an HTTP error, "unavailable") and another source list as wrong: a fast answer built on another visitor's
passages is worse than an error.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import time
from collections import Counter
from pathlib import Path

import httpx

QUESTIONS = Path(__file__).parent.parent / "eval" / "questions.draft.jsonl"


def percentile(values: list[float], p: int) -> float | None:
    """Nearest-rank percentile."""
    ordered = sorted(values)
    return round(ordered[math.ceil(len(ordered) * p / 100) - 1], 2) if ordered else None


async def main(url: str, users: int, seconds: float, reference_file: Path | None = None) -> dict:
    questions = [json.loads(line) for line in QUESTIONS.read_text(encoding="utf-8").splitlines()]
    # No connection reuse: uvicorn closes idle connections after 5 s, which would show up as false errors.
    limits = httpx.Limits(max_connections=users + 5, max_keepalive_connections=0)
    async with httpx.AsyncClient(base_url=url, timeout=120, limits=limits) as client:
        for _ in range(240):  # the index is built in a background thread at start-up
            try:
                if (await client.get("/api/health")).json()["ready"]:
                    break
            except httpx.HTTPError:
                pass
            await asyncio.sleep(0.5)
        sent = 0

        async def ask(q: dict, n: int | None = None) -> tuple[float, str, list[str], float]:
            nonlocal sent
            sent += 1
            n = sent if n is None else n
            # A different public address each time: many visitors, not one who trips the per-visitor limit.
            headers = {"x-forwarded-for": f"81.{n // 62500 % 250 + 1}.{n // 250 % 250 + 1}.{n % 250 + 1}"} if n else {"x-forwarded-for": f"82.1.1.{sent}"}
            t0 = time.perf_counter()
            try:
                r = await client.post("/api/ask", headers=headers,
                                      json={"question": f"{q['question']} zq{n}x", "lang": q["lang"]})
            except httpx.HTTPError as exc:
                return time.perf_counter() - t0, type(exc).__name__, [], 0.0
            took = time.perf_counter() - t0
            if r.status_code != 200:
                return took, f"HTTP {r.status_code}", [], 0.0
            body = r.json()
            return took, body["status"], [s["chunk_id"] for s in body["sources"]], body["usage"].get("latency_s", 0.0)

        if reference_file and reference_file.exists():
            reference = json.loads(reference_file.read_text(encoding="utf-8"))
        else:
            reference = [await ask(q, 0) for q in questions]  # zq0x: the mock answers at once
            if reference_file:
                reference_file.write_text(json.dumps(reference), encoding="utf-8")
        results, health = [], []
        stop = time.perf_counter() + seconds

        async def user(offset: int) -> None:
            i = offset
            while time.perf_counter() < stop:
                results.append((i % len(questions), await ask(questions[i % len(questions)])))
                i += users

        async def probe() -> None:
            while time.perf_counter() < stop:
                t0 = time.perf_counter()
                await client.get("/api/health")
                health.append(time.perf_counter() - t0)
                await asyncio.sleep(0.5)

        started = time.perf_counter()
        await asyncio.gather(probe(), *[user(u) for u in range(users)])
        elapsed = time.perf_counter() - started
    answered = [(i, r) for i, r in results if r[1] == reference[i][1]]
    good = [r for i, r in answered if r[2] == reference[i][2]]
    return {
        "users": users, "requests": len(results), "statuses": dict(Counter(r[1] for _, r in results)),
        "failed": len(results) - len(answered), "wrong_sources": len(answered) - len(good),
        "correct_per_min": round(60 * len(good) / elapsed, 1),
        "p50_s": percentile([r[0] for _, r in results], 50), "p95_s": percentile([r[0] for _, r in results], 95),
        "app_p50_s": percentile([r[0] - r[3] for r in good], 50), "app_p95_s": percentile([r[0] - r[3] for r in good], 95),
        "health_p95_s": percentile(health, 95), "health_max_s": percentile(health, 100),
        "reference_statuses": dict(Counter(r[1] for r in reference)),
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--users", type=int, default=10)
    ap.add_argument("--seconds", type=float, default=30)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--reference", type=Path, help="reuse the one-at-a-time results in this file, or write them there")
    args = ap.parse_args()
    report = json.dumps(asyncio.run(main(args.url, args.users, args.seconds, args.reference)))
    print(report)
    if args.out:
        args.out.write_text(report + "\n", encoding="utf-8")
