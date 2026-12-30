"""Offline paired benchmark. Run from repo root with tiktoken installed and corpus built.

python eval/profile_prompts.py [path-to-checkout] [questions.jsonl]  (always uses current corpus)
Set PROFILE_DETAILS=1 to print ordered chunk IDs, picker digest and token count for each row.
Set PROFILE_GENERAL=1 to measure picker and generation prompts on questions without prepared drafts.
The fake model selects no articles. This measures local pipeline time, excluding token counting.
"""
import hashlib
import json
import os
import statistics
import sys
import time
from pathlib import Path

import tiktoken

sys.path.insert(0, str(Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()))

from copilot.answer import answer_question  # noqa: E402
from copilot.index import build_index  # noqa: E402
from copilot.lakehouse import read_chunks  # noqa: E402
from copilot.llm import FakeLLM  # noqa: E402

index = build_index("bm25_div", chunks=read_chunks(Path("data/lake/chunks.parquet")))
dataset = Path(sys.argv[2] if len(sys.argv) > 2 else "eval/questions.draft.jsonl")
questions = [json.loads(line) for line in dataset.read_text("utf8").splitlines()]
enc = tiktoken.get_encoding("o200k_base")
sources = hashlib.sha256()
general = os.getenv("PROFILE_GENERAL") == "1"
sizes, times = [], []
for q in questions:
    # No generated picks: compare identical retrieval conditions, including the picker prompt.
    model = FakeLLM(lambda _: "{}")
    start = time.perf_counter()
    result = answer_question(q["question"], lang=q["lang"], index=index, llm=model, reviewer=model if general else None)
    if general and result.usage.get("guide"):
        continue
    times.append((time.perf_counter() - start) * 1000)
    sources.update(json.dumps([q["id"], result.sources, model.calls[0][1]["content"]]).encode())
    sizes.append(sum(len(enc.encode_ordinary(m["content"])) for call in model.calls for m in call))
    if os.getenv("PROFILE_DETAILS"):
        print(json.dumps({"id": q["id"], "tokens": sizes[-1], "chunks": [s["chunk_id"] for s in result.sources],
                          "picker": hashlib.sha256(model.calls[0][1]["content"].encode()).hexdigest()}))
print("n", len(times), "input tokens", sum(sizes), "median ms", round(statistics.median(times), 2),
      "p95 ms", round(statistics.quantiles(times, n=20)[18], 2), "source + shortlist SHA256", sources.hexdigest())
