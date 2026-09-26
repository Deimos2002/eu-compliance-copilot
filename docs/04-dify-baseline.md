# Dify baseline: custom pipeline vs an off-the-shelf low-code RAG app

**Question:** what does this project's custom pipeline (hybrid retrieval with one chunk per provision,
verbatim citation checks, honest refusals) add over what a consultant can assemble in an hour in
[Dify](https://github.com/langgenius/dify)?

To keep the comparison fair, both arms use the same corpus, the same chunks, the same answer model, the
same questions and the same judge. The differences are retrieval, prompt and verification.

| | Custom pipeline (`--mode rag`) | Dify app (`--mode dify`) |
|---|---|---|
| Chunks | ours | ours (exported, custom delimiter) |
| Retrieval | `hybrid_div`, k=6, opening paragraphs | Dify hybrid search, top-k 6 |
| Answer model | ministral-8b-2512 | ministral-8b-2512 (Mistral plugin, own key) |
| Output | JSON with quotes → verbatim check | free text with `[ref]` tags |
| Scored on | judge verdict, gold cited, refusals, citation validity | judge verdict, gold cited, refusals, **gold retrieved** |

Dify's answers are free text, so the verbatim citation check does **not** apply to them. Having that check
is one of the differences being measured.

## Setup (Dify Cloud, free sandbox plan, about 30 minutes)

1. Create an account at <https://cloud.dify.ai> (you do this yourself).
2. **Settings → Model Provider**: install **Mistral AI** and paste your Mistral key. Use `mistral-embed` as
   the embedding model. Optionally add **OpenAI-API-compatible** with base URL
   `https://api.groq.com/openai/v1` to use Groq.
3. Export the chunks:
   ```bash
   .venv/Scripts/python -m copilot.evals.export_dify
   ```
   This writes `results/dify_upload/{gdpr,aiact}_{en,fr}.txt`, about 2.2 MB in total and git-ignored.
4. **Knowledge → Create**: upload the files for the languages you'll evaluate. Choose **Custom** chunking with
   delimiter `=====` and maximum chunk length 1000 tokens, and switch off "replace consecutive spaces".
   Use **High quality** indexing with `mistral-embed` and **Hybrid search** with top-k 6, no rerank model.
   *Sandbox limits:* the vector storage quota is small. If indexing stops at the limit, index only the
   languages of the split you'll run and write that down in the results. Don't quietly shrink the corpus.
5. **Studio → Create app → Chatbot**. Attach the knowledge base, select `ministral-8b-2512` with temperature
   0, and paste this system prompt:
   ```text
   You answer questions about the EU GDPR and the EU AI Act using only the retrieved context.
   Answer in the language of the question. Be concise.
   After each statement, cite the provision in square brackets exactly as it appears at the start of the
   context passage, e.g. [GDPR Art. 17(1)] or [AI Act Art. 50(2)].
   If the context does not contain the answer, reply with INSUFFICIENT_SOURCES followed by one sentence.
   If the question rests on a false premise, say so and correct it.
   This is general information, not legal advice.
   ```
   This is a normal prompt that anyone setting up Dify might write. It isn't tuned on the eval questions.
   Freeze it before the first run and don't edit it afterwards.
6. **API Access** → create a key and add it to `.env`:
   ```
   DIFY_API_KEY=app-...
   DIFY_APP_MODEL=mistral/ministral-8b-2512
   ```
7. **Studio → ⋯ → Export DSL** and save the file as `docs/dify/compliance-baseline.yml`. That way the app
   configuration is versioned and anyone can rebuild it with *Import DSL*.

## Run

```bash
.venv/Scripts/python -m copilot.evals.run --mode dify --dataset draft --split dev --judge
.venv/Scripts/python -m copilot.evals.run --mode dify --dataset claimrag --split dev --judge
```

Replies are cached in `.cache/dify.sqlite`. If Dify returns a quota error, the run stops and saves what it
has, and running the same command again picks up where it left off.

## Reading the results

- `gold_retrieved_rate` (Dify) vs `hit@6` (ours) compares retrieval quality alone.
- `gold_cited_rate` and the judge's `correct_rate` / `incorrect_rate` compare end-to-end quality.
- The judge is the same model for both arms, with the same caveats as in `eval/judge_review/README.md`
  (kappa about 0.45 against blind labels). Only large gaps count as findings.
- Refusal rate on unanswerable questions: Dify's app refuses only when told to, so it's worth checking.

Results table: *pending the first run.*
