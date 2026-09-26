# Judge validation

How far can the LLM judge (Groq `openai/gpt-oss-120b`) be trusted to grade answers as
correct / partially correct / incorrect? All labels here come from **a second LLM (Claude Opus 5.5),
not a human**. They measure agreement between two model families, not correctness. `labels.jsonl` is
reserved for human labels (`python -m copilot.evals.review serve`).

## Protocol

1. `sample.jsonl`: 30 judged answers from the four dev runs, stratified by the judge's verdict. Labelled
   blind (judge verdict, run and mode hidden, opaque item ids) → `labels.claude-opus-5-5.jsonl`.
2. The disagreements suggested the judge was too harsh, so a structured judge **v2** was written
   (core answer right/wrong, side errors, missing key elements → verdict by fixed rule; citations of
   other articles no longer penalised).
3. `holdout.jsonl`: 30 *different* answers, labelled blind and **committed before v2 was run**
   (commit `954b2c9`) → `holdout_labels.claude-opus-5-5.jsonl`.
4. Both samples re-graded with v2 (`*.judge_v2.jsonl`); 3 holdout items failed on the Groq daily
   quota and are excluded from both v1 and v2 so the comparison uses the same 27 items.

## Result

| Set | Judge | n | Exact agreement | Cohen's κ | "Incorrect" vs not | κ (binary) |
|---|---|---:|---:|---:|---:|---:|
| Design sample | v1 | 30 | 0.60 | 0.40 | 0.77 | 0.36 |
| Design sample | v2 | 30 | 0.50 | 0.26 | 0.70 | 0.29 |
| **Holdout** | v1 | 27 | 0.56 | 0.36 | 0.74 | 0.40 |
| **Holdout** | v2 | 27 | 0.52 | 0.31 | 0.70 | 0.36 |

**v2 did not improve agreement, not even on the sample it was designed from, so it was reverted; v1
stays the judge.** With n ≈ 27 the differences are within noise; the finding is "no improvement".

What the confusion matrices show (`AGREEMENT.*.md`):

- The judges almost never call an answer *correct* when the second labeller calls it *incorrect*
  (0 cases in 57). Gross errors are caught.
- The disagreement is the **partial vs incorrect boundary**: the judge (v1 and v2) calls many answers
  *incorrect* that have a right core but a wrong or invented detail. v2's "core answer wrong" step was
  just as quick to fire.
- Agreement between two strong models is only fair to moderate (κ 0.3–0.4) on this 3-class scale, so
  **absolute correctness rates should be read with care**; comparisons between systems graded by the
  same judge are more robust than the absolute numbers.

## v1.1: dropping the forced-"incorrect" rule (adopted)

v1 turned the verdict into "incorrect" whenever the judge named a contradicted claim, even if the
judge itself had said "partially correct" (12 of the 34 "incorrect" verdicts in the four dev runs).
Removing that rule, and changing nothing else:

| Set | Judge | n | Exact agreement | Cohen's κ | "Incorrect" vs not | κ (binary) |
|---|---|---:|---:|---:|---:|---:|
| Design sample | v1.1 | 30 | 0.67 | 0.45 | 0.83 | 0.36 |
| **Holdout** | v1.1 | 27 | 0.63 | 0.45 | 0.82 | 0.52 |

Better than v1 on both samples, so v1.1 is now the judge. The four runs were re-graded from the
response cache (no new API calls, no re-drawn verdicts): all 12 overridden verdicts became "partially
correct" and no "correct" changed. Caveats: only 4 (design) and 2 (holdout) sampled items change, so
this is suggestive, not conclusive; and this is the second decision informed by the same holdout, so
it is no longer a clean pre-registered test.

Next step that would actually settle it: a human (ideally legal) label for the same items, and/or a
2-class scale ("contains a material error" yes/no), where agreement is higher.
