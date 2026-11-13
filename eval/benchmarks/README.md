# Benchmark: live copilot (gpt-5-mini) graded by a second model

**Date:** 2026-09-27. **System:** the live Azure deployment (revision v9): `gpt-5-mini` for answers and for
the guard / follow-up rewriting, hybrid retrieval with sibling paragraphs, pipeline v3, input guard on. The
39 draft questions were asked through the public API exactly as a visitor would.

**Grader:** Claude Opus 5.5, reading each answer against the official article text, on the scale used for the
judge validation (`../judge_review/`): correct / partially correct (core right, a key element missing or a
wrong side detail) / incorrect / refused. **A model, not a lawyer:** these labels measure one strong model's
reading, not legal correctness. Labels: `gpt5mini_live_draft.claude-opus-5-5.jsonl`.

## Results (31 of 39 questions graded)

| Answerable (n = 27) | Count |
|---|---:|
| Correct | **19** (70 %) |
| Partially correct | 7 (26 %) |
| Incorrect | **0** |
| No answer shown (unverified) | 1 |

Unanswerable (3/3) were declined; the false-premise question graded (q034) was corrected.

Not graded yet (to rerun): q014, q020, q022 came back **empty** from gpt-5-mini (long French lists; fixed in
`02a75c1`: empty completions fall back, more output room), and q035-q039 were answered by the free fallback
model because the **daily token cap was reached** during the run (the cap works as designed).

## gpt-5-mini without retrieval (closed-book)

Same 27 answerable questions, `python -m copilot.evals.run --mode closed_book --provider openai --model
gpt-5-mini --split all` (run `20260927-011030`), graded the same way. Labels:
`gpt5mini_closed_book_draft.claude-opus-5-5.jsonl`.

| | Correct | Partially correct | Incorrect | No answer |
|---|---:|---:|---:|---:|
| AI Act (12), closed-book | 1 | 6 | **5** | 0 |
| AI Act (12), RAG | **9** | 3 | **0** | 0 |
| GDPR (15), closed-book | **13** | 2 | 0 | 0 |
| GDPR (15), RAG | 10 | 4 | 0 | 1 |

- **AI Act:** the bare model answers from the 2021 proposal ("proposed Regulation", Art. 52 for chatbots,
  disclosure "for high-risk cases", no application dates, a wrong second fine tier, the FRIA confused with a
  GDPR DPIA). Retrieval removes all five wrong answers.
- **GDPR:** memorised; closed-book lists are more complete (Art. 28(3) clauses, SCCs/BCRs) than RAG answers,
  which summarise the retrieved paragraph and once lost the whole answer to the verbatim check (q007).
- **Out of scope:** closed-book answered French CCTV retention and French VAT from memory; the copilot
  declined both.

## Same questions, same grader: free model vs gpt-5-mini

The 14 dev questions graded blind earlier for the judge validation (answers by `ministral-8b-2512`,
pipeline v2):

| | Correct | Partially correct | Incorrect |
|---|---:|---:|---:|
| ministral-8b (v2) | 8 | 6 | 0 |
| **gpt-5-mini (v3, live)** | **11** | 3 | 0 |

gpt-5-mini fixes q009, q024 (all four application dates) and q027 (the 15/10-day deadlines); q010, q013 and
q028 stay partial for the same reasons (incomplete lists, no Art. 46 instruments, no bias examination).
Caveats: 14 questions; the pipeline also changed (v2 → v3) between the two runs.

## What the errors have in common

- **Incomplete enumerations** are the main remaining weakness (q010, q018, q028, q006, q021): long articles
  listing many items are summarised to the first few. The sibling-paragraph retrieval helps when the items
  sit in other paragraphs, not when one long paragraph is cut short by the answer.
- **One answer hidden by the verifier** (q007): the model quoted whole paragraphs of Art. 6 but dropped a few
  words, so every citation failed and the user saw no answer. Salvaging the sentences of a long quote that
  do match would turn this into a verified answer without weakening the check.
- **Cosmetic:** internal source labels ("S11") in the text (q008); q034's good correction is labelled
  "refused"; one prompt rule echoed into an answer (q034).

## Whole-article context (pipeline v4): before and after on the same day

**Date:** 2026-11-13. **Question:** does giving the model the two best-ranked articles whole fix the incomplete
enumerations above, and does it break anything that worked?

**Method.** 25 of the 27 answerable questions (the 7 graded partially correct and 18 of the 20 graded correct;
the per-client limit is 25 questions a day) were asked through the public API twice on the same day: first on
the paragraph-context pipeline (commit `7216ee1`), then on the whole-article pipeline (commit `a2c1641`). Same
model (`gpt-5-mini`), same questions, same retriever. Both runs were graded on the scale above by one model
(Claude Fable 5.2) reading the two answers side by side against the article text. Labels:
`gpt5mini_live_v3_subset.claude-fable-5-2.jsonl` and `gpt5mini_live_v4_subset.claude-fable-5-2.jsonl`.

| 25 questions | Correct | Partially correct | Incorrect | No answer |
|---|---:|---:|---:|---:|
| Paragraph context (v3) | 18 | 7 | 0 | 0 |
| Whole-article context (v4) | **22** | 2 | 0 | 1 |

| The 7 previously partial answers | Before | After |
|---|---|---|
| q006 DPIA: Art. 35(3) cases | missing | **listed** |
| q010 processor contract: 28(3)(f)-(h) | missing | **all of (a)-(h)** |
| q013 transfers: Art. 46(2) instruments | missing | **all six** |
| q021 high-risk: Art. 6(3) conditions | missing | **all four, plus the profiling rule** |
| q016 consent: freely given, 7(4) | present, mixed with AI Act testing consent | AI Act noise gone, 7(4) now missing |
| q018 prohibited practices | (a)-(c) of eight | fallback model answered: (a), (b), (h) |
| q028 training data: Art. 10(2) | missing | **no answer** (error shown) |

- **The 18 correct answers all stayed correct**, and nine of them gained a provision the earlier answer
  lacked (for example the Art. 17(3) exceptions, the Art. 22(3) safeguards, the two-day reporting case of
  Art. 73(3)).
- **Cost.** Sources per answer 11.0 to 18.7; tokens per question 2,570 to 3,720 (+45%); model latency 6.9 s to
  8.1 s.
- **Two new failures, one cause.** With more context, `gpt-5-mini` twice ran out of its 2,500-token output
  budget: once it returned nothing, so the free fallback model answered (q018, 5 quotations rejected), and once
  it was cut off mid-JSON and the user was shown a parsing error (q028). The budget is now 6,000 tokens and a
  truncated completion is handed to the fallback model like an empty one. **That fix has not been
  re-benchmarked**: the table above describes commit `a2c1641`, before it.
- **Still open:** q016 shows that a complete article in context does not guarantee a complete answer.

**Caveats.** 25 questions; one grader, a model, who knew which answer came from which pipeline; the baseline
labels above came from a different model, which is why the baseline was re-run and re-graded instead of
reused. The raw responses are not committed (like every other run).
