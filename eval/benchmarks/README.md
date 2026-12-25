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

## After the output-budget fix (commit `ee3eb4d`)

**Date:** 2026-11-13, the same day. The same 25 questions were asked a third time on the version with the
6,000-token answer budget and the truncation fallback. Same model and grader. Labels:
`gpt5mini_live_v4_budget6000_subset.claude-fable-5-2.jsonl`.

| 25 questions | Correct | Partially correct | Incorrect | No answer | Tokens per question | Model latency |
|---|---:|---:|---:|---:|---:|---:|
| Paragraph context (v3, `7216ee1`) | 18 | 7 | 0 | 0 | 2,570 | 6.9 s |
| Whole articles, 2,500-token budget (`a2c1641`) | 22 | 2 | 0 | 1 | 3,720 | 8.1 s |
| Whole articles, 6,000-token budget (`ee3eb4d`) | **23** | 2 | 0 | **0** | 4,010 | 10.5 s |

- **Both budget failures are gone.** q018 now lists all eight prohibited practices and q028 lists the Art. 10(2)
  practices including the bias examination; all 25 answers came from `gpt-5-mini`, none from the fallback
  model. q018 used 3,364 output tokens, more than the old 2,500 budget, which confirms the cause.
- **Six of the seven partial answers are now complete.** q016 (consent) is still partial: it omits "freely
  given" and Art. 7(4) and mixes in the AI Act's consent for real-world testing.
- **One answer that had been correct is now partial.** q024 (application dates) gave 2 August 2026 and only
  alluded to the other dates, which both earlier runs had listed. The article was in context each time, so
  this is the model summarising, not retrieval. With one run per version it cannot be told apart from
  run-to-run variation.
- **More quotations, more slips.** Three answers were shown as partially verified because one long quotation
  in each did not match word for word (none in the paragraph-context run).
- **Cost against the start:** +56% tokens per question and 3.6 s more model latency.

The caveats above apply unchanged, and this third grading was done knowing the earlier grades.

## Plain-language rewrite (opt-in, `COPILOT_PLAIN_LANGUAGE=1`): measured, not enabled

**Dates:** 2026-11-17 to 2026-11-20. **Question:** does a second call that rewrites the verified answer in plain
words keep answers correct? The rewrite never sees the verified quotations or legal references (placeholders),
and deterministic checks reject a rewrite that drops, duplicates or invents a quotation, reference or figure;
the original answer is shown then.

**Method.** The same 25 questions as above, asked through the API: once on production (`main`, flag off) and
twice on a separate test app (`copilot-api-test`, deleted afterwards) running the branch with the flag on: first
build `3d03db6`, then `e6c9f83` after fixing a pattern bug (the reference pattern matched the start of
"artificial", turning parts of ordinary words into placeholders) and adding two prompt rules. Same model
(`gpt-5-mini`), every answer from it (no fallback). Graded by Claude Opus 5.5 on the scale above, not blind.
Labels: `gpt5mini_live_v4_prod_20261117_subset`, `gpt5mini_live_plain_v1_subset`, `gpt5mini_live_plain_v2_subset`
(`.claude-opus-5-5.jsonl`).

| 25 questions | Correct | Partially correct | Incorrect | Rewrite shown | Tokens per question | Model latency p50 |
|---|---:|---:|---:|---:|---:|---:|
| Production, flag off | 23 | 2 | 0 | n/a | 3,955 | 4.6 s |
| Rewrite, `3d03db6` | 23 | 2 | 0 | 20 of 25 | 4,544 | 5.9 s |
| Rewrite, `e6c9f83` | 21 | 3 | **1** | 20 of 25 | 4,500 | 7.4 s |

- **The rewrite produced an incorrect answer** (q027, serious-incident reporting). Every verified quotation was
  intact, but the plain sentences placed around them were wrong: "report as soon as you know it", and the
  two-day deadline introduced as "the report must include the information listed". The checks protect what is
  quoted, not what the model writes around a quotation. A second answer (q011) opened with a misleading
  "No" / "Usually no" in both runs.
