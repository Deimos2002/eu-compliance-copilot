# Load test: 1 to 50 questions at once

**Question:** what breaks first when several people use the assistant at the same time?

**Answer:** shared database connections, not speed. With 10 to 50 questions in flight, 46 of 996 failed (5%), and one
run stalled for 40 seconds. After the fixes, none of 1,125 failed.

## Results (25 December 2026)

Two runs per level, shown as run a / run b. "Time in our app" is everything except waiting for the answer model.

| At once | Version | Questions | Failed | Median s | p95 s | Time in our app, median s | Slowest health check s |
|---:|---|---:|---:|---:|---:|---:|---:|
| 10 | before | 155 | 5 | 3.5 / 4.0 | 9.1 / 9.3 | 0.17 / 0.17 | 0.0 / 0.1 |
| 10 | fixed | 139 | 0 | 3.9 / 3.6 | 9.7 / 9.8 | 0.16 / 0.17 | 0.0 / 0.0 |
| 25 | before | 281 | 25 | 4.2 / 5.5 | 10.7 / 44.5 | 0.17 / 0.17 | 0.2 / 40.1 |
| 25 | fixed | 328 | 0 | 4.0 / 4.5 | 13.0 / 11.4 | 0.17 / 0.17 | 0.1 / 0.1 |
| 50 | before | 560 | 16 | 5.0 / 5.5 | 10.8 / 12.5 | 1.34 / 1.54 | 3.2 / 4.9 |
| 50 | fixed | 658 | 0 | 4.4 / 4.2 | 10.4 / 10.6 | 0.17 / 0.17 | 0.3 / 0.3 |

One at a time (20 questions per version), nothing failed in either version. Raw numbers: `results/loadtest.jsonl`.

## What was wrong

1. **HTTP 500 and stalls.** The answer and embedding caches each shared one SQLite connection without a lock
   (`sqlite3.InterfaceError`, `database is locked`). Fix: a lock around each use (`copilot/llm.py`, `copilot/embeddings.py`).
2. **Swapped search results.** All searches used one DuckDB connection, which holds one result at a time: a second
   search can replace the rows the first is about to read. The citation check cannot catch this, because the quotes
   really are in the (wrong) passages. Fix: one cursor per search (`copilot/retrieval.py`).
   No answer in the runs above had wrong sources. The unit test reproduces it on the same code, and a load test of an
   earlier version (e880917), whose client-side pacing released searches in bursts, had 40 in 885.
3. **Queueing past 40.** A question holds a thread while the model answers, and the framework allows 40. At 50, ten
   visitors and the health probe waited for someone else's answer. Fix: 100 threads (`copilot/api.py`).

`tests/test_concurrency.py` reproduces all three; its tests fail on the code before the fixes.

## Method

- One server per level with the production limits (0.5 CPU, 1 GB), on Ubuntu under WSL 2, with the real corpus and embeddings.
- `loadtest/mock_provider.py` replaces Azure OpenAI, so a run is free. Its answers take as long as 35 real
  `gpt-5-mini` answers did in September 2026 (median 3.8 s, p95 10.2 s) and quote a retrieved passage.
- `loadtest/run.py` keeps N questions in flight for 30 seconds, each from a different visitor address. The per-visitor limit stays on.
- Every question first runs alone. Under load, a different status counts as failed and a different source list as wrong.

## Limits

- The failure rate varies between runs: an earlier round on the same code gave 58 HTTP 500 in 729 questions (8%).
- The mock has no rate limits. In production, the Azure quota or the daily token cap may be reached first.
- Real answers may now take longer than simulated: whole-article context added about 3.6 s after the September run.
- Question embeddings are random vectors, so this measures speed and mix-ups, not search quality.
- `/data` is a local disk here and a network share on Azure. The fixed version has not been load-tested on Azure.

## Run it

On Linux with systemd, from the repository root, with the corpus and embeddings built:

```bash
bash loadtest/run_all.sh /tmp/loadtest
```
