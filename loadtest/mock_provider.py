"""Stand-in for the Azure OpenAI API: realistic waiting times, no cost.

    uvicorn loadtest.mock_provider:app --port 9100

Answers wait like the real gpt-5-mini did in the September 2026 benchmark run (35 answers: median 3.8 s,
p95 10.2 s) and quote a retrieved source verbatim, so the app's citation check runs for real.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import random
import re

from fastapi import FastAPI, Request

MEDIAN_S = float(os.environ.get("MOCK_MEDIAN_S", "3.8"))
SIGMA = math.log(10.2 / 3.8) / 1.645  # log-normal with that median and p95
EMBED_S = 0.15
MARK = re.compile(r"\s*zq\d+x")  # run.py makes each question unique with this suffix, to bypass the answer cache

app = FastAPI()


def seeded(text: str) -> random.Random:
    return random.Random(hashlib.sha256(text.encode()).digest())


@app.post("/openai/v1/embeddings")
async def embeddings(request: Request) -> dict:
    body = await request.json()
    await asyncio.sleep(EMBED_S)
    data = []
    for i, text in enumerate(body["input"]):
        rng = seeded(MARK.sub("", text))
        data.append({"index": i, "embedding": [rng.gauss(0, 1) for _ in range(1024)]})
    return {"data": data}


@app.post("/openai/v1/chat/completions")
async def chat(request: Request) -> dict:
    body = await request.json()
    user = body["messages"][-1]["content"]
    if body["messages"][0]["content"].startswith("Review an EU law answer"):
        await asyncio.sleep(0.5)
        review = json.loads(user)
        content = {"verdict": "supported", "coverage": "complete", "sources": [review["cited"][:1] for _ in review["lines"]]}
    elif "SOURCES:" not in user:  # the short input-guard call
        await asyncio.sleep(0.5)
        content = {"in_scope": True}
    else:
        question = user.rpartition("QUESTION: ")[2]
        if "zq0x" not in question:  # the reference pass measures sources, not time
            await asyncio.sleep(MEDIAN_S * math.exp(SIGMA * seeded(question).gauss(0, 1)))
        passage = user.partition("[S1] ")[2].partition("\n")[2].partition("\n\n")[0]
        quote = " ".join(passage.split()[:15])
        content = {"status": "answered", "answer": "Simulated answer. " * 40, "citations": [{"source": "S1", "quote": quote}]}
    text = json.dumps(content)
    return {"model": body["model"], "choices": [{"finish_reason": "stop", "message": {"content": text}}],
            "usage": {"prompt_tokens": len(user) // 4, "completion_tokens": len(text) // 4}}
