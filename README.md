# EU Compliance Copilot

[![CI](https://github.com/Deimos2002/eu-compliance-copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/Deimos2002/eu-compliance-copilot/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![Azure Container Apps](https://img.shields.io/badge/deployed%20on-Azure%20Container%20Apps-0078D4)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

## The problem

> Under GDPR, can a controller take three months to respond to a complicated access request?

A team that hears “yes” could miss its first deadline. [GDPR Article 12(3)](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32016R0679#012.003)
requires the controller to report what action it has taken without undue delay and within one
month of receipt. It can extend that period by up to two months where necessary, taking account
of the complexity and number of requests. It must still tell the person about the extension and
explain why within the first month.

Compliance Copilot helps teams check questions like this against the GDPR and the EU AI Act
in English or French. You can trace each reviewed answer line to the official text and read
the surrounding article. That matters when a missing condition changes what you have to do.

[Try the live demo](https://copilot-api.ashyisland-fb3eded8.italynorth.azurecontainerapps.io/) ·
[Read the recorded answer](results/evals/scorecard.jsonl#L49) ·
[Run locally](#getting-started)

The demo provides general information, not legal advice. It identifies itself as an AI system.
After an idle period, the first request can take about 35 seconds while Azure starts the container.

## Features

- **Ask in either language.** Edit an example or ask your own question. Follow-ups use the conversation
  for context. Only passages from the two regulations can serve as evidence.
- **Check an answer line by line.** Open a citation to see the quoted words highlighted in the full
  provision, follow the EUR-Lex link or inspect the other passages the assistant read.
- **Check which law applies.** Responses identify the source version. For recognised AI Act topics,
  the API checks stated application dates and flags conflicts with the legal timetable.
- **See what the evidence supports.** The API distinguishes complete, partial and conditional answers.
  If a draft fails review, it can try one correction. When it cannot support the conclusion, it
  withholds the draft and shows relevant official extracts when available.

On the [live bilingual scorecard](#results), **18 of 20 answers passed (90/100)**. These questions
informed development. The [published responses](results/evals/scorecard.jsonl) include the misses.

## Architecture

The weekly job builds a searchable copy of the law. The API loads it at startup. The diagram
follows an in-scope question through the two paths that produce a draft. Both use the same checks.

```mermaid
flowchart TD
    EU["EU Publications Office"] --> Job["Weekly refresh: parse and embed changes"]
    Job --> Data[("Azure Files: passages and vectors in Parquet")]
    Data --> Index["In-memory index: BM25 and DuckDB"]
    Web["Web client or API caller"] --> API["FastAPI: rate limit, redact, check scope"]
    API --> Route{"Eligible for a prepared draft?"}
    Index --> Route
    Route -->|Yes| Draft["Load draft and matching legal passages"]
    Route -->|No| Search["Search passages and select articles"]
    Search --> Generate["Generate answer and select source IDs"]
    Draft --> Check["Check quotations, provisions and dates"]
    Generate --> Check
    Check --> Review["Review claims and map lines to sources"]
    Review -->|Supported| Answer["Answer with citations and coverage"]
    Review -->|First rejection only| Repair["One correction using the same evidence"]
    Repair --> Check
    Review -->|Unresolved| Extracts["Withhold draft and show available extracts"]
```

### How a question reaches an answer

1. [Ingestion](copilot/ingest/) splits the official XHTML into articles, paragraphs, recitals and
   annexes. The [refresh job](copilot/refresh.py) looks up the latest consolidated AI Act and
   re-embeds changed passages. The measured corpus held **2,939 English and French passages**.
   The [health endpoint](https://copilot-api.ashyisland-fb3eded8.italynorth.azurecontainerapps.io/api/health)
   reports the versions currently loaded.
2. [FastAPI](copilot/api.py) enforces the request limits. The pipeline [redacts recognised personal
   data](copilot/pii.py), [checks scope](copilot/guard.py) and rewrites follow-ups as standalone
   questions. Requests outside the two regulations can end here.
3. For narrow, recurring questions without prior turns, [prepared drafts](copilot/guides.py) require
   a matching fingerprint of the source text. If the law changes, the old draft no longer qualifies.
   The general path combines [keyword and vector search](copilot/retrieval.py) using reciprocal rank
   fusion. The [article picker](copilot/locate.py) can select up to four articles to read in full.
   [Context expansion](copilot/answer.py) adds relevant cross-references, such as the erasure
   provision for a question about data portability.
4. The answer model selects passage IDs. The server resolves them against the retrieved sources,
   [verifies quotations](copilot/verify.py) and [checks AI Act dates](copilot/dates.py).
   [Claim review](copilot/claims.py) checks for known omissions and asks the configured answer
   model in a separate call to assess the wording and associate each line with evidence.
5. A corrected answer goes through the checks again. The [web client](copilot/static/index.html)
   displays citations, warnings or extracts. The [model client](copilot/llm.py) tracks usage and
   can reuse exact cached responses when the paid budget runs out.

## Design choices

| Choice | Reason and evidence | Trade-off |
|---|---|---|
| Retrieve official texts | In an [earlier comparison](eval/benchmarks/README.md#gpt-5-mini-without-retrieval-closed-book), the same model got 9/12 AI Act answers right with retrieval and 1/12 without. It cited draft article numbers without retrieval. | On the 15 GDPR questions, the model got 10 right with retrieval and 13 without. |
| Search paragraphs, then read whole articles | Exceptions often appear several paragraphs after the rule. In a [25-question comparison](eval/benchmarks/README.md#whole-article-context-pipeline-v4-before-and-after-on-the-same-day), correct answers rose from 18 to 22 with whole articles, then to 23 with a larger output budget. | Average usage rose from 2,570 to 4,010 tokens per question across those changes. |
| Resolve source IDs locally | The server can copy the official wording exactly. In an [offline comparison](results/evals/prompt-profile.md), the picker and first generation prompts used 17.98% fewer tokens across 189 cases with matching sources. | This measures prompt size only. The model can still select the wrong passage. |
| Check the interpretation separately | In [three earlier failures](eval/benchmarks/claim-failures.jsonl), all 27 quotations were authentic. The answers still missed conditions or misstated deadlines. | Review adds latency and can repeat a generation error. The final scorecard shows one such miss. |
| Limit correction to one attempt | A fixed limit bounds the work per request. [Three of four corrections](results/evals/scorecard.md#scoring-decisions) passed in the last run. | The fourth answer was withheld. The run did not compare different retry limits. |
| Keep the optional plain-language rewrite off | In a [paired test](eval/benchmarks/README.md#plain-language-rewrite-opt-in-copilot_plain_language1-measured-not-enabled), the rewrite preserved the quotations but introduced an incorrect explanation. | Some answers retain the regulation's terminology. |
| Use one replica and an in-memory index | The corpus fits in memory. [Azure Container Apps](docs/03-deployment.md) scales to zero when idle, and the refresh job shares the data volume with the API. | Cold starts delay the first request. Scaling out would require coordinating rate limits and budget accounting. |

## Results

### Live Azure scorecard, 31 December 2026

Each release received the same ten English and ten French questions. The [criteria published
before the first run](https://github.com/Deimos2002/eu-compliance-copilot/blob/be162be/results/evals/scorecard.md)
award five points per pass. Only the first response counts, including any correction within
that request. The score includes an AI assessment of the wording against the cited law.

| Release | API marked complete | Passed the rubric | Score | Median | p95 | Total tokens |
|---|---:|---:|---:|---:|---:|---:|
| [v13](https://github.com/Deimos2002/eu-compliance-copilot/commit/be162be) | 17/20 | 13/20 | 65/100 | 8.355 s | 10.70 s | 129,998 |
| [v14](https://github.com/Deimos2002/eu-compliance-copilot/commit/20d1b8a) | 17/20 | 16/20 | 80/100 | 8.385 s | 21.24 s | 154,915 |
| [v15](https://github.com/Deimos2002/eu-compliance-copilot/commit/a4af88d) | 19/20 | 18/20 | **90/100** | 7.55 s | 16.91 s | 107,639 |

The final run passed **9/10 in each language**. Seven of eight answers that started from prepared
drafts passed, as did eleven of twelve generated answers. All 62 displayed quotations matched the
retrieved law. All 88 answer lines referenced existing citation labels.

Two answers scored zero:

- [French rectification](results/evals/scorecard.jsonl#L48) answered the Article 16 question but
  added an overbroad explanation of lawful processing under Article 6. The API marked it complete.
- [English human oversight](results/evals/scorecard.jsonl#L60) failed review after correction.
  The API showed extracts from AI Act Article 14.

At illustrative rates of $0.25 per million input tokens and $2 per million output tokens,
the final run cost an estimated **$0.0601 for 20 requests**. This excludes hosting and
embeddings. The median met the eight-second target. The p95 exceeded the 15-second target.

These are regression results on known questions. Each release ran once. Some questions share a
topic, and the fixes drew on previous responses. Accuracy on unfamiliar questions remains unmeasured
for v15.

[Scoring decisions and costs](results/evals/scorecard.md) ·
[All 60 responses and citations](results/evals/scorecard.jsonl) ·
[Exact questions and runner](eval/completion.py) ·
[Earlier live comparisons](results/evals/completion.md)

### Earlier test set

The [v7 and v8 comparison](eval/benchmarks/README.md#article-picker-and-stricter-rules-pipeline-v8)
used a separate 129-question test set. The model grader rated 86 answers correct on v7 and 98 on
v8. Of the paired answers, 27 improved to correct and 15 lost that rating (sign test p = 0.09).
The answer and grading calls used the same model. The different questions and scoring rules
prevent a direct comparison with the live scorecard.

## Tech stack

| Layer | Technology |
|---|---|
| API and client | Python 3.11+, FastAPI, Pydantic, Uvicorn, HTML, CSS and JavaScript |
| Retrieval and data | BM25, DuckDB, Parquet, Azure OpenAI `text-embedding-3-small` (1,024 dimensions) |
| Answers and review | Azure OpenAI `gpt-5-mini` in the EU data zone |
| Infrastructure | Azure Container Apps and Jobs, Azure Files, Bicep, Docker, GHCR |
| Monitoring and evaluation | OpenTelemetry, Application Insights, Log Analytics, optional Langfuse |
| CI | GitHub Actions, pytest, Ruff, mypy, Gitleaks and retrieval checks |

## Getting started

Install Python 3.11 or later. You can ingest the law and run the retrieval checks without a
model key. The initial download needs internet access.

```bash
git clone https://github.com/Deimos2002/eu-compliance-copilot.git
cd eu-compliance-copilot
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m copilot.ingest
python -m copilot.evals.gate
```

In Windows PowerShell, replace `source .venv/bin/activate` with `.\.venv\Scripts\Activate.ps1`
and set `$env:PYTHONUTF8 = "1"` before ingestion.

For generated answers, copy [`.env.example`](.env.example) to `.env`. Set `AZURE_OPENAI_ENDPOINT`,
`AZURE_OPENAI_API_KEY` and the deployment name in `LLM_MODEL`. For OpenAI directly, set
`LLM_PROVIDER=openai` and `OPENAI_API_KEY`. Model and embedding calls may incur charges.

For hybrid search, configure `EMBED_MODEL` and run `python -m copilot.ingest.embed` once.
Skip this step to use BM25 alone. Start the server with:

```bash
python -m uvicorn copilot.api:app --reload
```

Open [the local app](http://127.0.0.1:8000/) or [the API documentation](http://127.0.0.1:8000/docs).

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/` | Bilingual web client |
| `GET` | `/api/health` | Readiness, provider, model, AI disclosure and law versions |
| `GET` | `/api/provision/{chunk_id}` | Whole article, recital or annex containing a cited passage |
| `POST` | `/api/ask` | Ask a question with optional language and conversation history |

```bash
curl -s -X POST http://127.0.0.1:8000/api/ask \
  -H "Content-Type: application/json" \
  -d '{"question":"Under GDPR, can a controller take three months to respond to a complicated access request?","lang":"en","history":[]}'
```

`question` takes 2 to 2,000 characters. Omit `lang` for automatic detection or pass `en` or `fr`.
`history` accepts up to 12 `{role, content}` turns. The client sends the history with each request.

### Reading a response

In the recorded example, the fifth line maps to `S3`. The server resolved `S3` to
[`gdpr.en.art12.3`](https://copilot-api.ashyisland-fb3eded8.italynorth.azurecontainerapps.io/api/provision/gdpr.en.art12.3).
Here are the relevant fields from the [full record](results/evals/scorecard.jsonl#L49):

```json
{
  "status": "verified",
  "coverage": "complete",
  "claim_check": "supported",
  "line_sources": [["S3"], ["S3"], ["S3"], ["S3"], ["S3"], ["S4"]]
}
```

- `status` reports quotation and grounding checks (`verified`, `partially_verified`, `unverified`)
  or a different outcome (`refused`, `off_topic`, `clarify`, `about`, `unavailable`).
- `claim_check` records the review verdict. `coverage` can be `complete`, `partial` or `conditional`.
  Each entry in `line_sources` refers to a non-empty answer line in order. Match its labels to
  `citations` to inspect the official wording. `sources` lists the retrieved passages.
- `law` identifies the regulation versions. `date_issues` reports conflicting AI Act dates.
  `grounding_issue` can flag missing support for a named regulation, reliance on recitals alone or
  an uncited provision. `extracts` can supply evidence when the answer is withheld.
- `usage` separates generation, `helpers`, `review` and `repair`. `usage.guide` identifies a
  prepared draft. `usage.repair.review` covers the final check. When `usage.repair.from_review`
  is true, the first review already includes the replacement's tokens.

## Configuration

The application reads environment variables from `.env` locally and Container Apps settings in
Azure. [Model clients](copilot/llm.py) support `azure`, `openai`, `groq`, `gemini` and `ollama`.

<details>
<summary>Model, storage and monitoring settings</summary>

| Variables | Purpose |
|---|---|
| `LLM_PROVIDER`, `LLM_MODEL` | Generation and review. The demo uses `azure` and `gpt-5-mini`. |
| `HELPER_PROVIDER`, `HELPER_MODEL` | Classification, follow-up rewriting and article selection. Defaults to the answer model. |
| `LLM_FALLBACK_PROVIDER`, `LLM_FALLBACK_MODEL` | Optional backup on quota, budget or provider failure. Unset in the demo. |
| `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY` | Azure OpenAI resource endpoint and secret. Use deployment names for models. |
| `OPENAI_API_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY` | Credentials for other providers. |
| `OPENAI_REASONING_EFFORT` | Override the default effort levels for reasoning models. |
| `EMBED_PROVIDER`, `EMBED_MODEL` | Embeddings for hybrid retrieval. The demo uses Azure's `embed-small-eu` deployment. |
| `LLM_DAILY_TOKENS`, `COPILOT_BUDGET_DB` | Paid token threshold and counter location. The demo uses `300000` and `/data/budget.sqlite`; the counter uses the `.json` extension. |
| `RATE_LIMIT_PER_MINUTE`, `RATE_LIMIT_PER_DAY` | Per-client request limits. Defaults: `5` and `50`. Set either to `0` to disable that window. |
| `COPILOT_DATA_DIR`, `COPILOT_CACHE_DIR` | Persistent corpus and local response cache. The demo uses `/data` and `/tmp/copilot-cache`. |
| `COPILOT_PLAIN_REPLIES` | `1` enables generated decline messages with a fixed fallback. Enabled in the demo. |
| `COPILOT_PLAIN_LANGUAGE` | `1` enables an additional rewrite of verified answers. Off by default. |
| `JUDGE_PROVIDER`, `JUDGE_MODEL` | Evaluation judge only. The template uses `groq` and `openai/gpt-oss-120b`. |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | Enables Azure tracing. |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` | Optional publishing of saved evaluation runs. |

</details>

The public demo allows five questions per minute and 50 per rolling 24 hours per client.
HTTP 429 includes `Retry-After`. All visitors share a 300,000-token daily threshold for Azure
model calls. It resets at midnight UTC. In-flight calls can take the total over the threshold.
Exact cache hits can still work after that point. The cache disappears when the replica stops.

## Deployment

[GitHub Actions](.github/workflows/ci.yml) builds and pushes a Docker image tagged with the commit
SHA and `latest` after the checks on `main` pass. Deploy the tested SHA to make the running
version traceable. Publishing an image and updating Azure are separate steps.

```bash
# In Bash, set RELEASE_SHA to the full tested Git commit for an existing deployment.
az containerapp update --name copilot-api --resource-group rg-copilot \
  --image "ghcr.io/deimos2002/eu-compliance-copilot:${RELEASE_SHA:?Set RELEASE_SHA first}"
```

The [Bicep template](infra/main.bicep) defines the API, weekly refresh job, shared storage and
monitoring. The API reads the refreshed files on its next startup. See the [deployment guide](docs/03-deployment.md)
for initial provisioning, secrets and budget alerts, and the [load test](docs/05-load-test.md)
for behaviour under concurrent requests. Provisioning Azure resources can incur charges.

## Evaluation

The [live scorecard](results/evals/scorecard.md) includes the four batches and grading rules.
Running them sends requests to the public API and consumes its shared allowance.
For an offline audit, inspect the [saved JSON lines](results/evals/scorecard.jsonl). Filter by
`release` and `id`, then compare the answer and each cited passage with the rule for that question.

The separate retrieval evaluation uses 48 draft questions and 146 expert-validated GDPR questions
from [ClaimRAG-LAW](eval/DATA_CARD.md). The CI check scores questions with a reference article.
Hit@6 measures how often a reference appears in the first six results. Mean reciprocal rank (MRR)
rewards placing the first relevant result higher.

| BM25 with provision diversity, v15 | Questions with references | Hit@6 | MRR | [Minimums](eval/gates.json) |
|---|---:|---:|---:|---:|
| Draft | 44 | 0.886 | 0.684 | 0.87 / 0.68 |
| ClaimRAG | 146 | 0.685 | 0.449 | 0.65 / 0.42 |

<details>
<summary>Evaluation commands and earlier experiments</summary>

Run from the repository root after ingestion. Hybrid retrieval needs embeddings. Generation,
judging and query embeddings can use paid APIs.

| Task | Command |
|---|---|
| Retrieval metrics without a key | `python -m copilot.evals.run --mode retrieval --retriever bm25_div --split all` |
| Whole-article coverage | `python -m copilot.evals.coverage` |
| Answers with retrieval | `python -m copilot.evals.run --mode rag --retriever hybrid_div --split dev --judge` |
| Closed-book baseline | `python -m copilot.evals.run --mode closed_book --split dev --judge` |
| Change dataset or model | Append `--dataset claimrag` or `--provider openai --model gpt-5-mini` |
| Blind labelling interface | `python -m copilot.evals.review serve` |
| Publish saved runs to Langfuse | `python -m copilot.evals.langfuse_sync` after `pip install -e ".[langfuse]"` |

The [retrieval experiments](results/evals/RESULTS.md) compare BM25, vector and hybrid search.
The [judge comparison](eval/judge_review/README.md) covers 57 answers and a separate holdout.
The [prompt profile](results/evals/prompt-profile.md) separates offline token measurements from
live usage. Langfuse publishing uses saved evaluations and does not send live user conversations.

</details>

## Security and privacy

- The web client stores conversations in the browser tab's session storage. The API redacts
  recognised identifiers before retrieval, model calls and caching. Redaction can miss personal
  data. Avoid entering sensitive information.
- Request logs contain operational metadata such as language, latency, status and token counts.
  The application omits question and answer text from these logs.
- The [rate limiter](copilot/ratelimit.py) uses a salted hash of the client's IP address in memory.
  The shared token counter persists on Azure Files.
- Keep credentials in the ignored `.env` file or Container Apps secrets. CI scans Git history with
  Gitleaks. Please report vulnerabilities privately to the repository owner.

## Testing

With the development dependencies installed and the corpus ingested:

```bash
python -m pytest -q --cov=copilot
ruff check copilot tests
python -m mypy
python -m copilot.evals.gate
```

On the [tested v15 commit](https://github.com/Deimos2002/eu-compliance-copilot/actions/runs/52968578589),
389 local tests passed. One optional Langfuse test skipped because its saved runs were absent.
The [claim tests](tests/test_claims.py) include bilingual draft selection, missing qualifications
and review failures. The tests use simulated model responses for repeatability.

## Project structure

| Path | Contents |
|---|---|
| [`copilot/`](copilot/) | API, retrieval, generation, verification, web client and ingestion |
| [`copilot/evals/`](copilot/evals/) | Evaluation runner, metrics, regression checks and publishing |
| [`eval/`](eval/) | Question sets, scoring thresholds, live runner and historical grades |
| [`results/evals/`](results/evals/) | Published responses, scorecards and prompt measurements |
| [`infra/`](infra/) and [`docs/`](docs/) | Azure resources, design notes, deployment and load tests |
| [`tests/`](tests/) | Automated tests |

## Limitations and roadmap

The corpus covers the GDPR and the EU AI Act. National law, enforcement decisions and regulatory
guidance fall outside its scope. The date checker recognises specific topics by keyword and can
miss an omitted date. Changes to the legal timetable require an update to `copilot/dates.py`.

The next evaluation priorities are to test unfamiliar questions, repeat runs to measure variation
and check whether long lists preserve every material exception. The two remaining scorecard
failures concern unnecessary legal claims and a withheld answer about human oversight.

## Contributing

Run the [checks](#testing) before opening a pull request. For changes to retrieval or generation,
include an evaluation run and describe any regressions.

## License and data

- Code: [MIT](LICENSE).
- [GDPR](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32016R0679) and
  [EU AI Act](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:02024R1689-20260727):
  © European Union, reused under Commission Decision 2011/833/EU (CC BY 4.0).
- ClaimRAG-LAW questions: CC BY 4.0. See the [data card](eval/DATA_CARD.md).
