# Evaluation question sets — data card

| Set | File | Size | Language | Coverage | Gold label | Provenance | Licence |
|---|---|---:|---|---|---|---|---|
| `draft` | `questions.draft.jsonl` | 36 (30 answerable, 3 unanswerable, 3 false-premise) | FR + EN | 20 GDPR + 15 AI Act articles | Article(s) answering the question, written by us; machine-checked against official article titles | Drafted for this project; **not yet legally reviewed** | MIT (this repo) |
| `claimrag` | `claimrag_gdpr.jsonl` | 146 (138 answerable, 8 false-premise) | EN | **12 GDPR articles only**; ~58% on Art. 39, 49, 40 | The article of the passage each question was written from, derived by exact title + verbatim text match against EUR-Lex | ClaimRAG-LAW GDPR-RAG subset, expert-validated (answer correctness labelled Correct / Partially correct) | CC BY 4.0, research use |

## Import of ClaimRAG-LAW

- Source: [SNTSVV/ClaimRAG-LAW](https://huggingface.co/datasets/SNTSVV/ClaimRAG-LAW), file `GDPR-RAG-LAW.json` (149 items, 39 distinct passages). Das et al., *Fine-grained Claim-level RAG Benchmark for Law*, [arXiv:2605.21071](https://arxiv.org/abs/2605.21071). Licensed CC BY 4.0; attribution kept in every row (`source` field).
- Re-create: download the file to `data/external/claimrag/`, then `python -m copilot.evals.import_claimrag`. The raw download is not committed.
- Mapping rule: passage headings give the title (and sometimes "Article N"); the gold article is kept only if the title matches the official EUR-Lex title **and** the passage text appears verbatim in that article.
- Excluded (3): 1 question that only makes sense next to its passage ("According to this provision…"); 2 passages that didn't match unambiguously.

## Known limitations

- **Gold = source passage, not best answer.** Some ClaimRAG questions are better answered by another article (e.g. `cr022` asks for the codes-of-conduct article; gold is Art. 28, but Art. 40 is titled "Codes of conduct"). Retrieval scores on this set are therefore a **lower bound** on finding relevant law.
- **Narrow and skewed coverage** (12 articles). It complements, not replaces, the broad `draft` set.
- **English only.** French coverage comes from the `draft` set.
- Recitals that explain the gold article are not yet credited by the metrics.
- `draft` gold labels have not been reviewed by a lawyer.

## Splits

Stable dev/test split by SHA-1 of the question id (`copilot/evals/dataset.py`). Iterate on dev; score test once per pipeline version.
