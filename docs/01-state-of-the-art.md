# 01 — State of the art: GDPR / AI Act compliance copilot

> Research snapshot, 2026-09-24. Sources were read through search summaries and abstracts; re-read the primary papers before quoting numbers externally.

## TL;DR

1. **The basic idea is already a common portfolio project.** At least two public repos build almost exactly "RAG over GDPR + AI Act with hybrid retrieval, citations and faithfulness scoring". Another one of those is not a differentiator.
2. **Frontier models already know the GDPR.** A 2026 benchmark found 94–100% citation accuracy on direct GDPR article questions *without retrieval*, but majority fabrication on a less-covered law. RAG over GDPR articles alone adds little; the value is in material models have not memorised.
3. **Commercial legal RAG still hallucinates.** Lexis+ AI and Westlaw's AI tools hallucinated on 17–33% of queries in a preregistered study. Grounding and verification are the unsolved part, not retrieval plumbing.
4. **The strongest angle for this project:** measure *where* RAG actually beats the bare model (memorised GDPR vs recent AI Act guidance vs French CNIL decisions), gate every answer on verbatim citation checks, and test refusal on trap questions. Wrap that in a real Azure + LLMOps deployment.

---

## 1. Existing solutions

### Portfolio and open-source projects (direct overlap)

| Project | What it does | Overlap |
|---|---|---|
| [RoshnRoy1/compliance-rag](https://github.com/RoshnRoy1/compliance-rag) | Agentic RAG over GDPR, EU AI Act, UK DPA; hybrid retrieval, citation extraction, faithfulness scoring, observability; self-described portfolio project | Near-total with the original Project A |
| [BitanuCS/rag-based-compliance-chatbot](https://github.com/BitanuCS/rag-based-compliance-chatbot) | Traces every claim to a passage (framework, section, page); says so when the corpus does not cover the question | Citations + refusal |
| [EuroRAG](https://eurorag.eu/) | Self-hosted EU-resident RAG boilerplate | Deployment/sovereignty angle |

### Official and commercial tools

| Tool | What it does |
|---|---|
| [EU AI Act Service Desk](https://ai-act-service-desk.ec.europa.eu/en) (European Commission) | Official AI Act Explorer, Compliance Checker, timeline, helpdesk |
| [artificialintelligenceact.eu compliance checker](https://artificialintelligenceact.eu/assessment/eu-ai-act-compliance-checker/) | Questionnaire-based AI Act applicability checker |
| Lexis+ AI, Westlaw AI, Practical Law AI | Commercial legal RAG (US-centric) |
| French legal assistants (e.g. [Julie by AlphaDeep](https://www.alphadeep.fr/en/french-legal-llm); [2026 comparison of 21 French legal AIs](https://zevra.tech/blog/comparatif-ia-juridiques)) | French-law research assistants |
| AI governance platforms (OneTrust, Credo AI, Vanta/Drata; [overview](https://kla.digital/blog/best-eu-ai-act-compliance-software-2026)) | GRC / governance systems of record, not Q&A copilots |

**Takeaway:** a generic "ask the GDPR" chatbot competes with free official tools and existing repos. The project must be defined by *measured reliability*, not by existence.

---

## 2. Research findings that shape the design

### 2.1 Legal RAG still hallucinates

- [Magesh et al., *Hallucination-Free?*](https://arxiv.org/abs/2405.20362) (Stanford; J. Empirical Legal Studies 2025): first preregistered evaluation of commercial legal AI. Lexis+ AI, Westlaw AI-Assisted Research and Ask Practical Law AI hallucinate on **17–33%** of 200+ queries. Lexis+ AI was accurate on 65%; Practical Law AI gave incomplete answers or refusals on over 60%. They also propose a hallucination typology worth reusing.
- **Design implication:** report *accurate / incomplete / hallucinated / refused* separately, not one "accuracy".

### 2.2 Models already know GDPR; the gap is elsewhere

- [*Do LLMs Fabricate Legal Citations?*](https://arxiv.org/abs/2607.11127) (2026): bilingual benchmark on GDPR vs Saudi PDPL. **94–100%** citation accuracy on direct GDPR questions vs **60–77% fabrication** on PDPL, regardless of query language; 91% of fabricated citations came with confidence ≥ 0.8. Methodology: direct article retrieval, **false-premise probes**, and **trap questions** (repealed articles, deadlines that exist only in implementing rules). The authors recommend *verbatim-verification safeguards* over model self-confidence.
- **Design implications:**
  - Always compare against a **closed-book baseline** (same model, no retrieval). If RAG doesn't beat it on a slice, say so.
  - Weight the corpus towards material less likely to be memorised: the **AI Act's 2025–2026 guidance** (GPAI Code of Practice July 2025, Commission guidelines, the draft transparency/labelling code of practice), **CNIL deliberations and sanctions** (French, long tail), and EDPB guidelines.
  - Reuse the trap / false-premise question design.

### 2.3 Legal-domain benchmarks to borrow from

| Benchmark | Useful for |
|---|---|
| [LegalBench-RAG](https://arxiv.org/abs/2408.10343) | Retrieval evaluated at the **minimal-snippet** level, not document level; 6,858 expert-annotated pairs (contracts, privacy policies). Adopt snippet-level retrieval metrics |
| [bLLeQA](https://aclanthology.org/2026.knowfm-1.4/) (2026) | Grounded legal QA in **French** and Dutch; covers retrieval, citation extraction, **refusal** and generation. Closest evaluation template for a French copilot |
| [ClaimRAG-LAW](https://arxiv.org/html/2605.21071v2) (2026) | Claim-level legal RAG benchmark, French + English, experts and non-experts |
| [French immigration-law RAG benchmark](https://arxiv.org/abs/2607.24449) (2026) | Baseline study for French legal RAG, including citation coverage |
| [MLEB](https://arxiv.org/pdf/2510.19365) | Legal embedding benchmark; includes GDPR holdings retrieval (500 fact patterns from GDPRHub). Use to **choose the embedding model** |

### 2.4 Retrieval techniques for legal text

- **Structure-aware chunking:** legal texts have natural units (article, paragraph, point, recital). Chunk on those, keep the hierarchy in metadata (`regulation › chapter › article › paragraph`) so citations can be exact. LegalBench-RAG's emphasis on minimal snippets supports this.
- **Contextual retrieval** ([Anthropic](https://www.anthropic.com/engineering/contextual-retrieval)): prepend a short, generated context to each chunk before embedding and BM25. Reported top-20 retrieval failures: 5.7% → 3.7% with contextual embeddings, → 2.9% adding contextual BM25, → **1.9%** adding reranking. Directly relevant: a bare "paragraph 2" chunk means nothing without "GDPR Art. 17, right to erasure".
- **Hybrid search + reranking:** BM25 matters for exact legal terms and article numbers; vectors for paraphrased questions; a cross-encoder reranker on top. Azure AI Search does this natively (RRF fusion + [semantic ranker](https://learn.microsoft.com/en-us/azure/search/semantic-search-overview) cross-encoder on the top 50).
- **Cross-references:** legal articles cite each other ("pursuant to Article 6(1)"). [CRAwLeR](https://arxiv.org/pdf/2606.21676) (2026) studies cross-reference-aware legal retrieval. A cheap version: resolve references and optionally fetch the referenced article as extra context.

### 2.5 Evaluating citations and faithfulness

- [ALCE](https://arxiv.org/abs/2305.14627)-style **citation recall / precision** via NLI entailment: are the claims supported by the cited passages, and is each citation needed?
- **Faithfulness** as the share of atomic claims supported by the context (RAGAS pattern, LLM-as-judge or NLI). [RAGAS](https://docs.ragas.io/) is the most widely used open-source framework.
- **Caveats:** [*Correctness is not Faithfulness in RAG Attributions*](https://arxiv.org/pdf/2412.18004): a citation can be correct without having caused the answer. LLM judges have their own error, so **validate the judge** on a small hand-labelled set before trusting it.
- **Design implication:** combine a *deterministic* layer (every cited ID exists among retrieved chunks, and any quoted span appears verbatim) with a *model* layer (NLI or judge for entailment), and report both. This is where the alert2attack evidence-ledger idea transfers directly.

---

## 3. Data sources and licensing

| Source | Content | Reuse terms |
|---|---|---|
| EUR-Lex | GDPR (2016/679), AI Act (2024/1689), in FR and EN, structured HTML/XML | Commission reuse policy, [Decision 2011/833/EU](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX%3A32011D0833); editorial content under CC BY 4.0 |
| CNIL open data ([data.gouv.fr](https://www.data.gouv.fr/datasets/les-deliberations-de-la-cnil), [DILA dump](https://echanges.dila.gouv.fr/OPENDATA/CNIL/)) | All CNIL deliberations since 1979, sanctions, formal notices; a [pre-vectorised version](https://www.data.gouv.fr/datasets/les-deliberations-de-la-cnil-vectorisees) exists | Licence Ouverte / Etalab 2.0 (reuse with attribution) |
| CNIL website guidance | Practical guides, AI "fiches" | Check each page; CNIL's open-data default is Licence Ouverte |
| European Commission AI Act pages | [GPAI Code of Practice](https://digital-strategy.ec.europa.eu/en/policies/contents-code-gpai), guidelines, [Art. 50 FAQ](https://digital-strategy.ec.europa.eu/en/faqs/transparency-obligations-under-article-50-ai-act), draft transparency code | Commission reuse policy (CC BY 4.0) |
| EDPB guidelines | Official GDPR interpretation | Check EDPB reuse notice before ingesting |

The DILA dump and EUR-Lex both update regularly, which gives the ingestion pipeline a real job: detect new deliberations and amended guidance, then re-index incrementally.

---

## 4. Stack landscape

| Need | Options | Notes |
|---|---|---|
| Retrieval | **Azure AI Search** (BM25 + vectors, RRF, semantic ranker, integrated vectorisation) · Qdrant · pgvector | Azure matches the target employer; keep a local fallback (e.g. Qdrant + BM25) so CI evaluation doesn't burn cloud credits |
| Embeddings | Azure OpenAI embeddings · open multilingual models | Choose using MLEB and a small FR/EN retrieval check |
| LLM | Azure OpenAI · open model via Ollama/vLLM | Always run a closed-book baseline with the same model |
| Orchestration | LangGraph · Semantic Kernel | LangGraph for continuity; Semantic Kernel is named in the job ad |
| Tracing / cost | [Langfuse](https://langfuse.com/integrations/native/opentelemetry) (self-hostable) with OpenTelemetry [GenAI semantic conventions](https://dev.to/gabrielanhaia/opentelemetry-genai-semantic-conventions-your-llm-traces-should-look-like-this-in-2026-3ff6) | OTel GenAI conventions are becoming the standard; instrument once, switch backends later |
| Evaluation | RAGAS · own deterministic citation checks · NLI model | Gate CI on metrics, as in the alert2attack protocol |
| PII redaction | [Microsoft Presidio](https://microsoft.github.io/presidio/) | French needs a French spaCy model plus custom recognisers (NIR / French social security number, French phone formats, IBAN); not fully out of the box |
| Pipeline | Airflow · Azure Functions timer · GitHub Actions cron | Airflow shows the named skill; a cron job is enough functionally |
| Storage | Parquet/Delta + DuckDB | Small "lakehouse" of raw → cleaned → chunked layers |

---

## 5. The copilot's own compliance

The project should practise what it answers:

- **AI Act Art. 50** (applies from **2 August 2026**): systems that interact with people must tell users they are talking to an AI, at the first interaction and in every served language. A support-style chatbot is not an "obvious" exception. ([Commission FAQ](https://digital-strategy.ec.europa.eu/en/faqs/transparency-obligations-under-article-50-ai-act), [guide](https://artificialintelligenceact.eu/transparency-rules-article-50/))
- **GDPR:** user questions may contain personal data. Redact before logging and before sending to the LLM, define retention, and document the legal basis. EU-region deployment.
- **Not legal advice:** a clear disclaimer, plus refusal when the sources do not support an answer.
- **Model card + data card:** sources, licences, snapshot dates, known limits.

*Check before relying on dates:* the AI Act timeline has been subject to amendment proposals (e.g. the Commission's "digital omnibus"). Verify the current status of the Art. 50 and high-risk dates on the AI Act Service Desk when writing the spec.

---

## 6. Gaps this project can credibly fill

| Gap | Why it's open | What we'd do |
|---|---|---|
| **Where does RAG actually help?** | Portfolio repos report RAG metrics without a closed-book baseline; research shows GDPR is largely memorised | Evaluate three slices: (a) GDPR/AI Act article text, (b) 2025–2026 AI Act guidance and codes of practice, (c) CNIL deliberations and sanctions. Report RAG vs closed-book per slice |
| **Freshness** | Static corpora can't show that an ingestion pipeline matters | Hold out documents published after the model's training cutoff; show the pipeline makes them answerable while the closed-book baseline fabricates |
| **Verified citations, not just cited** | Repos extract citations; few verify them deterministically | Evidence-ledger rule: cited IDs must be retrieved this turn and quoted spans must match verbatim; otherwise downgrade or refuse. Plus NLI entailment |
| **Refusal and trap questions** | Rarely tested in portfolio projects | False-premise and unanswerable questions, following the 2026 citation-fabrication benchmark design |
| **French-first** | Most repos are English only | FR/EN questions; CNIL corpus is French-native |
| **Compliance by design** | Compliance bots rarely comply themselves | Art. 50 disclosure, PII redaction, retention policy, model/data cards |

---

## 7. Open questions for the spec

1. Which model(s) are affordable for both the product and a closed-book baseline across ~300 questions × several runs? Azure credits vs a local open model.
2. How to build the golden set credibly: hand-written core (about 100–150 questions) plus sanction-derived questions from CNIL decisions? Who validates the answers?
3. Azure AI Search tier and semantic-ranker cost vs a local Qdrant for CI.
4. Scope for v1: GDPR + AI Act + CNIL sanctions only, deferring EDPB and CNIL guides?
5. Judge validation: how many hand-labelled answers to trust the NLI/LLM judge?

## Sources

- [RoshnRoy1/compliance-rag](https://github.com/RoshnRoy1/compliance-rag) · [BitanuCS/rag-based-compliance-chatbot](https://github.com/BitanuCS/rag-based-compliance-chatbot) · [EuroRAG](https://eurorag.eu/)
- [EU AI Act Service Desk](https://ai-act-service-desk.ec.europa.eu/en) · [AI Act compliance checker (artificialintelligenceact.eu)](https://artificialintelligenceact.eu/assessment/eu-ai-act-compliance-checker/) · [EU AI Act compliance software 2026](https://kla.digital/blog/best-eu-ai-act-compliance-software-2026)
- [Magesh et al., Hallucination-Free? (arXiv 2405.20362)](https://arxiv.org/abs/2405.20362)
- [Do LLMs Fabricate Legal Citations? (arXiv 2607.11127)](https://arxiv.org/abs/2607.11127)
- [LegalBench-RAG (arXiv 2408.10343)](https://arxiv.org/abs/2408.10343) · [bLLeQA (ACL Anthology 2026)](https://aclanthology.org/2026.knowfm-1.4/) · [ClaimRAG-LAW (arXiv 2605.21071)](https://arxiv.org/html/2605.21071v2) · [French immigration-law RAG (arXiv 2607.24449)](https://arxiv.org/abs/2607.24449) · [MLEB (arXiv 2510.19365)](https://arxiv.org/pdf/2510.19365)
- [Anthropic — Contextual Retrieval](https://www.anthropic.com/engineering/contextual-retrieval) · [CRAwLeR (arXiv 2606.21676)](https://arxiv.org/pdf/2606.21676)
- [Correctness is not Faithfulness in RAG Attributions (arXiv 2412.18004)](https://arxiv.org/pdf/2412.18004) · [RAGAS overview 2026](https://futureagi.com/blog/what-is-rag-evaluation-2026/)
- [Azure AI Search — hybrid ranking (RRF)](https://learn.microsoft.com/en-us/azure/search/hybrid-search-ranking) · [Azure AI Search — semantic ranker](https://learn.microsoft.com/en-us/azure/search/semantic-search-overview)
- [Microsoft Presidio](https://microsoft.github.io/presidio/) · [Presidio supported entities](https://microsoft.github.io/presidio/supported_entities/)
- [Langfuse OpenTelemetry integration](https://langfuse.com/integrations/native/opentelemetry)
- [EUR-Lex — Decision 2011/833/EU](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX%3A32011D0833) · [CNIL deliberations (data.gouv.fr)](https://www.data.gouv.fr/datasets/les-deliberations-de-la-cnil) · [CNIL sanctions (data.gouv.fr)](https://www.data.gouv.fr/datasets/sanctions-prononcees-par-la-cnil) · [DILA CNIL open data](https://echanges.dila.gouv.fr/OPENDATA/CNIL/) · [Licence Ouverte](https://en.wikipedia.org/wiki/Licence_Ouverte)
- [GPAI Code of Practice](https://digital-strategy.ec.europa.eu/en/policies/contents-code-gpai) · [Code of Practice on AI-generated content transparency](https://digital-strategy.ec.europa.eu/en/policies/code-practice-ai-generated-content) · [AI Act timeline (Kennedys)](https://www.kennedyslaw.com/en/thought-leadership/article/2026/the-eu-ai-act-implementation-timeline-understanding-the-next-deadline-for-compliance/)
- [Art. 50 FAQ (Commission)](https://digital-strategy.ec.europa.eu/en/faqs/transparency-obligations-under-article-50-ai-act) · [Art. 50 practical guide](https://artificialintelligenceact.eu/transparency-rules-article-50/)