- **Some answers did get easier to read** (q013, q019, q023, q024, q025, q029: lists, short sentences, no
  legal register), others were left unchanged or got clumsier (quotes strung together, comments about the
  rewriting itself in q002 and q029).
- **Fallbacks worked:** 5 of 25 rewrites were rejected (4 placeholder mismatches, 1 too long) and the verified
  original was shown.
- **Cost:** about 575 tokens and 2 s per rewrite (+14% tokens per question); the median model latency difference
  between runs mixes the rewrite with run-to-run variation.
- Run-to-run variation is large: the first answer is generated again on every run, so q008 and q028 changed
  between runs for reasons unrelated to the rewrite.

**Decision:** the rewrite stays off. Generated guard replies (`COPILOT_PLAIN_REPLIES=1`) are a separate flag:
on 5 live guard cases (two prompt injections, one with a forged closing tag and a "SYSTEM:" line, off-topic, and
noise, in French and English) every reply was generated, in the user's language, followed none of the injected
instructions and cited no law.

## Concise answers (pipeline v5)

**Dates:** 2026-11-23 to 2026-11-24. **Question:** can answers get much shorter without becoming less correct?
Answers were long because every statement repeated its quotation inline, while the web page already shows each
verified quotation in a card under the answer, and because short follow-ups ("are there exceptions?") were
widened to several topics. Pipeline v5: a direct answer first, one short line per item with the provision in
brackets, quotations only in the cards (still verified word for word), nothing the question did not ask, and
one-topic follow-ups.

**Method.** The same 25 questions on a separate test app (deleted afterwards), graded on answer text plus
cited quotations, as a user sees them, by Claude Opus 5.5, not blind. Baseline: production, 2026-11-17.
Labels: `gpt5mini_live_concise_v1_subset`, `gpt5mini_live_concise_v2_subset` (`.claude-opus-5-5.jsonl`).

| 25 questions | Correct | Partially correct | Incorrect | Words per answer (median) | Tokens per question | Model latency p50 |
|---|---:|---:|---:|---:|---:|---:|
| Production (v4) | 23 | 2 | 0 | 209 | 3,955 | 4.6 s |
| Concise, first prompt (`1bf04e7`) | 19 | 6 | 0 | 65 | 3,740 | 3.6 s |
| Concise, every item named (`bc894ce`) | **22** | 3 | **0** | 69 | 3,820 | 4.4 s |

- The first prompt traded completeness for length: four answers pointed to an article ("the items listed in
  Art. 28(3)") instead of naming the items. One added rule (name every item in a few words, never answer with a
  pointer) restored them.
- Still partial: q011 opens with "Usually no"; q013 names Articles 46 and 49 without listing the safeguards;
  q021 does not list the Art. 6(3) conditions. q016 (consent), partial in every earlier run, is now correct.
- The follow-up that prompted the change ("Are there exceptions?" after an Art. 22 answer) went from about 450
  words over Art. 22, Art. 14 and Recital 71 to 86 words on Art. 22 only.

## Fines retrieval and answers without article numbers (pipeline v6)

**Date:** 2026-11-24. **Trigger:** "What are the penalties?" after a breach-notification answer was answered with
the €20M / 4% tier, shown as verified. The right tier is Art. 83(4): up to €10M / 2%, because 83(4)(a) covers
"Articles 8, 11, 25 to 39". Fines provisions name the infringed articles by range, so "33" never matches them by
words or embeddings. The quotations were genuine but came from the wrong paragraph, which the verifier cannot catch.

**Change.** (1) A question about fines, penalties or sanctions gets the fines articles whole, deterministically
(GDPR 83-84, AI Act 99-101), plus a prompt rule to pick the paragraph whose range covers the article asked about.
(2) Article references no longer appear in the answer text: the cited provisions are shown with each quotation.
Asking the model to omit them made it point to "the items below" instead of naming them, so the model keeps
writing references in brackets and the code removes them.

