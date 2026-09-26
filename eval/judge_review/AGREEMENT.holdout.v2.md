# Judge validation: Claude Opus 5.5 (second LLM, not human) vs LLM judge

Judge: openai/gpt-oss-120b (v2-structured). Labeller: Claude Opus 5.5 (second LLM, not human), blind (judge verdict and run hidden). Sample: 27 judged answers, stratified by the judge's verdict (~equal thirds), so the numbers describe agreement per verdict class, not the population mix.

| Metric | Value |
|---|---:|
| Items labelled | 27 / 27 |
| Exact agreement (3 classes) | 0.519 |
| Cohen's kappa (3 classes) | 0.31 |
| Agreement on "incorrect" vs not | 0.704 |
| Cohen's kappa, "incorrect" vs not | 0.357 |

Rows: judge verdict. Columns: human label.

| judge \ human | correct | partially_correct | incorrect |
|---|---:|---:|---:|
| correct | 6 | 2 | 0 |
| partially_correct | 3 | 4 | 0 |
| incorrect | 2 | 6 | 4 |

## Disagreements

- `cr044` (closed_book): judge **correct**, human **partially_correct**. Judge: The candidate correctly states that such a transfer is not permissible, aligning with Article 49's requirement that transfers not be repetitive and involve only a limited number of data subjects. Reviewer note: right 'no' but misses the 49(1) non-repetitive/limited conditions
- `q023` (closed_book): judge **incorrect**, human **partially_correct**. Judge: The answer cites the wrong articles and omits the specific documentation obligations listed in Article 53. Reviewer note: only technical documentation right; describes high-risk regime, misses 3 of 4 obligations
- `cr105` (rag): judge **partially_correct**, human **correct**. Judge: The answer correctly links DPO tasks to code of conduct development and monitoring, but omits the risk‑based consideration required by Article 39(2).
- `cr037` (rag): judge **incorrect**, human **partially_correct**. Judge: The candidate’s list is incomplete and adds unsupported statements, missing key derogations and exclusions required by Article 49. Reviewer note: 6 of 7 derogations, misses (g) and compelling-interests route
- `q029` (closed_book): judge **incorrect**, human **partially_correct**. Judge: The answer lists unrelated obligations and omits the four specific duties set out in Article 55, making it incorrect. Reviewer note: risk assessment/incident reporting right; misses adversarial testing, cybersecurity; invents high-risk duties
- `cr124` (rag): judge **incorrect**, human **partially_correct**. Judge: The candidate’s description of the approval step is roughly correct, but its monitoring description and omitted procedural steps do not align with the provisions, leading to a wrong core answer. Reviewer note: misses Board/Commission steps for multi-state codes
- `cr131` (rag): judge **partially_correct**, human **correct**. Judge: The candidate correctly states the DPO monitors compliance but does not directly establish safeguards; it omits the risk‑based duty and advisory role required by the provision.
- `cr104` (closed_book): judge **incorrect**, human **partially_correct**. Judge: The answer misapplies other GDPR articles and omits the specific obligations and monitoring mechanism defined in Article 41. Reviewer note: TRA under 49(1)(a), 30(1)(j) wrong; core right
- `cr052` (closed_book): judge **correct**, human **partially_correct**. Judge: The candidate correctly states that such a transfer is not permitted, matching Article 49 requirements.
- `cr093` (rag): judge **incorrect**, human **correct**. Judge: The candidate misrepresents the DPO’s monitoring role and omits the provision that the DPO must monitor compliance with internal policies, including codes of conduct.
- `cr104` (rag): judge **incorrect**, human **correct**. Judge: The candidate’s answer focuses on Art 46 and unrelated obligations, missing the core requirements of Art 41 regarding accredited monitoring bodies and the supervisory authority’s accreditation and oversight role.
- `cr124` (closed_book): judge **incorrect**, human **partially_correct**. Judge: The candidate’s description misstates the legal basis for approval and monitoring, and omits the required supervisory‑authority opinion, multi‑Member State procedure, and registration/publication steps. Reviewer note: many invented requirements; misses Art. 41 monitoring body
- `cr102` (closed_book): judge **partially_correct**, human **correct**. Judge: The answer correctly states the DPO's monitoring role and that they do not approve codes, but it mischaracterises the legal basis of codes of conduct.
