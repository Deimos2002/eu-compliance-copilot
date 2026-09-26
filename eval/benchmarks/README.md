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
