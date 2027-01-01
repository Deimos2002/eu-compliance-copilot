# EU Compliance Copilot

[![CI](https://github.com/Deimos2002/eu-compliance-copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/Deimos2002/eu-compliance-copilot/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![Azure Container Apps](https://img.shields.io/badge/deployed%20on-Azure%20Container%20Apps-0078D4)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

EU Compliance Copilot is a web app that answers questions about the GDPR and the EU AI Act
in English and French. Select a numbered citation to see the passage it refers to in the official text.

[See the saved examples](https://deimos2002.github.io/eu-compliance-copilot/) ·
[Open the live demo](https://copilot-api.ashyisland-fb3eded8.italynorth.azurecontainerapps.io/) ·
[Follow an answer through RAG](#rag-walkthrough) ·
[Run locally](#getting-started) ·
[Explore the API](#api)

![EU Compliance Copilot home page in dark mode, with a question box and four example questions about EU law.](docs/screenshots/home-dark.png)

[View the home page in light mode](docs/screenshots/home-light.png)

## Features

- **Short answers.** Read the main point first, then expand the explanation, timeline, checklist
  or comparison. The app keeps the full answer visible if its checks find that the short version
  leaves out an important condition or exception.
- **Official sources.** Read the law alongside the answer or open it on EUR-Lex. The app shows
  which version it used and flags conflicting dates for the AI Act provisions it recognises.
- **Follow-up questions.** Edit a suggested question or write your own. The app uses the conversation
  for context and looks up the law again for each reply.
- **Gaps in the evidence.** The app tells you when it can answer only part of a question or needs
  more information. If it can't verify a conclusion, it shows the relevant passages when available.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/short-answer-dark.png">
  <img src="docs/screenshots/short-answer-light.png" alt="Short answer about objecting to direct marketing, with two citations to GDPR Article 21 and controls for more details and official sources.">
</picture>

<details>
<summary>See the same answer with “More details” open</summary>

![Expanded answer explaining when you can object to direct marketing and how the company must tell you about that right.](docs/screenshots/expanded-answer.png)

[Read the recorded response and its citations](results/evals/scorecard.jsonl#L51)

</details>

<details>
<summary>See a French answer alongside the text of GDPR Article 7(3)</summary>

![French answer about withdrawing consent, with the explanation expanded and the supporting paragraph highlighted in the article.](docs/screenshots/citation-fr.png)

[View the mobile layout](docs/screenshots/mobile-fr.png) · [Read the recorded response](results/evals/scorecard.jsonl#L44)

</details>

The demo uses AI to provide general information, not legal advice. If the app has been idle,
Azure can take about 35 seconds to start it again.

## RAG walkthrough

> Under GDPR can a company keep profiling me for direct marketing after I object?

The [short-answer screenshot](docs/screenshots/short-answer-dark.png) shows a
[recorded v15 answer](results/evals/scorecard.jsonl#L51) in the current interface.
Follow the retrieval-augmented generation (RAG) process from the
[21 passages in the API response](docs/rag-sources.json) to the two citations in the first sentence.

<details>
<summary>1. Which passages did the search find?</summary>

[BM25 and vector search](copilot/retrieval.py#L217) rank passages by wording and meaning.
The app combines the two rankings using reciprocal rank fusion. Each search contributes
`1 / (60 + rank)` for each passage it returns. A higher score means a better search match.
It doesn't tell you whether the passage supports a particular claim.

The [article picker](copilot/locate.py#L16) can choose up to four provisions by title.
The app then [adds surrounding paragraphs](https://github.com/Deimos2002/eu-compliance-copilot/blob/a4af88dfe649152ffa32623f1911f34f7398d359/copilot/answer.py#L540-L567) so the model can read
conditions and exceptions in context. This question reached the model with **21 passages**.

| Label | Passage | Search score | How the answer used it |
|---|---|---:|---|
| `S2` | GDPR Article 21(2) | 0.03252 | Right to object, including related profiling |
| `S3` | GDPR Article 21(3) | 0.03175 | What must stop after an objection |
| `S4` | GDPR Article 21(4) | 0.00000 | When and how to tell people about the right |
| `S5` | GDPR Article 21(5) | 0.00000 | How people can object by automated means |
| `S15` | GDPR Recital 70 | 0.03252 | Background only. The answer didn't cite it. |

The app assigns a score of zero to paragraphs it adds for context. Two of those paragraphs,
`S4` and `S5`, supplied evidence for the answer. `S15` tied for the highest score, but the
binding rules were in the article itself.

[All 21 recorded passage IDs and scores](docs/rag-sources.json)

</details>

<details>
<summary>2. Where are the prompt templates?</summary>

The run didn't save the raw messages. These links open the source code at the exact
commit that produced the answer.

| Step | What the prompt asks the model to do |
|---|---|
| [Select articles](https://github.com/Deimos2002/eu-compliance-copilot/blob/a4af88dfe649152ffa32623f1911f34f7398d359/copilot/locate.py#L16-L22) | Choose provisions by title, including those that set conditions or exceptions. |
| [Write the answer](https://github.com/Deimos2002/eu-compliance-copilot/blob/a4af88dfe649152ffa32623f1911f34f7398d359/copilot/answer.py#L106-L120) | Use only the numbered passages and return the labels that support the answer. |
| [Review each line](https://github.com/Deimos2002/eu-compliance-copilot/blob/a4af88dfe649152ffa32623f1911f34f7398d359/copilot/claims.py#L18-L40) | Check the claims against the law, identify missing qualifications and match each line to its sources. |

The [v15 message builder](https://github.com/Deimos2002/eu-compliance-copilot/blob/a4af88dfe649152ffa32623f1911f34f7398d359/copilot/answer.py#L752-L792)
combines the instructions, numbered passages and question. The server uses the labels the
model returns to look up the exact wording of each quotation.

The [current answer prompt](copilot/answer.py#L106-L125) asks for the main point first.
The [current review prompt](copilot/claims.py#L18-L39) asks whether that line can stand
alone before the app lets readers expand the rest.

</details>

<details>
<summary>3. Why does the first sentence have two citations?</summary>

> If you object, the controller must stop processing your personal data for direct marketing, including profiling related to that marketing.

Paragraph 2 of [GDPR Article 21](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32016R0679#art_21)
extends the right to object to profiling related to direct marketing. Paragraph 3 says
what the controller must stop doing. The first sentence needs both paragraphs.

The reviewer checks every line against the cited passages and the surrounding law.
Here's how the five lines of the [expanded answer](docs/screenshots/expanded-answer.png)
map to the numbered buttons in the app.

| Answer line | Source labels | Citation buttons |
|---|---|---|
| 1. What must stop, including profiling | `S2`, `S3` | 1, 2 |
| 2. When you can object | `S2` | 1 |
| 3. What happens after you object | `S3` | 2 |
| 4. How the company must tell you about the right | `S4` | 3 |
| 5. Automated ways to object | `S5` | 4 |

The [recorded answer and four quotations](results/evals/scorecard.jsonl#L51) include the
API's verdict: `status: verified`, `claim_check: supported` and `coverage: complete`.
The app returned the answer without a correction.

</details>

## Architecture

Each week, a background job updates the searchable text of both regulations. The API loads it at
startup. Some common questions have a prepared draft. For everything else in scope, the model
writes a draft from the passages it finds. Both go through the same checks.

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

### How the app checks an answer

The [parser](copilot/ingest/) splits the official XHTML into articles, paragraphs, recitals and
annexes. The index used for the published results contained **2,939 English and French passages**.
The [refresh job](copilot/refresh.py) checks for the latest consolidated AI Act and updates the
embeddings for changed passages. The [health endpoint](https://copilot-api.ashyisland-fb3eded8.italynorth.azurecontainerapps.io/api/health)
lists the versions the API has loaded.

1. [FastAPI](copilot/api.py) enforces request limits. The app [redacts personal data it recognises](copilot/pii.py),
   [checks whether the question is in scope](copilot/guard.py) and rewrites follow-ups so they make
   sense on their own.
2. The app can use a [prepared draft](copilot/guides.py) for a common opening question only if the
   source text still matches its stored fingerprint. Otherwise, it combines [keyword and vector
   search](copilot/retrieval.py) using reciprocal rank fusion. The [article picker](copilot/locate.py)
   selects up to four articles to read in full. The app also [follows cross-references](copilot/answer.py).
   For example, a question about data portability can bring in the right to erasure.
3. For a generated answer, the model selects passage IDs and the server copies the official text.
   The server [checks the quotations](copilot/verify.py) and [AI Act dates](copilot/dates.py).
   A [separate review](copilot/claims.py) checks for known omissions and asks the same model to
   match each line to its sources.
4. If the review finds an error, the app can try one correction and check the revised answer again.
   The [web client](copilot/static/index.html) shows the answer or the available evidence.
   The [model client](copilot/llm.py) tracks usage and can reuse an exact cached response after
   the daily budget runs out.

## Design choices

| Choice | Reason and evidence | Trade-off |
|---|---|---|
| Retrieve official texts | In an [earlier comparison](eval/benchmarks/README.md#gpt-5-mini-without-retrieval-closed-book), the same model got 9/12 AI Act answers right with retrieval and 1/12 without. It cited draft article numbers without retrieval. | On the 15 GDPR questions, the model got 10 right with retrieval and 13 without. |
| Search paragraphs, then read whole articles | Exceptions often appear several paragraphs after the rule. In a [25-question comparison](eval/benchmarks/README.md#whole-article-context-pipeline-v4-before-and-after-on-the-same-day), correct answers rose from 18 to 22 with whole articles, then to 23 with a larger output budget. | Average usage rose from 2,570 to 4,010 tokens per question across those changes. |
| Resolve source IDs locally | The server can copy the official wording exactly. In an [offline comparison](results/evals/prompt-profile.md), the picker and first generation prompts used 17.98% fewer tokens across 189 cases with matching sources. | This measures prompt size only. The model can still select the wrong passage. |
| Check the interpretation separately | In [three earlier failures](eval/benchmarks/claim-failures.jsonl), all 27 quotations were authentic. The answers still missed conditions or misstated deadlines. | Review adds latency and can repeat a generation error. The final scorecard shows one such miss. |
| Limit correction to one attempt | Each retry takes time and uses more tokens. [Three of four corrections](results/evals/scorecard.md#scoring-decisions) passed in the last run. | The app withheld the fourth answer. The run did not compare different retry limits. |
| Keep the optional plain-language rewrite off | In a [paired test](eval/benchmarks/README.md#plain-language-rewrite-opt-in-copilot_plain_language1-measured-not-enabled), the rewrite preserved the quotations but introduced an incorrect explanation. | Some answers retain the regulation's terminology. |
| Use one replica and an in-memory index | The corpus fits in memory. [Azure Container Apps](docs/03-deployment.md) scales to zero when idle, and the refresh job shares the data volume with the API. | Cold starts delay the first request. Scaling out would require coordinating rate limits and budget accounting. |

## Results

### Live Azure scorecard, 31 December 2026

Version 15 passed **18 of 20 questions (90/100)**, nine in each language. Each release answered the
same ten English and ten French questions. The [scoring rules](https://github.com/Deimos2002/eu-compliance-copilot/blob/be162be/results/evals/scorecard.md)
were public before the first run. Each pass earned five points. Only the first response counted,
including any correction the app made during that request. An AI model also assessed the wording
against the cited law.

| Release | API marked complete | Passed the rubric | Score | Median | p95 | Total tokens |
|---|---:|---:|---:|---:|---:|---:|
| [v13](https://github.com/Deimos2002/eu-compliance-copilot/commit/be162be) | 17/20 | 13/20 | 65/100 | 8.355 s | 10.70 s | 129,998 |
| [v14](https://github.com/Deimos2002/eu-compliance-copilot/commit/20d1b8a) | 17/20 | 16/20 | 80/100 | 8.385 s | 21.24 s | 154,915 |
| [v15](https://github.com/Deimos2002/eu-compliance-copilot/commit/a4af88d) | 19/20 | 18/20 | **90/100** | 7.55 s | 16.91 s | 107,639 |

On v15, seven of eight prepared drafts and eleven of twelve generated answers passed. All 62
quotations matched the retrieved law. Each of the 88 answer lines pointed to an existing citation.

Two answers scored zero:

- [French rectification](results/evals/scorecard.jsonl#L48) answered the Article 16 question but
  added an overbroad explanation of lawful processing under Article 6. The API marked it complete.
- [English human oversight](results/evals/scorecard.jsonl#L60) failed review after correction.
  The API showed extracts from AI Act Article 14.

At illustrative rates of $0.25 per million input tokens and $2 per million output tokens,
the final run cost an estimated **$0.0601 for 20 requests**. This excludes hosting and
embeddings. The median met the eight-second target. The p95 exceeded the 15-second target.

Each release ran once. Some questions cover the same topic, and earlier answers informed the fixes.
The score measures performance on those familiar questions. Accuracy on new questions remains unknown.

[Scoring decisions and costs](results/evals/scorecard.md) ·
[All 60 responses and citations](results/evals/scorecard.jsonl) ·
[Exact questions and runner](eval/completion.py) ·
[Earlier live comparisons](results/evals/completion.md)

### Earlier test set

The [v7 and v8 comparison](eval/benchmarks/README.md#article-picker-and-stricter-rules-pipeline-v8)
used a separate set of 129 questions. The same model wrote and graded the answers. It marked
86 answers correct on v7 and 98 on v8. Of the 129 answers, 27 went from incorrect to correct
and 15 went the other way (sign test p = 0.09). The questions and scoring rules differ from
the live scorecard, so the scores aren't directly comparable.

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

You'll need Python 3.11 or later and an internet connection to download the regulations.
You can build the search index and run the retrieval checks without an API key.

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

To generate answers, copy [`.env.example`](.env.example) to `.env` and configure a provider:

- **Azure OpenAI:** Set `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_API_KEY`. Use your deployment
  name for `LLM_MODEL`.
- **OpenAI:** Set `LLM_PROVIDER=openai` and `OPENAI_API_KEY`.

For hybrid search, set `EMBED_MODEL` and run `python -m copilot.ingest.embed` once. Skip this
step to use BM25 alone. Providers may charge for generation and embeddings.

Start the server:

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

The fifth line of the [recorded answer](results/evals/scorecard.jsonl#L49) explains when the
controller must give notice of an extension. Its source label, `S3`, points to
[GDPR Article 12(3)](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32016R0679#012.003).
You can fetch the full article using the passage ID
[`gdpr.en.art12.3`](https://copilot-api.ashyisland-fb3eded8.italynorth.azurecontainerapps.io/api/provision/gdpr.en.art12.3).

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
- `answer` contains the full text. When `detail_format` is `details`, `checklist`, `timeline`
  or `comparison`, the first non-empty line passed review as a standalone answer. The client
  can show that line first and let readers expand the rest. If `detail_format` is missing
  or `null`, show the full answer.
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

Each client can ask five questions per minute and 50 in any 24-hour period. If you hit either
limit, the demo returns HTTP 429 with a `Retry-After` header.

All visitors share a daily allowance of 300,000 tokens for Azure model calls. It resets at
midnight UTC. Calls already in progress can push usage over that threshold. The app can still
serve exact matches from its cache until the replica stops.

## Deployment

Once the checks on `main` pass, [GitHub Actions](.github/workflows/ci.yml) publishes a Docker
image with two tags: the commit SHA and `latest`. Azure keeps running the existing version
until you deploy an update. Use the SHA to identify exactly which commit is running.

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

To check a result offline, filter the [saved responses](results/evals/scorecard.jsonl) by
`release` and `id`. Compare the answer and its citations with the grading rule for that question
in the [live scorecard](results/evals/scorecard.md). Running the four batches again sends
requests to the public API and uses its shared allowance.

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

- Avoid entering sensitive information. The API removes identifiers it recognises before it
  searches the law, calls a model or caches a response. It can miss personal data.
- The browser keeps conversations in the tab's session storage. The app logs the request
  language, response time, status and token counts. It leaves questions and answers out of
  those logs.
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

The app searches only the GDPR and the EU AI Act. It doesn't cover national law, enforcement
decisions or guidance from regulators. The date checker uses keywords and can miss a date that
the answer leaves out. Changes to the legal timetable require an update to `copilot/dates.py`.

Future evaluations will use unfamiliar questions, repeat runs to measure how much answers vary
and check whether long lists leave out important exceptions.

## Contributing

Run the [checks](#testing) before opening a pull request. For changes to retrieval or generation,
include an evaluation run and describe any regressions.

## License and data

- Code: [MIT](LICENSE).
- [GDPR](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32016R0679) and
  [EU AI Act](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:02024R1689-20260727):
  © European Union, reused under Commission Decision 2011/833/EU (CC BY 4.0).
- ClaimRAG-LAW questions: CC BY 4.0. See the [data card](eval/DATA_CARD.md).
