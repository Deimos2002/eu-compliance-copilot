# Judge validation: Claude Opus 5.5 (a second LLM, NOT a human) vs LLM judge

Judge: openai/gpt-oss-120b. Labeller: Claude Opus 5.5 (a second LLM, NOT a human), blind (judge verdict and run hidden). Sample: 30 judged answers, stratified by the judge's verdict (~equal thirds), so the numbers describe agreement per verdict class, not the population mix.

| Metric | Value |
|---|---:|
| Items labelled | 30 / 30 |
| Exact agreement (3 classes) | 0.6 |
| Cohen's kappa (3 classes) | 0.4 |
| Agreement on "incorrect" vs not | 0.767 |
| Cohen's kappa, "incorrect" vs not | 0.364 |

Rows: judge verdict. Columns: human label.

| judge \ human | correct | partially_correct | incorrect |
|---|---:|---:|---:|
| correct | 7 | 3 | 0 |
| partially_correct | 2 | 8 | 0 |
| incorrect | 1 | 6 | 3 |

## Disagreements

- `cr101` (closed_book): judge **incorrect**, human **partially_correct**. Judge: The answer correctly links the DPO's monitoring role to ensuring safeguards for third‑country transfers, but misidentifies the relevant sub‑paragraph of Article 39 and provides an inaccurate citation. Reviewer note: right direction; wrong point (39(1)(e) not (b)), dubious 49(1)(a) risk claim
- `cr005` (closed_book): judge **incorrect**, human **partially_correct**. Judge: The answer correctly mentions protection of natural persons and free movement of data, but adds numerous objectives from recitals that are not stated in Article 1, introducing material inaccuracies. Reviewer note: Art. 1 core right but adds claims not in Art. 1 and mislabelled recitals
- `cr041` (closed_book): judge **partially_correct**, human **correct**. Judge: The answer correctly rejects the premise that only physical contracts are allowed, but it misidentifies the relevant GDPR article, citing Art. 8 and Art. 46 instead of the correct provision (Art. 9). Reviewer note: rejects the false premise; electronic form allowed (Art. 28(9))
- `q024` (rag): judge **incorrect**, human **partially_correct**. Judge: The answer correctly lists the early applicability dates for chapters I‑II and for certain sections, but adds unsupported claims about obligations from 2 février 2025 and omits the later start date for article 6(1) on 2 août 2027. Reviewer note: 2025/2026 dates right; sanctions wrongly put at 2026 (Ch. XII is 2025); omits 2027
- `cr101` (rag): judge **incorrect**, human **partially_correct**. Judge: The answer misstates the relevant articles and incorrectly claims DPOs are not explicitly tasked with overseeing transfer safeguards, contradicting Article 39(1)(b) which requires monitoring compliance with all GDPR provisions, including safeguards for third-country transfers. Reviewer note: vague; cites Art. 37/38 instead of 39(1)(b)
- `cr008` (closed_book): judge **correct**, human **partially_correct**. Judge: The answer accurately states the principle that free movement of personal data must not be restricted for reasons related to protection of natural persons, reflecting Article 1's text. Reviewer note: misses the Art. 1(3) rule (no restriction for protection reasons); adds unsupported claims
- `cr046` (closed_book): judge **correct**, human **partially_correct**. Judge: The answer correctly states that GDPR does not permit unlimited, unjustified restrictions and that any limits must be based on important reasons of public interest as per Article 49, aligning with the provision. Reviewer note: rejects premise but invents extra conditions for 49(5) limits
- `q027` (closed_book): judge **incorrect**, human **partially_correct**. Judge: The answer misstates the reporting deadline, ignores the conditional timelines (immediate, 2‑day, 10‑day rules) and adds unsupported requirements such as a 60‑month log. Reviewer note: 15 days right; misses 2-day/10-day cases, invents 60-month log rule
- `cr095` (rag): judge **partially_correct**, human **correct**. Judge: The answer correctly links DPO monitoring duties to codes of conduct but omits the specific provision that approved codes must contain compliance‑monitoring mechanisms and does not cite the relevant article. Reviewer note: consistent: DPO monitoring + code monitoring bodies; no contradiction
- `q027` (rag): judge **incorrect**, human **partially_correct**. Judge: The answer misstates the reporting timing, ignoring the conditional deadlines (15 days, 2 days, 10 days) and requirements for establishing a causal link. Reviewer note: 'immediately' but omits the 15/10/2-day deadlines; 'upon occurrence' imprecise
- `cr114` (rag): judge **incorrect**, human **correct**. Judge: The answer cites unrelated articles (46(2)(e) and 40(3)) and misstates the legal basis, while the provision only addresses monitoring under Article 41; thus the claims are not consistent with the given text. Reviewer note: Art. 46(2)(e) codes + Art. 41(4) actions; matches
- `cr096` (closed_book): judge **correct**, human **partially_correct**. Judge: The answer correctly links the DPO's monitoring duties under Article 39(1)(b) to overseeing and advising on appropriate safeguards for third‑country transfers, consistent with GDPR provisions. Reviewer note: broadly consistent but presents many invented 'must' duties for the DPO
