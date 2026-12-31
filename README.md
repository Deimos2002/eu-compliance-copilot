# Compliance Copilot

[![CI](https://github.com/Deimos2002/eu-compliance-copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/Deimos2002/eu-compliance-copilot/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![Azure Container Apps](https://img.shields.io/badge/deployed%20on-Azure%20Container%20Apps-0078D4)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

A bilingual (French/English) assistant for questions on the GDPR and the EU AI Act, answered from the official
texts only. Every answer quotes the regulation word for word, and a deterministic verifier checks each quotation
against the retrieved source before it is shown. If a quotation does not match, the answer is marked as
unverified or withheld.

Live demo: https://copilot-api.ashyisland-fb3eded8.italynorth.azurecontainerapps.io
(the first request after an idle period takes about 35 seconds while the container starts).

> This is general information, not legal advice. The assistant identifies itself as an AI system
> (AI Act Art. 50) and declines questions outside the two regulations.

## The problem

Companies that build or deploy software in the EU now answer to two long, dense regulations: the GDPR (99
articles, 173 recitals) and the EU AI Act (113 articles, 13 annexes, 180 recitals), whose obligations apply in
stages from 2025 to 2028, and later still for some systems already on the market. The questions are concrete ("Must our chatbot say it is an AI?", "Is this a high-risk
system?", "When do we need a DPIA?"), but the people asking, from product managers and developers to small
teams without a lawyer, rarely have time to find the right article.

General-purpose chatbots are the obvious shortcut, and they are unreliable in a specific way. They answer from
memory, and for a recent law that memory is often a draft. The benchmark below shows it: without retrieval,
`gpt-5-mini` answered AI Act questions from the 2021 Commission proposal, with wrong article numbers, missing
application dates and misstated fines, in a confident tone that gives the reader no way to tell. In compliance,
a wrong answer that looks right is worse than no answer.

So the assistant has to meet four requirements:

- **Grounded:** answer from the official texts only, in French or English.
- **Checkable:** quote the article word for word, so the reader can verify the answer in seconds.
- **Honest about limits:** say so, or decline, when the texts do not support an answer; flag any quotation
  that does not match the source instead of showing it as fact.
- **Cheap and transparent to run:** a small model, a daily token budget, and an interface that identifies
  itself as an AI system.

## Contents

- [The problem](#the-problem)
- [Results](#results)
- [Features](#features)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [API](#api)
- [Deployment](#deployment)
- [Evaluation](#evaluation)
- [Security and privacy](#security-and-privacy)
- [Testing](#testing)
- [Project structure](#project-structure)
- [Limitations and roadmap](#limitations-and-roadmap)
- [Contributing](#contributing)
- [License and data](#license-and-data)

## Results

### Current version (December 2026)

Same model (`gpt-5-mini`), same questions, before and after the article picker and the stricter rules. The test
questions were not used to choose or tune the changes:

| | Before (v7) | Now (v8) |
|---|---:|---:|
| **Correct, 129 test questions** | 86 (67%) | **98 (76%)** |
| Partially correct / incorrect / refused | 41 / 1 / 1 | 31 / 0 / 0 |
| Correct, 65 development questions | 44 (68%) | 51 (78%) |
| Tokens per question, all model calls | 4,776 | 6,446 |
| Answer call, median time (the picker adds 0.8 s) | 7.8 s | 9.3 s |

On the test questions 27 answers became fully correct and 15 stopped being so (sign test p = 0.09), so part of the
movement is run-to-run variation. The grader is the same model as the one that answers, which may flatter both
versions; it did not know which version it was grading, and no lawyer has checked the labels. "Partially correct"
usually means one missing condition or exception. Method and grades:
[`eval/benchmarks/`](eval/benchmarks/README.md#article-picker-and-stricter-rules-pipeline-v8).

### Retrieval against the model's memory

Answers from an earlier production version (`gpt-5-mini`) were graded blind by a second model (Claude Opus 5.5)
against the text of the relevant article, on 27 answerable questions in French and English:

| Configuration | Correct | Partially correct | Incorrect | Not answered |
|---|---:|---:|---:|---:|
| `gpt-5-mini` with retrieval (the copilot) | 19 | 7 | 0 | 1 |
| `gpt-5-mini` without retrieval | 14 | 8 | 5 | 0 |

Retrieval matters far more for the AI Act than for the GDPR:

| | Without retrieval: correct / incorrect | With retrieval: correct / incorrect |
|---|---:|---:|
| EU AI Act (12 questions) | 1 / 5 | 9 / 0 |
| GDPR (15 questions) | 13 / 0 | 10 / 0 |

Without retrieval, the model answers AI Act questions from the 2021 Commission proposal. It cites draft article
numbers (Art. 52 instead of Art. 50), restricts chatbot disclosure to "high-risk cases", gives no application
dates and misstates the fine tiers. With retrieval, none of the five incorrect answers remain.

The model has memorised the GDPR, so it answers those questions accurately without retrieval and often lists
more items. Retrieval adds quotations a reader can check, but the copilot shortened long enumerations to their
first items: every one of the seven partially correct answers was missing provisions from the same article.
Without retrieval the model also answers out-of-scope questions (French CCTV rules, VAT) from memory; the
copilot declines them.

### Whole-article context: before and after

The cause of those partial answers was the context, not the model: retrieval works on paragraphs, so the model
saw only part of the article it was answering from. The pipeline now searches on paragraphs and answers from
whole articles. 25 of the answerable questions were asked on the same day on each version, with the same model,
and graded by one model (Claude Fable 5.2):

| 25 questions, `gpt-5-mini` | Correct | Partially correct | Incorrect | No answer | Tokens per question |
|---|---:|---:|---:|---:|---:|
| Paragraph context | 18 | 7 | 0 | 0 | 2,570 |
| Whole-article context, first version | 22 | 2 | 0 | 1 | 3,720 |
| Whole-article context, larger answer budget | 23 | 2 | 0 | 0 | 4,010 |

Six of the seven partial answers became complete: the Art. 35(3) cases, points (f) to (h) of Art. 28(3), the
Art. 46(2) transfer instruments, the Art. 6(3) conditions, all eight prohibited practices of Art. 5, and the
data-governance practices of Art. 10(2). The price is 56% more tokens per question and about 3.6 seconds more
model latency.

The first version showed why a change like this has to be benchmarked and not only reasoned about: with more
context the model twice ran out of its output budget, once leaving the answer to the fallback model and once
failing outright. Raising the budget, and handing a cut-off completion to the fallback model, removed both
failures.

Two answers are still partial. One (consent) was partial before and still omits "freely given". The other
(application dates) had been correct and now gives the main date while only alluding to the others; with one
run per version this cannot be told apart from run-to-run variation. Three answers also carry one quotation
each that failed the word-for-word check, against none before: longer answers quote more. The grader knew
which answer came from which version. Details: [`eval/benchmarks/`](eval/benchmarks/README.md).

The same pattern holds for the free `ministral-8b` model (measured before Mistral was removed in December 2026) and with a second grader (Groq `gpt-oss-120b`). The
question sets are small, the graders are models rather than lawyers, and the two graders agree at κ = 0.48.
Methodology and per-question grades are in [`eval/benchmarks/`](eval/benchmarks/README.md) and
[`eval/judge_review/`](eval/judge_review/README.md).

## Features

| Area | What it does |
|---|---|
| Grounded answers | Answers cite only retrieved regulation text; each quotation is verified verbatim and linked to EUR-Lex |
| Concise answers | A direct answer first, one short line per item, no article numbers in the prose; the verified quotations and their provisions appear in cards under the answer (24 of 25 correct, none incorrect). "What must we do" questions get advice rather than a paraphrase of the statute: the user's facts are taken as given, the answer says why and from when the rule applies and which duty is already in force, then groups the duties by when to act (before signing, before go-live, while it runs), under about 200 words |
| Current law | The AI Act is read from its latest consolidated version (now 27 July 2026, including Regulation (EU) 2026/1744, the Digital Omnibus on AI), found on each refresh; recitals come from the act as published. Every answer and `/api/health` name the version used |
| Application dates | AI Act answers always get Art. 113 (as amended), and each AI Act source shown to the model says from when it applies (so a chatbot's Art. 50 duty is dated 2 August 2026, not 2 February 2025). Questions about dates or the user's own duties also get the whole date table. A code table of application dates (`copilot/dates.py`, quotes checked against the ingested text) checks every date an answer states: a wrong one turns `verified` into `partially_verified` and the correct dates are appended with their Art. 113 / 111 quotations |
| Right provision, not only right words | A verbatim quote can still come from the wrong place: an answer whose quotations include no article or annex of the regulation the question names (all recitals, or only the other regulation) is `partially_verified`, with `grounding_issue` saying why. So is an answer that names an article in brackets ("(Art. 34(1))") without quoting it (`uncited_provision`, the articles in `uncited`). Incident wording ("a hacker stole our database") gets the breach articles' vocabulary added to keyword search, so GDPR Art. 33/34 rank first instead of 29th |
| Fines questions | Questions about fines or penalties get the fines articles whole (GDPR 83-84, AI Act 99-101), so the tier covering the article asked about is always in context (5 of 5 test cases) |
| Conversations | Follow-up questions are rewritten into standalone questions; earlier turns are context, never a source |
| Guardrails | Prompt injections, off-topic requests and noise are declined before retrieval; deterministic checks first, model classifier second. Questions about the assistant itself ("What can you do?", "Qui es-tu ?") get a fixed answer saying what it covers, how answers are checked and its limits (status `about`) |
| Worded refusals | `COPILOT_PLAIN_REPLIES=1` (on in production): declines and refusals are worded in context by the model, from escaped user text, with the fixed text as fallback; a refusal never shows quotations |
| Plain-language rewrite (off) | `COPILOT_PLAIN_LANGUAGE=1`: a second call rewrites verified answers in plain words with quotations and references protected; measured, and left off because it produced one incorrect answer |
| Resilience | Optional fallback model on quota, budget or provider failure (none set in production); verbatim extracts when no model can answer |
| Cost control | Per-client rate limit; paid models share a persistent daily token cap; responses are cached; rules and tables are sent only with the questions they are about; helper calls use the lowest reasoning effort, answers the next one up |
| Privacy | Personal data is redacted from questions before retrieval, model calls, caching and logging |
| Observability | OpenTelemetry traces (model, tokens, latency, citation counts) to Application Insights, without question text |
| Web client | Bilingual, light/dark/auto theme, responsive; a chat where each cited provision opens beside the conversation, as the whole official article with the quoted words highlighted; passages read and rejected quotations listed per answer; follow-up shortcuts, retry on failure; conversation history per tab; no third-party fonts, scripts or trackers |

## Architecture

```mermaid
flowchart LR
    subgraph Offline["Ingestion (weekly job)"]
        EU["EU Publications Office<br/>(Cellar API)"] --> P["Parse XHTML<br/>articles, paragraphs,<br/>recitals, annexes"]
        P --> C[("chunks.parquet<br/>2,939 chunks, FR+EN")]
        C --> E["Embed changed chunks<br/>(Azure text-embedding-3-small)"] --> V[("embeddings.parquet")]
    end
    subgraph Online["Request path"]
        Q["Question + history"] --> R["PII redaction"] --> G{"Input guard<br/>injection patterns,<br/>vocabulary, classifier"}
        G -- "injection / off topic / noise" --> D["Decline<br/>(worded reply,<br/>fixed fallback)"]
        G -- ok --> RW["Follow-up rewriting<br/>(helper model)"]
        RW --> S["Hybrid retrieval<br/>BM25 + vectors (RRF)<br/>provision-diverse"]
        S --> X["Article picker (helper model)<br/>chooses from the titles of the<br/>30 or so nearest articles"]
        X --> CX["Context expansion<br/>picked articles whole;<br/>AI Act Art. 113;<br/>fines articles on fines questions"]
        CX --> L["Answer model<br/>JSON: short answer + passage IDs"]
        L --> VF["Look up official text and verify quotations"]
        VF --> DC["Date and grounding checks<br/>(deterministic)"] --> F["Formatting<br/>bracketed references removed;<br/>quotations shown in the article"]
        F --> CR["Check claims and map each line to evidence"]
        CR -- "one correction at most" --> VF
        CR --> A["Reviewed answer or official extracts"]
        L -- "refused" --> RF["Refusal<br/>(no quotations shown)"]
    end
    C --> S
    V --> S
```

### Request pipeline

| Step | Module | Responsibility |
|---|---|---|
| Redaction | `copilot/pii.py` | Replace e-mails, phone numbers, IBANs, French NIR, card numbers, IP addresses and cued names with placeholders |
| Guard | `copilot/guard.py` | Detect prompt injections with fixed FR/EN patterns, then answer questions about the assistant itself ("What can you do?") with fixed text (status `about`, no model call), then decline noise and off-topic requests; domain vocabulary (≈120 FR/EN terms) passes without a model call. The decline is worded by the helper model when `COPILOT_PLAIN_REPLIES=1` (`copilot/plain.py`), else fixed text |
| Rewriting | `copilot/answer.py` | Turn follow-ups into standalone questions; discard rewrites that copy an earlier question |
| Retrieval | `copilot/retrieval.py`, `copilot/index.py` | BM25 and cosine search fused by reciprocal rank fusion; one chunk per provision (five of six slots reserved for articles), plus well-ranked sibling paragraphs and each article's opening paragraph. The articles the picker chooses (next row), or the two best-ranked ones, are then given to the model whole, in reading order (`with_full_articles`): search on paragraphs, answer from articles. A question that mentions fines or penalties also gets the fines articles whole (GDPR 83-84, AI Act 99-101; `with_fines_articles`), so the tier covering the article asked about is in context. AI Act questions always get Art. 113 (application dates), and Art. 4 (AI literacy) when Art. 16 or 26 is retrieved; Art. 99 (penalties) and Art. 60 (real-world testing) are dropped unless the question asks about them. Incident wording (hack, stole, leak, ransomware; piratage, fuite...) adds the titles of GDPR Art. 33 and 34 to the keyword query, so breach questions are answered from the notification articles |
| Article picker | `copilot/locate.py` | The helper model reads the titles of the articles a wide search finds (60 passages, about 30 articles) and names up to four to read in full, for about 480 tokens. It can only choose from the list; if the call fails, the search ranking is used |
| Generation | `copilot/answer.py`, `copilot/llm.py` | For reviewed answers, the model selects numbered passages. The server looks up their exact text in the sources retrieved for this request. Unknown labels and mixed citation formats fail validation. The standalone path without a reviewer still asks the model for quotations. |
| Verification | `copilot/verify.py` | Each quotation must come from a retrieved source and match it verbatim (whitespace, typographic quotes, hyphen variants and case normalised; ordered elisions allowed). When a long quotation contains a slip, only its longest verbatim part is kept (at least 10 words and 40% of it) and the answer is `partially_verified`. The displayed quotation is rebuilt from the official text |
| Date check | `copilot/dates.py` | Each AI Act date in the answer must match the application-date table for the topic of its sentence (high-risk Annex III / Annex I, AI literacy, prohibitions, GPAI, transparency, penalties). A sentence whose only topic is a chapter reference is re-read without its parentheses, so "(Chapters I and II apply from that date)" does not hide the subject of the sentence. A mismatch downgrades the status, lists the conflict in `date_issues` and appends the table's dates. A leading "Yes." / "No." is removed when the question is not a yes/no question |
| Formatting | `copilot/answer.py` | Bracketed references such as "(Art. 22(2)(a))" are removed from the prose (`without_bracket_refs`): the provisions are shown in the cards with each verified quotation. An answer that is only an introduction ending on a colon gets the verified quotations appended as its list (`with_quoted_list`). A refused answer carries no quotations |
| Plain language (rewrite off) | `copilot/plain.py` | Rewrite the verified answer for non-experts with quotations and legal references swapped for placeholders the model cannot edit; reject the rewrite if a placeholder is missing or duplicated, or a new quotation, reference or figure appears; re-run the verifier; otherwise keep the original. Word guard replies from escaped, untrusted user text, with the fixed message as fallback |
| Grounding check | `copilot/answer.py` | At least one quotation must come from an article or annex of the regulation the question names (either one if it names none); otherwise the status is `partially_verified` and `grounding_issue` is `other_regulation` or `recitals_only` |
| Status | `copilot/answer.py` | `verified`, `partially_verified`, `unverified`, `refused`, `off_topic`, `clarify`, `about`, `unavailable` |

### Design decisions and what each one buys

The pipeline is a fixed workflow, not an autonomous agent. Every question takes the same path, the model is
called at most four times (guard, rewrite, article picker, answer), and every step that can be deterministic is. For a
compliance assistant, a predictable path that can be measured step by step is worth more than a model that
decides its own steps. Each choice below is listed with the reason for it and the measurement behind it.
Where a choice was not measured on its own, that is stated.

**Retrieval: finding the right provision**

| Decision | Why | Measured effect |
|---|---|---|
| Answer from retrieved text, not from the model's memory | The model's memory of a recent law is a draft of it | AI Act, same model: correct answers 1 to 9 of 12, incorrect 5 to 0. On the GDPR, which the model has memorised, retrieval did not help: 10 correct against 13 closed-book |
| Chunk by legal structure (one paragraph per chunk, long paragraphs split at point boundaries) | A citation must point at a provision a reader can open, such as Art. 17(1) | Not measured against fixed-size chunks |
| Index each chunk with its header ("GDPR — Article 17: Right to erasure") | A bare "paragraph 2" is findable only through its article's title | Not measured on its own |
| Hybrid search: BM25 and embeddings fused by reciprocal rank | Keyword search finds exact legal terms, embeddings find paraphrases and cross-language matches | MRR 0.69 (BM25) to 0.80; hit@1 0.58 to 0.73; hit@6 0.88 to 0.94 |
| One chunk per provision, five of six slots reserved for articles | One long article used to fill the whole context; recitals explain but do not bind | ClaimRAG hit@6 0.63 to 0.74, MRR 0.43 to 0.46; draft hit@3 0.88 to 1.00 |
| Search on paragraphs, answer from whole articles | A paragraph is precise to search but incomplete to answer from: the cases, exceptions and list items of one rule sit in other paragraphs. All seven "partially correct" benchmark answers had an incomplete article in context | Whole gold article in context: 14% to 83% (draft), 8% to 51% (ClaimRAG), for a context 1.7 times larger. Effect on graded answers: see Results |
| Let the helper model pick the articles from their titles | Search ranks by shared words and meaning; a reader of the titles sees at once that Art. 8 is about children's consent | All expected articles reach the model for 62 of 63 development questions, against 58. A list of about 30 titles costs 478 tokens and works as well as all 232, which cost 4,000 |

**Generation and verification: not saying more than the text does**

| Decision | Why | Measured effect |
|---|---|---|
| The model selects source labels in JSON | Full passages come from the corpus. The model can still pick the wrong passage. | [Prompt comparison and limits](results/evals/prompt-profile.md#reviewed-answers-without-prepared-drafts) |
| A deterministic verifier checks every quotation by string matching | Asking a model whether a quotation is genuine gives a different answer on different days; string matching gives the same one every time | No answer graded incorrect out of 27. Cost: one correct answer was withheld because its long quotations dropped a few words |
| The displayed quotation is rebuilt from the official text | The model's own words must never appear inside a "verified" quotation | By construction |
| Statuses instead of a single answer (`verified`, `partially_verified`, `unverified`, `refused`) | A wrong answer that looks right is worse than no answer | Unanswerable questions declined 3 of 3; the false-premise question was corrected |
| Short answers, with the references removed by code rather than by the prompt | Long answers were too much to read. Asking the model to leave out article numbers made it answer "see the items below"; letting it write them and stripping the brackets keeps every item | Same 25 questions: 24 correct, 1 partial, 0 incorrect; median 95 words ([details](eval/benchmarks/README.md)) |
| Fines articles added whole on fines questions | Retrieval found the article asked about but not always the fines paragraph for it, and the model then named the wrong tier (€20M / 4% for an Art. 33 breach, which is €10M / 2%) | Correct tier in 5 of 5 penalty cases (GDPR 83(4), 83(5); AI Act 99(4), 101) |
| A refusal shows no quotations | Quoting the GDPR under "I can't answer that" reads as an answer | By construction; covered by tests |
| Input guard: vocabulary check first, model classifier second | Most real questions contain legal vocabulary, so they pass without a model call; the rest need judgement | Out-of-scope questions (French CCTV rules, VAT) declined; the same model without the pipeline answered both from memory |
| Plain-language rewrite behind protected spans, off by default | Non-experts need simpler words, but a rewrite must not touch what was verified. Quotations and references never reach the rewriting model, so they cannot be paraphrased; deterministic checks catch new references, quotations or figures; any failure shows the verified original | Same 25 questions: 23 correct and 0 incorrect with the flag off, 21 correct and **1 incorrect** with it on: the quotations survived, the plain sentences around one were wrong. Left off ([details](eval/benchmarks/README.md#plain-language-rewrite-opt-in-copilot_plain_language1-measured-not-enabled)) |
| Prompt injections detected by fixed FR/EN patterns; only the reply wording is generated | A model must not decide whether it is being attacked, and the injected text must not steer the reply. It is passed HTML-escaped inside a data tag, the reply may not cite law, and the fixed message is the fallback | No false positive on the benchmark questions; covered by tests |
| Follow-ups are rewritten into standalone questions; history is context, never a source | Retrieval needs to know what "and the fines?" refers to, and a forged earlier turn must not become citable | Not measured on a benchmark; covered by tests |

**Operations: staying cheap, private and available**

| Decision | Why | Measured effect |
|---|---|---|
| A small paid model (`gpt-5-mini`) for answers; past the daily cap, the verbatim extracts | Quality where it shows, with a ceiling on spend | Same 14 questions and grader: 11 correct against 8 for the free `ministral-8b`, none incorrect for either. A fallback model can still be configured; none is set since Mistral was removed |
| A persistent daily token budget, a per-client rate limit, a response cache | Limit public use of the paid model | At the threshold the app stops starting paid calls. In-flight calls can take the total over the threshold. |
| Extractive fallback when every model is unavailable | Retrieval still works without a model, so the user still gets the official passages | Covered by tests |
| In-memory DuckDB index, no database server | 2,939 chunks and their vectors fit in memory; a server would cost money and add a failure mode. The `search(query, lang, k)` interface keeps a move to pgvector local to one module | Index and clients ready 0.8 s after the process starts (production log) |
| Scale to zero, one replica at most | It runs inside a free grant; the rate limiter and the budget live in one process, so scaling out needs a shared store first | First request after idle: about 35 s, almost all of it the platform starting the container |
| Personal data is redacted before retrieval, model calls, caching and logging; logs carry no question text | Users type personal data into question boxes | Covered by tests; the request log line carries id, language, length, status and latency only |
| One OpenAI-compatible client for every provider | Switching models is a configuration change, which is what made the model comparisons above cheap | Five providers behind one interface |

**Evaluation: knowing whether a change helped**

| Decision | Why | Measured effect |
|---|---|---|
| A closed-book baseline with the same model | It separates what retrieval adds from what the model already knows | Showed that retrieval is essential for the AI Act and not for the GDPR |
| A retrieval gate in CI with frozen floors (hit@6, MRR) | A retrieval regression should fail the build, not surface in a demo | Runs in CI without an API key |
| A context-coverage metric next to hit@k | hit@k says the article was found, not that the model saw all of it; this gap explained every partial answer | 14% before the whole-article change, which a hit@6 above 0.9 had hidden |
| The model judge is itself checked against a second grader, on a pre-registered holdout | An unvalidated judge measures its own habits | One judging rule proved too harsh and was removed (agreement κ 0.36 to 0.45); a structured judge was tested and rejected |
| A development split to iterate on and a test split scored once per pipeline version | Tuning on the questions you report on inflates the numbers | Pipeline versions are recorded with every run |

## Tech stack

| Layer | Technology |
|---|---|
| Language and API | Python 3.12, FastAPI, Uvicorn, Pydantic |
| Retrieval | BM25 (own implementation), DuckDB vector search, reciprocal rank fusion |
| Data | Parquet via DuckDB, SHA-256 change detection |
| Models | `gpt-5-mini` on Azure OpenAI, EU data zone (answers), `text-embedding-3-small` on Azure OpenAI at 1024 dimensions (embeddings), Groq `gpt-oss-120b` (evaluation judge) |
| Infrastructure | Azure Container Apps and Jobs, Azure Files, Log Analytics, Application Insights, Bicep |
| Delivery | GitHub Actions, GitHub Container Registry, Docker |
| Quality | pytest (+ coverage), ruff, mypy, gitleaks, retrieval regression gate |
| Observability | OpenTelemetry with GenAI semantic conventions; Langfuse for evaluation runs |

## Getting started

You need Python 3.11 or later and an Azure OpenAI resource with a `gpt-5-mini` and a `text-embedding-3-small`
deployment (or an OpenAI key).

```bash
git clone https://github.com/Deimos2002/eu-compliance-copilot.git
cd eu-compliance-copilot
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"      # on macOS/Linux: .venv/bin/python
cp .env.example .env                                 # add AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY
.venv/Scripts/python -m copilot.ingest               # download and parse the regulations (FR + EN)
.venv/Scripts/python -m copilot.ingest.embed         # build embeddings for hybrid retrieval (optional)
.venv/Scripts/uvicorn copilot.api:app --reload       # http://127.0.0.1:8000
```

On Windows, set `PYTHONUTF8=1`. Without embeddings, retrieval falls back to BM25.

## Configuration

All settings are environment variables, read from `.env` locally (template: [`.env.example`](.env.example)) and
from Container Apps settings in production. Any OpenAI-compatible provider works: `azure`, `openai`,
`groq`, `gemini`, `ollama`.

| Variable | Purpose | Production value |
|---|---|---|
| `LLM_PROVIDER`, `LLM_MODEL` | Answer model | `azure`, `gpt-5-mini` |
| `HELPER_PROVIDER`, `HELPER_MODEL` | Guard and follow-up rewriting (defaults to the answer model) | `azure`, `gpt-5-mini` |
| `LLM_FALLBACK_PROVIDER`, `LLM_FALLBACK_MODEL` | Optional backup model, used on quota, budget, outage or empty reply; unset, the answer shows the verbatim extracts | unset |
| `LLM_DAILY_TOKENS` | Daily token cap shared by all paid-model calls | `300000` |
| `COPILOT_BUDGET_DB` | Location of the budget counter (a JSON file beside this path) | `/data/budget.sqlite` |
| `OPENAI_REASONING_EFFORT` | Override for OpenAI reasoning models, for every call (default `low` for answers, `minimal` for helper calls) | unset |
| `RATE_LIMIT_PER_MINUTE`, `RATE_LIMIT_PER_DAY` | Questions per client (0 disables) | `5`, `50` (defaults) |
| `COPILOT_PLAIN_REPLIES` | `1`: guard replies (injection, off topic, unclear) and refusals are worded by the helper model; fixed text on any failure | unset (off); `1` in production |
| `COPILOT_PLAIN_LANGUAGE` | `1`: plain-language rewrite of verified answers (one extra call on the answer model, inside the daily cap, about 575 tokens and 2 s). Not recommended: see Evaluation | unset (off) |
| `JUDGE_PROVIDER`, `JUDGE_MODEL` | Evaluation judge only | `groq`, `openai/gpt-oss-120b` |
| `OPENAI_API_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY` | Provider credentials | Container Apps secrets |
| `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY` | With `LLM_PROVIDER=azure`: the Azure OpenAI resource; `LLM_MODEL` is the deployment name, named after its model | the resource endpoint; the key is a Container Apps secret |
| `EMBED_PROVIDER`, `EMBED_MODEL` | Embeddings for hybrid retrieval (provider defaults to `azure`) | `embed-small-eu` (a `text-embedding-3-small` deployment) |
| `COPILOT_DATA_DIR`, `COPILOT_CACHE_DIR` | Data and response-cache directories | `/data`, `/tmp/copilot-cache` |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | Enables tracing | Container Apps secret |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` | Publishing the benchmark to Langfuse (evaluation only) | unset |

To change a model in production, update the environment; no rebuild is needed:

```bash
az containerapp update --name copilot-api --resource-group rg-copilot \
  --set-env-vars LLM_PROVIDER=azure LLM_MODEL=gpt-5-mini
```

To rotate a key:

```bash
az containerapp secret set --name copilot-api --resource-group rg-copilot --secrets azure-openai-key=<new-key>
az containerapp update --name copilot-api --resource-group rg-copilot --revision-suffix <new-revision> \
  --set-env-vars AZURE_OPENAI_API_KEY=secretref:azure-openai-key
```

The daily counter resets at midnight UTC. It includes reported usage for empty and truncated model replies.
On 30 December it reached 303,291 tokens against a 300,000 threshold. After the threshold, the app can
reuse exact local cache hits. A changed question, model setting or review prompt can cause a cache miss.
The app then shows official passages or uses the configured backup model. The cache is local to the replica.

With `COPILOT_PLAIN_LANGUAGE=1`, each verified answer costs one more call (the answer text plus a short
instruction in, a similar-length answer out) and adds its latency to the response. Rate-limit and daily-cap
messages stay fixed on purpose: generating them would spend the budget they protect.

## API

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Web client |
| `GET` | `/api/health` | Liveness, readiness, active provider and model, AI disclosure text, law versions (`law`) |
| `GET` | `/api/provision/{chunk_id}` | The whole article, recital or annex a passage belongs to |
| `POST` | `/api/ask` | Answer a question |

```bash
curl -s -X POST http://127.0.0.1:8000/api/ask -H "Content-Type: application/json" \
  -d '{"question": "Must a chatbot tell users that it is an AI?", "lang": "en", "history": []}'
```

The request takes `question` (2 to 2,000 characters), an optional `lang` (`fr` or `en`, detected if absent) and
an optional `history` of up to 12 `{role, content}` turns. The server stores nothing.

Response (abridged):

```json
{
  "status": "verified",
  "answer": "Yes. Providers must inform natural persons that they are interacting with an AI system unless ...",
  "citations": [{"ref": "AI Act Art. 50(1)", "quote": "Providers shall ensure that AI systems intended to interact ..."}],
  "sources": [{"label": "S1", "ref": "AI Act Art. 50(1)", "score": 0.0325}],
  "rejected": [],
  "standalone_question": null,
  "redactions": [],
  "model": "gpt-5-mini-2025-08-07",
  "usage": {"input_tokens": 1381, "output_tokens": 161},
  "law": [{"doc": "aiact", "name": "AI Act", "celex": "02024R1689-20260727", "as_of": "2026-07-27", "url": "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:02024R1689-20260727"}],
  "date_issues": [],
  "grounding_issue": null,
  "request_id": "3f9c2a1b"
}
```

`law` names the text each regulation was answered from: `as_of` is the date of the consolidated version for an
amended act, `null` for an act read as published. `date_issues` lists AI Act dates in the answer that disagree
with `copilot/dates.py`, and `grounding_issue` is `other_regulation` or `recitals_only` when no quotation comes from
an article or annex of the regulation the question names. `missing_regulation` flags a question naming both
laws when only one or neither has binding support. `uncited_provision` flags missing article citations.

The API and RAG evaluations run a second check on the final wording using the configured answer model.
`claim_check: "supported"` means the model approved the wording and mapped each numbered line to cited
source labels. The API returns those lists in the original order (`line_sources`). It rejects missing,
duplicate or unknown line IDs. It checks paired quotations in the prose against that line's passages.
The model can still misinterpret a passage or repeat the first call's mistake. `verified` describes
quotation matching, never approval by counsel. For some common questions the API starts with a bilingual
draft tied to a fingerprint of the relevant law (`usage.guide`). It reviews these drafts too.

On a material rejection, the reviewer can suggest a replacement in the same response. Otherwise the API
can ask the generator to correct the draft. It allows one attempt with the original sources. Even a
change to citations alone must pass
quotation, grounding, date and claim checks. If verification fails or cannot finish, the API withholds
the draft (`unverified`) and shows available official passages. `coverage` distinguishes `complete`,
`partial` and `conditional` responses. `usage.review` and `usage.repair` record model costs in tokens;
`usage.repair.review` covers the final check. When `usage.repair.from_review` is true the suggestion's
tokens are already in `usage.review`. `usage.helpers` lists successful helper calls. The evaluation
reports uncached input and output separately. On the [20-question bilingual scorecard](results/evals/scorecard.md),
18 answers passed the published criteria, including 7 of 8 prepared drafts and 11 of 12 generated
answers. These questions informed development. See the [earlier comparison](results/evals/completion.md)
for the results on recurring questions and the remaining gaps on fresh ones.

The [regression cases](eval/benchmarks/claim-failures.jsonl) are three answers from the public demo on
30 December 2026. All 27 quotations matched the official text, but the answers omitted conditions or
misstated deadlines. They test known failure modes. See the [offline measurements](results/evals/prompt-profile.md)
for the scope and cost of these checks.

## Deployment

```mermaid
flowchart TB
    Dev["git push main"] --> CI["GitHub Actions<br/>lint, types, tests, secret scan,<br/>retrieval gate, image build"]
    CI --> GHCR[("GitHub Container Registry")]
    subgraph RG["Azure resource group (Italy North)"]
        subgraph ENV["Container Apps environment (Consumption)"]
            API["copilot-api<br/>scale 0 to 1, HTTPS"]
            JOB["copilot-refresh<br/>weekly job"]
        end
        FS[("Azure Files /data")]
        AI["Application Insights"]
        LA["Log Analytics (daily cap)"]
    end
    GHCR --> API
    GHCR --> JOB
    API --- FS
    JOB --- FS
    API --> AI
    ENV --> LA
    API --> LLM["Azure OpenAI"]
```

The same image runs the API and a weekly refresh job, which re-downloads the regulations, detects changes and
re-embeds only the chunks that changed. For the AI Act it first asks the Publications Office (SPARQL) for the
latest consolidated version, so a new amendment is picked up once it is consolidated; if the lookup fails it
keeps the last known version. The GDPR is still read as published. The API scales to zero when idle and loads its index at start-up. It
runs as a single replica on purpose, because the rate limiter, budget counter and response cache live in one
process (see the note in `main.bicep`). The infrastructure is defined in [`infra/main.bicep`](infra/main.bicep),
and secrets are Container Apps secrets that never enter the image.

First deployment (this creates billable resources, so set up budget alerts first):

```bash
az login
az group create --name rg-copilot --location italynorth
az deployment group create --resource-group rg-copilot --template-file infra/main.bicep \
  --parameters location=italynorth image=ghcr.io/deimos2002/eu-compliance-copilot:latest \
               azureOpenAiEndpoint=https://<resource>.openai.azure.com/ azureOpenAiApiKey=<key> \
               registryUsername=<github-user> registryPassword=<read:packages-token>
az containerapp job start --name copilot-refresh --resource-group rg-copilot   # initial data load
```

CI publishes `:latest` on every push to `main`. Azure pulls a new image only when the revision name changes, so
each release uses a new suffix:

```bash
az containerapp update --name copilot-api --resource-group rg-copilot \
  --image ghcr.io/deimos2002/eu-compliance-copilot:latest --revision-suffix <new-revision>
```

A manual GitHub workflow (`deploy.yml`, OIDC authentication) is also available. The full guide, costs and
lessons learned are in [`docs/03-deployment.md`](docs/03-deployment.md). What breaks first under
load, from 1 to 50 questions at once, is in [`docs/05-load-test.md`](docs/05-load-test.md).

## Evaluation

| Task | Command |
|---|---|
| Retrieval metrics (no API key) | `python -m copilot.evals.run --mode retrieval --retriever hybrid_div --split all` |
| RAG answers, judged | `python -m copilot.evals.run --mode rag --retriever hybrid_div --split dev --judge` |
| Closed-book baseline, judged | `python -m copilot.evals.run --mode closed_book --split dev --judge` |
| Different model | append `--provider openai --model gpt-5-mini` |
| Expert GDPR question set | append `--dataset claimrag` |
| CI regression gate | `python -m copilot.evals.gate` |
| Share of questions whose whole gold article reaches the model (no API key) | `python -m copilot.evals.coverage` |
| Blind human labelling UI | `python -m copilot.evals.review serve` |
| Publish the benchmark to Langfuse (no model call) | `python -m copilot.evals.langfuse_sync` |

There are two question sets: 44 draft FR/EN questions (answerable, unanswerable and false-premise, with gold
articles validated against the official titles) and 146 expert-validated GDPR questions from ClaimRAG-LAW
([data card](eval/DATA_CARD.md)). A stable hash split separates a development set from a test set that is
scored once per pipeline version. Model responses are cached, so re-scoring costs nothing and gives the same
result.

The LLM judge was compared with blind labels from a second model family on 57 answers, including a
pre-registered holdout. One judging rule proved too harsh and was removed, which raised agreement from κ 0.36 to
0.45; a structured alternative judge was tested and rejected. Details are in
[`eval/judge_review/README.md`](eval/judge_review/README.md).

### In Langfuse

`python -m copilot.evals.langfuse_sync` publishes the `gpt-5-mini` benchmark to a Langfuse project (install
with `pip install -e ".[langfuse]"` and set the three `LANGFUSE_*` variables):

- **Dataset.** `copilot-benchmark` holds the 39 draft questions of the benchmark, with the expected behaviour (answer, refuse,
  correct the premise) and the gold articles.
- **Runs.** Two dataset runs, the live RAG copilot and `gpt-5-mini` without retrieval, compared question by
  question in Langfuse's run comparison.
- **Traces.** Each question is a trace with the answer, its status, its citations and quotations, the model,
  tokens and latency.
- **Scores.** The deterministic checks (quotations verified, gold article cited, citation validity, declined
  when out of scope, wrong references for closed-book) and the second model's verdict, as a category and a
  number, with its note and the labeller recorded (a model, not a lawyer).

Nothing is re-asked: answers come from the saved runs and verdicts from `eval/benchmarks/`, so publishing costs
no model call. The live API is not traced to Langfuse; users' questions are never sent to it.

Last gate run (keyless `bm25_div`, all questions with a gold article, 2026-12-10 on `cee4bf5`; floors in
[`eval/gates.json`](eval/gates.json)):

| Question set | n | hit@6 | MRR | Floors |
|---|---:|---:|---:|---|
| Draft | 41 | 0.902 | 0.710 | 0.87 / 0.68 |
| ClaimRAG | 146 | 0.685 | 0.449 | 0.65 / 0.42 |

<details>
<summary>Retrieval results</summary>

| Retriever (draft set, 33 questions with gold) | hit@1 | hit@6 | MRR |
|---|---:|---:|---:|
| BM25 | 0.58 | 0.88 | 0.69 |
| Vector (`mistral-embed`, before the switch to Azure) | 0.70 | 0.94 | 0.79 |
| Hybrid (RRF) | 0.73 | 0.94 | 0.80 |

Provision-diverse retrieval, scored once on the test splits, raised ClaimRAG hit@6 from 0.63 to 0.74 (MRR from
0.43 to 0.46) and draft hit@3 from 0.88 to 1.00.

Finding the right article is not enough to list everything it says. With paragraph-level context, the whole
gold article reached the model for only 14% of the draft questions (5/36) and 8% of the ClaimRAG questions;
all seven answers graded "partially correct" in the benchmark had an incomplete article in context. Giving
the model the two best-ranked articles whole raises this to 83% and 51%, for a context about 1.7 times larger
on the draft set (7.4k to 13.0k characters on average). Keyless retriever (`bm25_div`), all questions with a
gold article: `python -m copilot.evals.coverage`. The effect on graded answers is in [Results](#results).
</details>

<details>
<summary>RAG vs closed-book with the free model (ministral-8b)</summary>

| Question set | Grader | Closed-book: correct / incorrect | RAG: correct / incorrect |
|---|---|---:|---:|
| AI Act (9) | gpt-oss-120b judge | 0/9 / 7/9 | 5/9 / 1/9 |
| AI Act (9) | Claude | 0/9 / 4/9 | 5/9 / 0/9 |
| GDPR expert set (40) | gpt-oss-120b judge | 0.55 / 0.18 | 0.55 / 0.15 |
| GDPR expert set (40) | Claude | 0.23 / 0.13 | 0.68 / 0.03 |

On the same 14 questions and grader, `gpt-5-mini` with retrieval answers 11 fully correctly and `ministral-8b`
answers 8; neither gives an incorrect answer.
</details>

## Security and privacy

- Secrets are injected at runtime (Container Apps secrets in production, a git-ignored `.env` locally). They are
  never logged, cached or written to evaluation outputs, and the git history contains no credentials.
- Personal data is redacted from questions before any processing. Logs record the request id, language,
  question length, status and latency only.
- User input never reaches the answer model as a source. Citations must match retrieved regulation text, so a
  crafted conversation turn cannot be presented as a verified quotation.
- Each client may ask 5 questions per minute and 50 per rolling 24 hours; beyond that the API returns HTTP 429. Clients are
  identified by a salted hash of their IP address, held in memory only. All clients share a persistent daily
  token cap, and the provider credit is prepaid.
- Dependencies are bounded to tested major versions, and CI scans the full git history for leaked credentials
  (gitleaks) on every push.
- Please report vulnerabilities privately to the repository owner rather than in a public issue.

## Testing

```bash
.venv/Scripts/python -m pytest -q --cov=copilot    # tests with coverage
.venv/Scripts/ruff check copilot tests             # lint
.venv/Scripts/mypy                                 # type check
```

The 213 tests (one skipped) run offline with a deterministic fake model. They cover
ingestion, retrieval, the verifier, the date table and date check, the pipeline, guardrails, PII redaction,
conversation handling, rate limiting, budget and fallback logic, the judge and the API. Coverage is 72 % overall
and 94 to 100 % on the modules in the request path (verifier, date check, guard, retrieval, PII, pipeline, rate
limiter). On every push, CI runs lint, type checks, the tests, a secret scan,
ingestion of the live texts and the retrieval regression gate before it builds the image.

## Project structure

```
copilot/
  ingest/          download (Cellar API), change detection, XHTML parsing, embeddings
  refresh.py       scheduled incremental refresh job
  retrieval.py     BM25, vector, hybrid and provision-diverse retrievers
  index.py         retriever construction
  locate.py        article picker (titles of the nearest articles)
  answer.py        RAG pipeline, follow-up rewriting, closed-book baseline, fallbacks
  verify.py        deterministic citation verifier
  dates.py         AI Act application-date table, date check, date note for the prompt
  guard.py         input guardrails, prompt-injection patterns
  plain.py         worded guard replies; plain-language rewrite with protected spans
  pii.py           personal-data redaction
  llm.py           provider client, cache, retries, budget cap, fallback
  embeddings.py    embedding client (Azure OpenAI), incremental re-embedding
  judge.py         LLM judge
  evals/           datasets, metrics, runner, CI gate, labelling tool, Langfuse publishing
  api.py           FastAPI application
  static/          web client
  telemetry.py     OpenTelemetry setup
eval/              question sets, gates, judge validation, benchmarks
infra/main.bicep   Azure infrastructure
docs/              state of the art, stack and budget, deployment, Dify baseline
tests/             test suite
```

## Limitations and roadmap

### Known limitations

- Long enumerations, such as the eight prohibited AI practices or the processor-contract clauses, were often
  shortened to their first items because the model saw only part of the article. It now receives the
  picked articles whole (up to four). An article the picker misses is still seen in part, and a complete article
  in context does not guarantee a complete answer: a dropped condition or exception is the most common fault left.
- About one answer in four still misses something the question needs (31 of 129 test questions).
- Capacity depends on retrieved text, review, corrections and cache hits. The [bilingual scorecard](results/evals/scorecard.md#timing-and-usage) includes successful helper calls.
- Each benchmark is a single run per version, graded by a model.
- Quotation checks establish that the text is genuine. The separate claim review can still miss a condition
  or misread the provision.
- The grounding check works per regulation: a GDPR question correctly answered from an AI Act article (for
  example Art. 10(5) on bias data) is marked `partially_verified` (`other_regulation`). The breach-query
  expansion is a fixed word list; other plain-language gaps need their own entries or the vector retriever.
- The evaluation labels come from models; no lawyer has reviewed them yet.
- The corpus covers the GDPR and the AI Act only.
- The date check recognises topics by keywords per sentence; a date stated for a topic it does not recognise is
  not checked, and an answer that states no date at all is not flagged. When a new amendment moves a date,
  `copilot/dates.py` must be updated by hand (its test fails if a quote no longer matches the ingested text).

### Roadmap

- Complete enumerations: check list coverage deterministically (every lettered point of a cited list present
  in the answer), and repeat each benchmark run to separate a real change from run-to-run variation.
- Claim-level verification (NLI or per-claim judging).
- Legal review of the evaluation labels.
- CNIL decisions and AI Act guidelines as additional sources.

## Contributing

Issues and pull requests are welcome. Please run the tests, `ruff`, `mypy` and the retrieval gate
(`python -m copilot.evals.gate`) before opening a pull request, and include an evaluation run with any change
that affects retrieval or generation.

## License and data

- Code: [MIT](LICENSE).
- GDPR (Regulation (EU) 2016/679) and AI Act (Regulation (EU) 2024/1689): © European Union, reused under
  Commission Decision 2011/833/EU (CC BY 4.0), retrieved from the EU Publications Office.
- ClaimRAG-LAW questions: CC BY 4.0 (see the [data card](eval/DATA_CARD.md)).
