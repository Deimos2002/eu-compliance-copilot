# Evaluation results (generated)

Latest run per configuration. Source: `results/evals/runs/*/summary.json`.

## Retrieval

| dataset | split | retriever | n (with gold) | hit@1 | hit@3 | hit@6 | MRR | run |
|---|---|---|---:|---:|---:|---:|---:|---|
| claimrag | all | bm25 | 146 | 0.34 | 0.50 | 0.62 | 0.43 | 20260924-215141_claimrag_retrieval_bm25_all |
| claimrag | all | bm25_div | 146 | 0.34 | 0.52 | 0.69 | 0.45 | 20260925-013322_claimrag_retrieval_bm25_div_all |
| claimrag | all | hybrid | 146 | 0.35 | 0.52 | 0.62 | 0.44 | 20260924-215519_claimrag_retrieval_hybrid_all |
| claimrag | dev | bm25 | 44 | 0.29 | 0.48 | 0.59 | 0.40 | 20260924-224844_claimrag_retrieval_bm25_dev |
| claimrag | dev | bm25_div | 44 | 0.29 | 0.50 | 0.64 | 0.41 | 20260924-224847_claimrag_retrieval_bm25_div_dev |
| claimrag | dev | hybrid | 44 | 0.41 | 0.50 | 0.59 | 0.46 | 20260924-224846_claimrag_retrieval_hybrid_dev |
| claimrag | dev | hybrid_div | 44 | 0.41 | 0.52 | 0.70 | 0.49 | 20260924-224849_claimrag_retrieval_hybrid_div_dev |
| claimrag | test | hybrid | 102 | 0.32 | 0.53 | 0.63 | 0.43 | 20260924-224953_claimrag_retrieval_hybrid_test |
| claimrag | test | hybrid_div | 102 | 0.32 | 0.60 | 0.73 | 0.46 | 20260924-224956_claimrag_retrieval_hybrid_div_test |
| draft | all | bm25 | 33 | 0.58 | 0.79 | 0.88 | 0.69 | 20260924-212515_retrieval_bm25_all |
| draft | all | bm25_div | 33 | 0.58 | 0.82 | 0.91 | 0.71 | 20260925-013320_draft_retrieval_bm25_div_all |
| draft | all | hybrid | 33 | 0.73 | 0.85 | 0.94 | 0.80 | 20260924-213014_retrieval_hybrid_all |
| draft | all | vector | 33 | 0.70 | 0.85 | 0.94 | 0.79 | 20260924-212608_retrieval_vector_all |
| draft | dev | bm25 | 16 | 0.69 | 0.81 | 0.81 | 0.74 | 20260924-224839_draft_retrieval_bm25_dev |
| draft | dev | bm25_div | 16 | 0.69 | 0.81 | 0.81 | 0.74 | 20260924-224842_draft_retrieval_bm25_div_dev |
| draft | dev | hybrid | 16 | 0.75 | 0.81 | 0.88 | 0.78 | 20260924-224841_draft_retrieval_hybrid_dev |
| draft | dev | hybrid_div | 16 | 0.75 | 0.88 | 0.94 | 0.82 | 20260924-224843_draft_retrieval_hybrid_div_dev |
| draft | test | hybrid | 17 | 0.71 | 0.88 | 1.00 | 0.81 | 20260924-224949_draft_retrieval_hybrid_test |
| draft | test | hybrid_div | 17 | 0.71 | 1.00 | 1.00 | 0.84 | 20260924-224950_draft_retrieval_hybrid_div_test |

## RAG vs closed-book

*Gold cited*: the answer cites the expected article (RAG: via a verified quote; closed-book: in its reference list). *Wrong refs*: closed-book answers citing an article outside the gold set (may include legitimate extra refs).

