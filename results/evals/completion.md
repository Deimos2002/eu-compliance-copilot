# Answer completion: Azure regression check, 30 December 2026

The public API returned a verified answer with a supported AI review for **2 of 9** answerable
questions on `265f570`, **7 of 9** on `7d44308` and **7 of 9** on `a25f951`. Only the latter two
versions report coverage. On `a25f951` all seven were marked complete. Two were withheld.
This misses the proposed 95% target. The status measures automated checks; it cannot establish legal accuracy.

| Question ID | 265f570 | 7d44308 | a25f951 | a25f951 seconds |
|---|---|---|---|---:|
| q009 automated decisions | withheld | verified | verified | 3.02 |
| q010 processor contract (FR) | withheld | verified | verified | 5.81 |
| q027 serious incidents | withheld | verified | verified | 5.52 |
| effects-fr | partial | verified | verified | 2.88 |
| terms-en | withheld | verified | verified | 5.42 |
| death-fr | withheld | withheld | withheld | 13.36 |
| bot | withheld | withheld | verified | 3.48 |
| breach | verified | verified, missed risk exception | verified | 1.97 |
| risk (FR hiring) | verified | verified after repair | withheld | 26.66 |

The first rollout omitted the unlikely-risk exception in two GDPR Article 33 answers, including the
false-premise control. The next revision added that check and both answers stated the exception.
On the false-premise control (`premise`), the baseline withheld the answer and `a25f951` corrected the
30-day premise. All versions declined `scope`, a question about French domestic law. Neither control
is in the nine-question denominator. The 31 displayed citations across the nine questions on `a25f951`
matched the local EUR-Lex corpus. A match checks text, not the interpretation of a passage.

## What the sample misses

The three original failures and two translated variants were used for development. Eight of the nine
answerable cases on `a25f951` used bilingual first drafts bound to specific provision text, including
all seven completed cases. Changes in that text disable the shortcut. Each draft still goes through
quotation, scope, date and AI review. Only five of the 194 offline rows match these draft topics.

Three additional questions outside those drafts on `a25f951` yielded **zero complete answers**.
`withdraw` was withheld; `literacy` could not finish review. `portable` was partial and left unclear
that consent and contract are alternatives and the data must have been provided by the person.
The follow-up patch flags that answer on replay and puts the relevant paragraphs first when review
fails. It also prioritises Article 73(4) for a death and Annex III with Article 6(2)–(4) for hiring.
There is no claim of improved live completion from that patch.

## Time and usage

For the nine cases, median / nearest-rank p95 wall time was 11.17 / 16.95 seconds on `265f570`,
6.36 / 33.84 on `7d44308`, and 5.42 / 26.66 on `a25f951`. The last median meets the proposed
8-second target; p95 (the maximum in this sample) exceeds 15 seconds. Four baseline responses
had cached generation. The sample is too small and cache conditions too different to infer a speedup.

Recorded input / output tokens for the nine: 57,908 / 15,267, then 86,775 / 17,352, then
23,959 / 10,662. This includes generation, review and correction, including cached counts, and
excludes helper calls. To estimate uncached cost at input and output prices per million tokens,
multiply the last pair by the respective rates and divide the sum by one million. For example, at
illustrative rates of $0.25 and $2.00 the last pair costs about $0.027 across nine requests.
These are not Azure billing records. The shared daily cap is 300,000 tokens.

## Five follow-up cases, 31 December 2026

The same five cases went to Azure on two more revisions. A complete answer here means the automated
review accepted it and marked its coverage complete. Each row represents one request per revision.

| Case | `f51f184` | Seconds | `52d990e` | Seconds |
|---|---|---:|---|---:|
| Withdrawal (FR) | complete | 7.02 | complete | 6.10 |
| Portability | complete after repair | 17.63 | complete | 10.48 |
| Literacy | complete after repair | 10.66 | withheld | 11.55 |
| Hiring (FR) | withheld | 15.82 | complete, wording defect | 10.57 |
| Fatal incident (FR) | withheld | 20.23 | complete | 6.66 |

Median / maximum time was 15.82 / 20.23 seconds, then 10.48 / 11.55 seconds. Both versions recorded
helper usage, with no reported cache hits. Input / output tokens totalled 29,145 / 9,506 and
24,519 / 5,329. The provider, request order and retrieval choices can affect these timings and counts.
The cases informed development. They cannot estimate performance across all questions.

On `52d990e` all 19 citation cards matched retrieved passages. The French hiring answer also put
a paraphrase of Annex III in quotation marks in its prose and presented lack of material influence
as a separate condition. Article 6(3) gives this as an example. Counting successful citation cards
alone missed both defects. The literacy review returned eight source groups for eleven lines.
The API withheld the answer because it could not establish which claims those groups supported.

Of four additional questions (`cv-fr`, `rank-en`, `fatal-en`, `rectify-fr`), only `rank-en` was
marked complete on `52d990e`. In the English incident response the reviewer returned four groups
for one line. The next revision numbers each line for the reviewer and checks double-quoted prose
against the cited passages. Reproduce the five paired cases with
`python eval/completion.py follow-up risk death-fr literacy withdraw portable`.

## Reproduction

Use the same deployed revision, Azure GPT-5 mini, GDPR `32016R0679` and AI Act `02024R1689-20260727`.
After ingestion, run the following batches at least one minute apart, within the public request budget.
Each run saves responses in `.cache/<run>` and checks the quoted text and source mappings.

```sh
python eval/completion.py run effects-fr terms-en death-fr bot scope
python eval/completion.py run risk premise breach q009 q027
python eval/completion.py run q010
python eval/completion.py extra withdraw portable literacy
```

Separately, `python -m copilot.evals.gate` passed on both datasets. `python eval/profile_prompts.py`
and `python eval/profile_prompts.py . eval/claimrag_gdpr.jsonl` measured the ordinary generation path
without live article picks, guides, review or repair: 272,884 + 582,328 message tokens. The 194 rows
contain 192 distinct question strings (179 answerable rows, 11 false premises, 4 unanswerable).
This offline run measures retrieval and prompt size only.
