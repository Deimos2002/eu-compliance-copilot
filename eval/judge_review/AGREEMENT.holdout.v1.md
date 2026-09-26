# Judge validation: Claude Opus 5.5 (second LLM, not human) vs LLM judge

Judge: openai/gpt-oss-120b. Labeller: Claude Opus 5.5 (second LLM, not human), blind (judge verdict and run hidden). Sample: 27 judged answers, stratified by the judge's verdict (~equal thirds), so the numbers describe agreement per verdict class, not the population mix.

| Metric | Value |
|---|---:|
| Items labelled | 27 / 27 |
| Exact agreement (3 classes) | 0.556 |
| Cohen's kappa (3 classes) | 0.361 |
| Agreement on "incorrect" vs not | 0.741 |
| Cohen's kappa, "incorrect" vs not | 0.404 |

Rows: judge verdict. Columns: human label.

| judge \ human | correct | partially_correct | incorrect |
|---|---:|---:|---:|
| correct | 9 | 5 | 0 |
| partially_correct | 0 | 2 | 0 |
| incorrect | 2 | 5 | 4 |

## Disagreements

- `cr044` (closed_book): judge **correct**, human **partially_correct**. Judge: The candidate correctly states that such a transfer is not permissible without an adequacy decision or appropriate safeguards and that the controller's belief is irrelevant, aligning with Article 49 provisions. Reviewer note: right 'no' but misses the 49(1) non-repetitive/limited conditions
- `q023` (closed_book): judge **incorrect**, human **partially_correct**. Judge: The answer cites unrelated articles and omits the specific documentation required by Article 53, such as the technical documentation per Annex XI, the information for integrators per Annex XII, the copyright policy, and the public training summary. Reviewer note: only technical documentation right; describes high-risk regime, misses 3 of 4 obligations
- `q029` (closed_book): judge **incorrect**, human **partially_correct**. Judge: The answer lists obligations not specified in Article 55 and omits the required model evaluation, systemic risk assessment, incident reporting, and cybersecurity obligations. Reviewer note: risk assessment/incident reporting right; misses adversarial testing, cybersecurity; invents high-risk duties
- `cr125` (closed_book): judge **correct**, human **partially_correct**. Judge: The answer lists the DPO's required tasks of informing, advising, monitoring compliance, risk assessment, and cooperation with authorities, consistent with Article 39, and appropriately includes oversight of codes of conduct for third‑country transfers.
- `cr110` (closed_book): judge **correct**, human **partially_correct**. Judge: The answer accurately links the DPO's monitoring duties under Article 39(1)(b) to the oversight of compliance with approved codes of conduct and describes appropriate mechanisms, without contradicting the provision. Reviewer note: says certification bodies monitor codes (Art. 41 accredited bodies)
- `cr128` (closed_book): judge **correct**, human **partially_correct**. Judge: The answer correctly describes the DPO's monitoring and advisory duties regarding codes of conduct and safeguards for international transfers, consistent with Article 39, and does not contradict the provision.
- `cr124` (rag): judge **incorrect**, human **partially_correct**. Judge: The answer mentions submission to a supervisory authority and approval, but misstates the monitoring mechanism and adds unsupported details about accredited bodies and supervisory oversight not required by Article 40. Reviewer note: misses Board/Commission steps for multi-state codes
- `cr104` (closed_book): judge **incorrect**, human **partially_correct**. Judge: The answer cites unrelated GDPR articles (46, 49, etc.) and does not reflect the obligations and supervisory monitoring described in Article 41, which concerns accredited bodies and supervisory authority oversight of codes of conduct. Reviewer note: TRA under 49(1)(a), 30(1)(j) wrong; core right
- `cr052` (closed_book): judge **correct**, human **partially_correct**. Judge: The answer correctly states that such a transfer is not permitted, aligning with Article 49(1) requirements that the transfer must not be repetitive, must involve limited data subjects, and must have safeguards.
- `cr093` (rag): judge **incorrect**, human **correct**. Judge: The answer introduces claims about accredited bodies monitoring codes of conduct and references to sections not in the GDPR provision, which are not supported by Article 39.
- `cr104` (rag): judge **incorrect**, human **correct**. Judge: The answer introduces several claims not supported by Article 41, such as authority authorisation of administrative safeguards and data‑subject information obligations, and misstates the supervisory authority's role, thus contradicting the provision.
- `cr124` (closed_book): judge **incorrect**, human **partially_correct**. Judge: The answer captures the need to submit the draft to the competent supervisory authority and mentions monitoring, but it adds inaccurate references (e.g., Art 57, Art 58) and misstates procedural details not required by Article 40. Reviewer note: many invented requirements; misses Art. 41 monitoring body
