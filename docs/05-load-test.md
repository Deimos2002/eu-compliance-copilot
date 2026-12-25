# Load test: 1 to 50 questions at once

**Question:** what breaks first when several people use the assistant at the same time?

**Answer:** shared database connections, not speed. On Azure, 173 of 479 questions failed (36%) and 24 came back with
the sources of another question (5%). After the fixes, none of 698 did either.

## On Azure (25 December 2026)

Temporary jobs with the production limits (0.5 CPU, 1 GB) and the live data share, simulated answer model, two runs per
level (run a / run b).

| At once | Version | Questions | Failed | Wrong sources |
|---:|---|---:|---:|---:|
| 10 | before | 72 / 66 | 3 / 3 | 3 / 0 |
| 10 | fixed | 73 / 71 | 0 / 0 | 0 / 0 |
| 50 | before | 175 / 166 | 93 / 74 | 4 / 17 |
| 50 | fixed | 287 / 267 | 0 / 0 | 0 / 0 |

| At 50 at once | Median s | p95 s | Slowest health check s |
|---|---:|---:|---:|
| before | 7.8 / 12.3 | 83 / 25.8 | 15.5 / 17.0 |
| fixed | 4.8 / 5.5 | 12.5 / 13.1 | 1.0 / 1.5 |

## On one machine (25 December 2026)

The same code failed less often here: 46 of 996 questions (5%), and one run stalled for 40 seconds. After the fixes,
none of 1,125 failed.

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
   It did not show in the runs on one machine; on Azure it hit 24 of 479 questions. The unit test reproduces it.
3. **Queueing past 40.** A question holds a thread while the model answers, and the framework allows 40. At 50, ten
   visitors and the health probe waited for someone else's answer. Fix: 100 threads (`copilot/api.py`).

`tests/test_concurrency.py` reproduces all three; its tests fail on the code before the fixes.

## Method

- One server per level with the production limits (0.5 CPU, 1 GB) and the real corpus and embeddings: on Ubuntu under
  WSL 2, then as a job on Azure Container Apps.
- `loadtest/mock_provider.py` replaces Azure OpenAI, so a run is free. Its answers take as long as 35 real
  `gpt-5-mini` answers did in September 2026 (median 3.8 s, p95 10.2 s) and quote a retrieved passage.
- `loadtest/run.py` keeps N questions in flight for 30 seconds, each from a different visitor address. The per-visitor limit stays on.
- Every question first runs alone. Under load, a different status counts as failed and a different source list as wrong.

## Limits

- The failure rate varies between runs: an earlier round on the same code gave 58 HTTP 500 in 729 questions (8%).
- The mock has no rate limits. In production, the Azure quota or the daily token cap may be reached first.
- Real answers may now take longer than simulated: whole-article context added about 3.6 s after the September run.
- Question embeddings are random vectors, so this measures speed and mix-ups, not search quality.
- These runs measured the one-call pipeline. A question that makes more model calls holds its thread longer.

## Run it

On Linux with systemd, from the repository root, with the corpus and embeddings built:

```bash
bash loadtest/run_all.sh /tmp/loadtest
```