| 25 questions | Correct | Partially correct | Incorrect | Words (median) | Tokens per question |
|---|---:|---:|---:|---:|---:|
| v5 (production before this change) | 22 | 3 | 0 | 69 | 3,820 |
| v6, model asked to omit numbers (`d9e5e49`) | 19 | 5 | **1** | 76 | 3,955 |
| v6, references stripped in code (`4598d23`) | **24** | 1 | **0** | 95 | 4,020 |

**Penalty cases** (not in the 25; tier known): Art. 33 follow-up → 83(4); no DPO appointed → 83(4); right of
access (FR) → 83(5); chatbot not disclosing AI → AI Act 99(4); general-purpose AI provider (FR) → 101.
v6 final: **5 of 5 correct tiers**. (The first v6 run hit the test app's own daily token cap during these cases;
they were re-run.)

Labels: `gpt5mini_live_v6_nonumbers_subset`, `gpt5mini_live_v6_subset` (`.claude-opus-5-5.jsonl`). Still partial:
q011 ("Usually no"). Cosmetic: q018 kept a stray closing parenthesis after some removed references.

## Article picker and stricter rules (pipeline v8)

**Date:** 2026-12-25. **Question:** most imperfect answers left out a condition, an exception or a whole article. Can
the pipeline fix that without a larger model?

**Changes.** (1) The helper model reads the titles of the articles a wide search finds and picks up to four to read
whole. (2) Stricter rules: exceptions stay in the same line as their rule, each duty stays with its bearer, a
described case is decided first. (3) `low` instead of `minimal` reasoning effort for answers. (4) Each AI Act source
shows from when it applies. (5) To pay for this, rules on breaches, dates and own situations are sent only with the
questions they are about, and quotations are 8 to 25 words.

**Method.** Production settings, run locally against the Azure deployment. The change was developed on the 65
development questions, then both versions were scored on the 129 test questions (v8 a second time after a fix, see
below). Grader: `gpt-5-mini` at medium effort, which sees the full text of the expected articles and Art. 111 and
113, and not the version. Labels: `gpt5mini_v7_all`, `gpt5mini_v8_all`
(`.gpt-5-mini.jsonl`); notes are left out for the test split so that it stays unread.

| | Correct | Partially correct | Incorrect | Refused |
|---|---:|---:|---:|---:|
| Test, v7 | 86 of 129 (67%, 95% interval 58-74) | 41 | 1 | 1 |
| Test, v8 | **98 of 129 (76%, 68-83)** | 31 | **0** | 0 |
| Development, v7 | 44 of 65 (68%) | 19 | 0 | 2 |
| Development, v8 | **51 of 65 (78%)** | 14 | 0 | 0 |

- **Test split:** 27 gained, 15 lost (sign test p = 0.09). The gain is on the ClaimRAG questions (69 to 82 of 102);
  the draft questions do not move (17 and 16 of 27).
- **Fix after deployment:** in a check outside the benchmark, the first v8 told a bank that scores loan applicants
  that it needs no fundamental rights impact assessment. Art. 27 names that case only as "point 5(b)" of Annex III, whose text was not
  among the sources. The two are now always sent together. No development question covers this. The fix was kept for
  its own sake and the affected answers were graded again: test 100 to 98, development 53 to 51. The table shows the
  version that is live.
- **Cost:** 4,776 to 6,446 tokens per question over all model calls; median answer latency 7.8 to 9.3 s.
- **Tried and left out:** a second call that checks the draft against the articles it cites. 55 instead of 53 of 65
  before that fix (6 gained, 4 lost) for 50% more tokens and twice the latency.
- **After the development run, before the test run:** the date check stopped flagging correct dates of other
  provisions (Art. 73) and of the sentence after an entry-into-force date.
- **Limits:** one run per version; the grader and the answers share a model. On the 65 development answers of v7, a
  larger model (GPT-5.4) agreed with this grader on "correct or not" for 46 and was stricter overall (39 correct
  instead of 44), so the levels are uncertain and the comparison is the useful part.
