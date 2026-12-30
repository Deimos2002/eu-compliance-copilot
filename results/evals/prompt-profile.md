# Offline prompt comparison, 30 December 2026

Base: `14ef930f3f592e6749a54e1a0b6f5458abe4dafe`. Both versions used the same 2,939 English and French passages, including the [consolidated AI Act](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:02024R1689-20260727) and [GDPR](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32016R0679).

## Scope after the legal review change

The comparison below records the earlier prompt and retrieval changes. After adding legal checks, a new pass
counted 272,676 draft and 582,328 ClaimRAG message tokens before the second check. That totals 855,004
(4.44% below the original), excluding generated picks and review. Forcing review prompt construction on the
three historical responses with their original contexts would add 2,439, 2,282 and 1,569 input tokens respectively.
The deterministic rules actually stopped all three before that call. All 27 quotations matched on replay.
The additional model call can outweigh the initial savings. Production latency, net token usage, false
rejections and the accuracy of new answers remain unmeasured.

## Earlier results

Prompt content fell from 894,734 to 842,173 tokens per pass (52,561 fewer, 5.87%). Every row used fewer tokens. All picker user messages matched. No row lost a source ID. Only `q042` and `q046`, two variants of a hiring question, gained passages: AI Act Art. 6(2) and (3). Each still used 73 fewer tokens.

| Dataset | Rows | Tokens before / after | Median ms before / after | p95 ms before / after |
|---|---:|---:|---:|---:|
| Draft (27 EN, 21 FR) | 48 | 285,840 / 269,130 | 3.855 / 2.480 | 6.060 / 3.990 |
| ClaimRAG GDPR (EN, 144 distinct question strings) | 146 | 608,894 / 573,043 | 4.925 / 2.735 | 7.020 / 3.640 |

Times are medians of four run statistics rounded to hundredths before aggregation, on Windows with Python 3.14.7 and DuckDB 1.5.6. Each pair alternated which version ran first. Both local timing metrics fell in all eight pairs. The effect amounts to a few milliseconds. No live model or competitor ran in this test.

The separate retrieval gate passed: draft hit@6 0.886 and MRR 0.684 on 44 rows, ClaimRAG hit@6 0.685 and MRR 0.449 on 146. A hit means a reference appeared in the first six results. This leaves substantial room for improvement on the GDPR set. Quotation matching cannot establish that an answer interprets the law correctly.

## What changed and why

| Problem | Change | Evidence |
|---|---|---|
| The title picker and diverse retriever ran the same search twice. | Share one ranking when the query strings match. Each consumer still sees its own depth. | `test_shared_search_preserves_both_depths` checks one call and two different cutoffs. |
| Every adjacent paragraph repeated the article title. | Send the heading once per group. Keep the label, provision, dates and passage on each source. Shorten repeated instructions. | `eval/profile_prompts.py` counts the complete message contents, including picker input. |
| The prompt told the model to classify an Annex III use as high risk without checking exceptions. | Retrieve Art. 6(2) and (3) alongside direct Annex III hits. Ask the model to check the exception and the profiling rule. | `test_annex_classification_includes_rule_and_exception`. See Art. 6(3) in the consolidated text. |
| The breach prompt conflated the processor and controller and omitted qualifications on 72 hours. | Separate the roles, the start of the clock and the feasibility condition. | GDPR Art. 33(1) and (2). The effects on live answers still need review. |
| A citation to Art. 4 could satisfy a reference to 4a. A comparison could pass with evidence for just one law. | Distinguish inserted articles, including French *bis*, and warn when binding evidence for one law is missing. Withhold empty or malformed answers. | `test_inserted_articles_are_distinct`, `test_incomplete_or_malformed_evidence`. The two-law warning can also appear when one law is only background. |
| The help answer buried examples under an explanation of the product. | Lead with scope and one example. Keep the legal limits. Ask for the missing fact when it changes the outcome. | Fixed help text fell from 113 to 45 whitespace-separated words in English and 136 to 55 in French. Generated tone needs a live assessment. |
| Examples sent longer questions than the labels showed. | Put the composer first. Show the complete wording and let visitors edit before sending. Keep the AI disclosure visible. Expand quotations inline without requesting another page. | Edge 159 on Windows, scale 1, reduced motion: 1280×800, 861×720, 390×844, 320×640. Tab and Enter selected an example without sending. Enter submitted it. Opening the article marked the quote; Escape returned focus. English light and French dark home screens fit horizontally. The answer used a fixture and real law text. |

## Competitor references

Public product pages reviewed on 30 December 2026 describe [GovReady's EUR-Lex citations](https://companion.governanceready.com/), [AnnexOps' plain-English answers and compliance records](https://annexops.com/ai-compliance-assistant-eu-ai-act) and [AiActo's guided questions and two-law drafting](https://www.aiacto.eu/en/fonctionnalites/assistant-ia). These informed the choice to focus on inspecting evidence, conditional answers and coverage of both laws. The demo remains a question-answering tool. It does not manage compliance records or run an audit. Vendor descriptions establish no comparative speed or accuracy.

## Reproduction

From the project root with the development environment active, install the optional counter (`python -m pip install tiktoken==0.14.0`). Use the same `data/lake/chunks.parquet` for both runs. A new ingestion may pick up a newer law version.

```powershell
git archive --format=zip -o before.zip 14ef930 copilot
Expand-Archive before.zip -DestinationPath .cache/before
$env:PROFILE_DETAILS = "1"
python eval/profile_prompts.py .cache/before eval/questions.draft.jsonl
python eval/profile_prompts.py . eval/questions.draft.jsonl
python eval/profile_prompts.py .cache/before eval/claimrag_gdpr.jsonl
python eval/profile_prompts.py . eval/claimrag_gdpr.jsonl
python -m copilot.evals.gate
```

The profiler uses `bm25_div`, no history or product guard, and a fake model returning `{}` for both calls. The picker selects no additional articles. Time covers the local answer pipeline with a warm index and excludes token counting. `o200k_base` counts message content only. Live picks, embeddings, generated answers, API overhead, billing, cold starts and model latency are outside this measurement.
