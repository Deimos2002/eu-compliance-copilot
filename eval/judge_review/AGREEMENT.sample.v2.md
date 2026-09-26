# Judge validation: Claude Opus 5.5 (second LLM, not human) vs LLM judge

Judge: openai/gpt-oss-120b (v2-structured). Labeller: Claude Opus 5.5 (second LLM, not human), blind (judge verdict and run hidden). Sample: 30 judged answers, stratified by the judge's verdict (~equal thirds), so the numbers describe agreement per verdict class, not the population mix.

| Metric | Value |
|---|---:|
| Items labelled | 30 / 30 |
| Exact agreement (3 classes) | 0.5 |
| Cohen's kappa (3 classes) | 0.259 |
| Agreement on "incorrect" vs not | 0.7 |
| Cohen's kappa, "incorrect" vs not | 0.286 |

Rows: judge verdict. Columns: human label.

| judge \ human | correct | partially_correct | incorrect |
|---|---:|---:|---:|
| correct | 5 | 2 | 0 |
| partially_correct | 4 | 7 | 0 |
| incorrect | 1 | 8 | 3 |

## Disagreements

- `cr005` (closed_book): judge **incorrect**, human **partially_correct**. Judge: The candidate’s answer adds objectives not found in Article 1, contradicting the provision; it fails to state the two specific objectives set out in the article. Reviewer note: Art. 1 core right but adds claims not in Art. 1 and mislabelled recitals
- `cr041` (closed_book): judge **partially_correct**, human **correct**. Judge: The candidate correctly answers the question that the premise is false, but makes an inaccurate statement about the content of Article 8. Reviewer note: rejects the false premise; electronic form allowed (Art. 28(9))
- `q028` (rag): judge **incorrect**, human **partially_correct**. Judge: The candidate mentions only a subset of the quality criteria and governance aspects, leaving out many mandatory elements from the provision. Reviewer note: 10(3) criteria right but drops 'as far as possible'; governance list incomplete
- `cr101` (rag): judge **incorrect**, human **partially_correct**. Judge: The answer misstates the legal basis and omits the direct link in Article 39 between the DPO’s monitoring duty and the safeguards required by Article 46. Reviewer note: vague; cites Art. 37/38 instead of 39(1)(b)
- `q009` (closed_book): judge **partially_correct**, human **correct**. Judge: The answer correctly states the general right, but omits one of the three statutory exceptions. Reviewer note: right not to be subject + exceptions + human intervention
- `cr098` (rag): judge **partially_correct**, human **correct**. Judge: The candidate correctly links the DPO's monitoring role to safeguards for third‑country transfers, and makes no false statements. It omits the explicit risk‑assessment duty under Article 39(2). Reviewer note: 39(1)(b) monitoring linked to Art. 46 safeguards; consistent with reference
- `cr038` (rag): judge **correct**, human **partially_correct**. Judge: The candidate correctly states that Union law provides a uniform basis while Member State law allows adaptations, reflecting Article 49(4)'s rule that public interest may be recognised in either Union or Member State law. Reviewer note: generic; misses 49(4): public interest recognised in Union or controller's Member State law
- `cr008` (closed_book): judge **correct**, human **partially_correct**. Judge: The candidate correctly states that Article 1 establishes the principle that free movement of personal data must not be restricted for reasons related to protecting natural persons, reflecting the balance described in the provision. Reviewer note: misses the Art. 1(3) rule (no restriction for protection reasons); adds unsupported claims
- `q028` (closed_book): judge **incorrect**, human **partially_correct**. Judge: The answer omits the detailed criteria required by Article 10 and adds unrelated provisions, so it is incorrect and incomplete. Reviewer note: quality/bias right; wrong claims (Art. 13 = health, Art. 56 = biometrics)
- `q010` (rag): judge **incorrect**, human **partially_correct**. Judge: The candidate’s answer omits the core contractual obligations set out in Article 28 and adds an unsupported claim about risk assessment. Reviewer note: only 28(3) first sentence; misses the (a)-(h) clauses
- `q027` (closed_book): judge **incorrect**, human **partially_correct**. Judge: The candidate’s core timing is inaccurate and omits the specific faster reporting deadlines and conditions required by the AI Act. Reviewer note: 15 days right; misses 2-day/10-day cases, invents 60-month log rule
- `cr095` (rag): judge **partially_correct**, human **correct**. Judge: The candidate correctly links DPO monitoring to codes of conduct, but adds unsupported details and omits the risk‑assessment requirement. Reviewer note: consistent: DPO monitoring + code monitoring bodies; no contradiction
- `q027` (rag): judge **incorrect**, human **partially_correct**. Judge: The answer misstates the timing requirement and omits the detailed deadlines and exceptions set out in Article 73. Reviewer note: 'immediately' but omits the 15/10/2-day deadlines; 'upon occurrence' imprecise
- `q010` (closed_book): judge **incorrect**, human **partially_correct**. Judge: The answer misstates the legal basis and omits several mandatory clauses required by article 28, while adding unrelated elements. Reviewer note: key clauses partly there; 'Art. 45 = security' wrong, adds retention/operations items from other articles
- `cr114` (rag): judge **incorrect**, human **correct**. Judge: The candidate misidentifies the legal basis for safeguards and mixes article references, and omits the specific monitoring functions required by Article 41. Reviewer note: Art. 46(2)(e) codes + Art. 41(4) actions; matches
