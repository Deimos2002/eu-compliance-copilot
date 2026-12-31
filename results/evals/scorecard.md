# Bilingual answer scorecard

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
