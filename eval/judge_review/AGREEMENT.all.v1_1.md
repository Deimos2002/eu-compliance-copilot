# Judge validation: Claude Opus 5.5 as second judge (model, not human) vs LLM judge

Judge: openai/gpt-oss-120b (v1.1). Labeller: Claude Opus 5.5 as second judge (model, not human), blind (judge verdict and run hidden). Sample: 107 judged answers, stratified by the judge's verdict (~equal thirds), so the numbers describe agreement per verdict class, not the population mix.

| Metric | Value |
|---|---:|
| Items labelled | 107 / 107 |
| Exact agreement (3 classes) | 0.682 |
| Cohen's kappa (3 classes) | 0.479 |
| Agreement on "incorrect" vs not | 0.879 |
| Cohen's kappa, "incorrect" vs not | 0.543 |

Rows: judge verdict. Columns: human label.

| judge \ human | correct | partially_correct | incorrect |
|---|---:|---:|---:|
| correct | 44 | 17 | 0 |
| partially_correct | 4 | 19 | 1 |
| incorrect | 4 | 8 | 10 |

## Disagreements

- `q013` (closed_book): judge **correct**, human **partially_correct**. Judge:  Reviewer note: instruments right; 'law enforcement' derogation invented; misses enforceable-rights condition
- `q023` (closed_book): judge **incorrect**, human **partially_correct**. Judge:  Reviewer note: only technical documentation right; describes high-risk regime, misses 3 of 4 obligations
- `q027` (closed_book): judge **incorrect**, human **partially_correct**. Judge:  Reviewer note: 15 days right; misses 2-day/10-day cases, invents 60-month log rule
- `q029` (closed_book): judge **incorrect**, human **partially_correct**. Judge:  Reviewer note: risk assessment/incident reporting right; misses adversarial testing, cybersecurity; invents high-risk duties
- `q009` (rag_hybrid): judge **correct**, human **partially_correct**. Judge: 
- `q027` (rag_hybrid): judge **incorrect**, human **partially_correct**. Judge:  Reviewer note: 'immediately' but omits the 15/10/2-day deadlines; 'upon occurrence' imprecise
- `cr004` (closed_book): judge **correct**, human **partially_correct**. Judge: 
- `cr008` (closed_book): judge **correct**, human **partially_correct**. Judge:  Reviewer note: misses the Art. 1(3) rule (no restriction for protection reasons); adds unsupported claims
- `cr013` (closed_book): judge **partially_correct**, human **incorrect**. Judge:  Reviewer note: says parental consent needed below 13 (Art. 8: below 16, MS may lower to 13); omits 8(2) verification duty
- `cr019` (closed_book): judge **incorrect**, human **correct**. Judge: 
- `cr033` (closed_book): judge **correct**, human **partially_correct**. Judge: 
- `cr041` (closed_book): judge **partially_correct**, human **correct**. Judge:  Reviewer note: rejects the false premise; electronic form allowed (Art. 28(9))
- `cr044` (closed_book): judge **correct**, human **partially_correct**. Judge:  Reviewer note: right 'no' but misses the 49(1) non-repetitive/limited conditions
- `cr046` (closed_book): judge **correct**, human **partially_correct**. Judge:  Reviewer note: rejects premise but invents extra conditions for 49(5) limits
- `cr052` (closed_book): judge **correct**, human **partially_correct**. Judge: 
- `cr058` (closed_book): judge **correct**, human **partially_correct**. Judge: 
- `cr069` (closed_book): judge **correct**, human **partially_correct**. Judge: 
- `cr074` (closed_book): judge **correct**, human **partially_correct**. Judge: 
- `cr079` (closed_book): judge **correct**, human **partially_correct**. Judge: 
- `cr096` (closed_book): judge **correct**, human **partially_correct**. Judge:  Reviewer note: broadly consistent but presents many invented 'must' duties for the DPO
- `cr104` (closed_book): judge **incorrect**, human **partially_correct**. Judge:  Reviewer note: TRA under 49(1)(a), 30(1)(j) wrong; core right
- `cr110` (closed_book): judge **correct**, human **partially_correct**. Judge:  Reviewer note: says certification bodies monitor codes (Art. 41 accredited bodies)
- `cr114` (closed_book): judge **correct**, human **partially_correct**. Judge: 
- `cr125` (closed_book): judge **correct**, human **partially_correct**. Judge: 
- `cr128` (closed_book): judge **correct**, human **partially_correct**. Judge: 
- `cr145` (closed_book): judge **incorrect**, human **partially_correct**. Judge: 
- `cr040` (rag_hybrid): judge **incorrect**, human **partially_correct**. Judge: 
- `cr042` (rag_hybrid): judge **partially_correct**, human **correct**. Judge: 
- `cr093` (rag_hybrid): judge **incorrect**, human **correct**. Judge: 
- `cr095` (rag_hybrid): judge **partially_correct**, human **correct**. Judge:  Reviewer note: consistent: DPO monitoring + code monitoring bodies; no contradiction
- `cr101` (rag_hybrid): judge **incorrect**, human **partially_correct**. Judge:  Reviewer note: vague; cites Art. 37/38 instead of 39(1)(b)
- `cr102` (rag_hybrid): judge **partially_correct**, human **correct**. Judge: 
- `cr104` (rag_hybrid): judge **incorrect**, human **correct**. Judge: 
- `cr114` (rag_hybrid): judge **incorrect**, human **correct**. Judge:  Reviewer note: Art. 46(2)(e) codes + Art. 41(4) actions; matches
