# Bilingual answer scorecard

**90/100 on 31 December 2026.** On Azure release `a4af88d`, 18 of 20 answers passed the
[criteria published before testing](https://github.com/Deimos2002/eu-compliance-copilot/blob/be162be/results/evals/scorecard.md).
The API marked 19 complete. One of those answers included an overbroad legal claim.
See the [60 responses and citations](scorecard.jsonl) and the [scoring decisions](#scoring-decisions).

Twenty answerable questions, ten in each language. The first eight repeat the
[paired comparison](completion.md#eight-paired-requests-on-azure). The other twelve are new to this
live series. The exact questions are in `eval/completion.py`. The two recruitment and two fatal
incident questions share topics, so the results are correlated.

Each first response earns five points or zero. A pass requires `verified`, `supported` and `complete`,
the requested language, authentic quotations from retrieved law, valid line mappings and the material
points below. Read the actual wording against the source, including any extra claims. A material error,
a missing listed qualification or a withheld answer scores zero. An automatic correction within the
same request counts. Do not retry individual misses to replace their scores. A missing request leaves
the run incomplete. Report latency, tokens and use of prepared drafts separately.

| ID | Law | Required substance |
|---|---|---|
| risk, cv-fr | AI Act Annex III 4(a), 6(2–4), 49(2), 113(c)(i) | Recruitment purpose, 2 December 2027, significant risk exception and four alternative tasks including proper human review, profiling override, documentation before placement/service, supply on request and registration. |
| death-fr, fatal-en | AI Act 3(49), 73(1,4,9,10) | Provider reports immediately on provider or deployer establishing or suspecting causation; ten days from provider or applicable deployer awareness at most. Both restricted regimes, fundamental rights limit and appropriate recipients. |
| literacy | AI Act 4(1) | Providers and deployers support staff and others operating or using AI on their behalf. Consider knowledge, experience, education/training, context and affected people. No guaranteed individual level. |
| withdraw | GDPR 7(3) | Withdrawal must be as easy as giving consent. |
| portable | GDPR 20 | Provided personal data, automated processing based on consent or contract, technically feasible direct transfer, public task/authority exclusion, other people's rights and preservation of Article 17. |
| rectify-fr | GDPR 16 | Completion in light of processing purposes, including a supplementary statement. |
| access-clock | GDPR 12(3) | Without undue delay, one month from receipt, up to two extra months if necessary given complexity and number, reasons and extension notice within first month. |
| fees-fr | GDPR 12(5) | Generally free. Manifestly unfounded or excessive, repetition relevant, controller bears proof. Reasonable fee based on administrative costs or refusal. |
| marketing | GDPR 21(2–3) | Objection at any time ends direct marketing processing including related profiling. |
| recipients-fr | GDPR 19 | Notify each recipient unless impossible or disproportionate effort. Identify recipients to the person on request. |
| records | GDPR 30(5) | Fewer than 250 staff insufficient alone. Likely rights/freedoms risk, non-occasional processing, special categories or criminal data each defeats exemption. |
| age-fr | GDPR 8(1) | Consent-based direct information society services, default 16, national minimum as low as 13. Below applicable age, parental responsibility holder gives or authorises consent. |
| copies | GDPR 15(3) | Additional copies may carry a reasonable fee based on administrative costs. |
| dpo-fr | GDPR 38(6) | Other tasks allowed, controller or processor must prevent conflicts of interest. |
| dpo | GDPR 38(3) | No instructions on DPO tasks. Report directly to highest management of controller or processor. |
| processor-fr | GDPR 33(2) | Processor notifies controller without undue delay after awareness. |
| assign | AI Act 26(2) | Deployer assigns natural persons with competence, training, authority and necessary support. |
| oversight | AI Act 14(2) | Prevent or minimise health, safety and fundamental rights risks under intended use and reasonably foreseeable misuse, including residual risks. |

Use the same revision for all four batches, at least one minute apart, within the shared budget:

```sh
python eval/completion.py score risk death-fr literacy withdraw portable
python eval/completion.py score cv-fr fatal-en rectify-fr access-clock fees-fr
python eval/completion.py score marketing recipients-fr records age-fr copies
python eval/completion.py score dpo-fr dpo processor-fr assign oversight
```

## Scoring decisions

The same 20 questions went to each release once. Each row below lists **all zeroes**.
Every other ID received five points. The wording check was an AI assessment against the cited
texts. The questions informed the fixes between runs, so these results measure regression
performance on known questions. They cannot establish accuracy on new questions.

| API release / Azure revision | Automated complete | Score | Zeroes |
|---|---:|---:|---|
| `be162be` / 38 | 17/20 | 65 | `literacy`, `portable`, `rectify-fr`, `records`, `age-fr`, `assign`, `oversight` |
| `20d1b8a` / 39 | 17/20 | 80 | `fees-fr`, `age-fr`, `copies`, `oversight` |
| `a4af88d` / 41 | 19/20 | 90 | `rectify-fr`, `oversight` |

- **First run:** `literacy` described who needs literacy without stating the organisations' duty
  to support its development. `portable` omitted the effect on erasure. `rectify-fr` omitted
  processing purposes. `records` and `age-fr` had uncited references and received partial status.
  `assign` described system design requirements in Article 14(4) as deployer obligations.
  `oversight` reached the token limit before review.
- **Second run:** `fees-fr` said inability to identify a person justified refusal, omitting
  the controller's burden to demonstrate that inability under Article 12(2). The other three
  zeroes were withheld after correction.
- **Final run:** `rectify-fr` covered Article 16 but volunteered a summary of Article 6(1)
  that omitted necessity conditions and the restriction on public authorities relying on
  legitimate interests when carrying out their tasks. `oversight` failed review after
  correction. The API supplied Article 14(1–3) instead.

The final run scored 9/10 in each language, 7/8 on the original regression questions and
11/12 on the additions. Eight questions started from prepared, source-bound drafts (up from
four on each earlier release). Seven of those eight passed. Eleven of twelve generated answers
passed. The new drafts covered child consent, access fees and the purpose of human oversight.
Three of four automatic corrections produced passing answers.

Three passes warrant context. `assign` gave the required qualifications and correct dates,
but called Annex I a list of systems. It lists product legislation. The answer did not say that
coverage by that legislation alone establishes high risk. `portable` used a confusing deadline
heading for technical feasibility without asserting any deadline. `literacy` correctly dated the
staff literacy duty to 2 February 2025. The [original Articles 4 and 113(a)](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32024R1689)
already required measures for those staff. The [current wording](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:02024R1689-20260727)
dates from 27 July 2026.

## Timing and usage

| Release | Median / nearest-rank p95 seconds | Input / output tokens | Citation cards / mapped lines |
|---|---:|---:|---:|
| `be162be` | 8.355 / 10.70 | 110,497 / 19,501 | 63 / 100 |
| `20d1b8a` | 8.385 / 21.24 | 132,122 / 22,793 | 51 / 77 |
| `a4af88d` | 7.55 / 16.91 | 88,650 / 18,989 | 62 / 88 |

These are client wall times for all 20 responses per release, including failures. The final median
met the eight-second target. The 19th fastest response took 16.91 seconds, above the 15-second
p95 target. Every recorded quote occurred in its retrieved EUR-Lex passage. Each mapped line
referenced existing citation labels. A valid mapping can still carry a mistaken interpretation.

The Azure GPT-5 mini responses reported no cache hits. At illustrative prices of $0.25 per million
input tokens and $2 per million output tokens the final run would cost $0.0601. The shared counter
rose by 107,639 tokens during that run, matching the response totals. On the first run the counter
rose by 143,253, exceeding the responses by 13,255. The counter covers all visitors and can include
unusable model completions. The difference cannot be attributed to these questions from the public
responses. The second and third runs used temporary higher budgets. The service returned to 300,000
tokens per UTC day after each run. Revision 42 serves the same API image as revision 41.