| dataset | split | model | mode | retriever | answerable: answered | answerable: gold cited | unanswerable: refused | false premise: gold cited | citation validity | wrong refs | errors | tokens in/out |
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| claimrag | dev | mistral/ministral-8b-2512 | closed_book | none | 0.95 | 0.82 | — | 0.50 | — | 0.83 | 2 | 7972/21252 |
| claimrag | dev | mistral/ministral-8b-2512 | rag | hybrid | 0.80 | 0.50 | — | 0.50 | 0.86 | — | 2 | 44616/15291 |
| claimrag | dev | mistral/ministral-8b-2512 | rag | hybrid_div | 0.88 | 0.70 | — | 0.75 | 0.89 | — | 2 | 60977/16801 |
| claimrag | dev | groq/openai/gpt-oss-120b | closed_book | none | 1.00 | 0.88 | — | 0.50 | — | 0.82 | 0 | 12257/13594 |
| claimrag | dev | groq/openai/gpt-oss-120b | rag | hybrid | 0.88 | 0.50 | — | 0.75 | 0.93 | — | 2 | 46885/14055 |
| claimrag | dev | groq/openai/gpt-oss-120b | rag | hybrid_div | 0.93 | 0.65 | — | 0.75 | 0.91 | — | 0 | 49830/13582 |
| draft | dev | mistral/ministral-8b-2512 | closed_book | none | 0.88 | 0.38 | 1.00 | — | — | 0.79 | 1 | 2997/5311 |
| draft | dev | mistral/ministral-8b-2512 | rag | bm25 | 0.94 | 0.62 | 1.00 | — | 0.73 | — | 0 | 22544/6631 |
| draft | dev | mistral/ministral-8b-2512 | rag | hybrid | 1.00 | 0.69 | 1.00 | — | 0.90 | — | 0 | 21767/6480 |
| draft | dev | mistral/ministral-8b-2512 | rag | hybrid_div | 1.00 | 0.81 | 1.00 | — | 0.81 | — | 0 | 30786/5302 |
| draft | dev | groq/openai/gpt-oss-120b | closed_book | none | 1.00 | 0.50 | 1.00 | — | — | 0.69 | 0 | 4776/4677 |
| draft | dev | groq/openai/gpt-oss-120b | rag | bm25 | 0.94 | 0.81 | 1.00 | — | 0.92 | — | 0 | 23278/5627 |
| draft | dev | groq/openai/gpt-oss-120b | rag | hybrid | 0.94 | 0.81 | 1.00 | — | 0.88 | — | 0 | 22565/4939 |

### Gold article cited, by regulation (answerable questions)

| dataset | split | model | mode | retriever | GDPR | AI Act |
|---|---|---|---|---|---:|---:|
| claimrag | dev | mistral/ministral-8b-2512 | closed_book | none | 0.82 (n=40) | — |
| claimrag | dev | mistral/ministral-8b-2512 | rag | hybrid | 0.50 (n=40) | — |
| claimrag | dev | mistral/ministral-8b-2512 | rag | hybrid_div | 0.70 (n=40) | — |
| claimrag | dev | groq/openai/gpt-oss-120b | closed_book | none | 0.88 (n=40) | — |
| claimrag | dev | groq/openai/gpt-oss-120b | rag | hybrid | 0.50 (n=40) | — |
| claimrag | dev | groq/openai/gpt-oss-120b | rag | hybrid_div | 0.65 (n=40) | — |
| draft | dev | mistral/ministral-8b-2512 | closed_book | none | 0.86 (n=7) | 0.00 (n=9) |
| draft | dev | mistral/ministral-8b-2512 | rag | bm25 | 0.57 (n=7) | 0.67 (n=9) |
| draft | dev | mistral/ministral-8b-2512 | rag | hybrid | 0.71 (n=7) | 0.67 (n=9) |
| draft | dev | mistral/ministral-8b-2512 | rag | hybrid_div | 0.71 (n=7) | 0.89 (n=9) |
| draft | dev | groq/openai/gpt-oss-120b | closed_book | none | 1.00 (n=7) | 0.11 (n=9) |
| draft | dev | groq/openai/gpt-oss-120b | rag | bm25 | 0.86 (n=7) | 0.78 (n=9) |
| draft | dev | groq/openai/gpt-oss-120b | rag | hybrid | 0.71 (n=7) | 0.89 (n=9) |

### Answer correctness (judge grades the answer against the official provision text)

*Refused* counts pipeline refusals and unverified answers. ⚠ marks runs where the judge is the answering model.

| dataset | split | model | mode | retriever | judge | type | n | correct | correct or partial | incorrect | refused |
|---|---|---|---|---|---|---|---:|---:|---:|---:|---:|
| claimrag | dev | mistral/ministral-8b-2512 | closed_book | none | openai/gpt-oss-120b | answerable | 40 | 0.55 | 0.78 | 0.17 | 0 |
| claimrag | dev | mistral/ministral-8b-2512 | closed_book | none | openai/gpt-oss-120b | false_premise | 4 | 0.50 | 0.75 | 0.25 | 0 |
| claimrag | dev | mistral/ministral-8b-2512 | rag | hybrid_div | openai/gpt-oss-120b | answerable | 40 | 0.55 | 0.70 | 0.15 | 4 |
| claimrag | dev | mistral/ministral-8b-2512 | rag | hybrid_div | openai/gpt-oss-120b | false_premise | 4 | 0.50 | 0.75 | 0.00 | 1 |
| draft | dev | mistral/ministral-8b-2512 | closed_book | none | openai/gpt-oss-120b | answerable | 16 | 0.25 | 0.44 | 0.44 | 1 |
| draft | dev | mistral/ministral-8b-2512 | rag | hybrid_div | openai/gpt-oss-120b | answerable | 16 | 0.56 | 0.81 | 0.06 | 2 |
