# 02 — Stack and budget (Azure for Students, $100)

> Snapshot 2026-09-24. Prices and student-subscription rules change; verify each item in the Azure portal and pricing pages before creating resources.

> Later change: Mistral was replaced by Azure OpenAI (EU data zone) for answers and embeddings in December 2026. The current stack is in the [README](../README.md#tech-stack).

## Constraint that shapes everything

Recent Microsoft Q&A threads report that **Azure for Students subscriptions cannot deploy Azure OpenAI models**, and that most Foundry models are blocked by the student subscription's allowed-regions policy. Changing that needs Microsoft support; it isn't self-service. ([1](https://learn.microsoft.com/en-us/answers/questions/5994269/student-subscription-restriction), [2](https://learn.microsoft.com/en-us/answers/questions/5949792/azure-for-students-unable-to-deploy-any-azure-open), [3](https://learn.microsoft.com/en-in/answers/questions/5915421/azure-ai-foundry-most-models-unavailable-in-my-reg))

**Decision:** Azure hosts the application, data and operations. The LLM and embeddings come from **Mistral's API** (a French company with EU hosting, which strengthens the RGPD story), with a local open model as the CI and offline fallback. If a 5-minute check shows your subscription *can* deploy a Foundry model, that becomes an option, not a dependency.

## Target architecture

| Component | Service | Expected cost |
|---|---|---|
| API + web UI | **Azure Container Apps** (consumption plan, scale to zero) | Within the monthly free grant: 180,000 vCPU-s, 360,000 GiB-s, 2M requests per subscription ([billing docs](https://learn.microsoft.com/en-us/azure/container-apps/billing)) |
| Scheduled ingestion | **Container Apps Job** (cron) | Same free grant |
| Hybrid retrieval (vectors + keyword) | **Azure Database for PostgreSQL Flexible Server**, B1MS, with `pgvector` + French full-text search; RRF fusion in SQL | Free for 12 months on student accounts: 750 h/month B1MS, 32 GB storage ([Azure for Students](https://azure.microsoft.com/en-us/free/students)) |
| Lakehouse (raw → clean → chunks) | **Azure Blob Storage**, Parquet | Cents per month at this size |
| Container images | **GitHub Container Registry** (not Azure Container Registry) | Free for public repos; saves ACR's monthly fee |
| Tracing and monitoring | OpenTelemetry → **Azure Monitor / Application Insights**; optionally Langfuse Cloud (EU) | Keep log volume small; check the free ingestion allowance |
| CI/CD + evaluation gate | **GitHub Actions** | Free for public repos |
| LLM (answers + judge) | **Mistral API**: free Experiment tier for development, pay-as-you-go small model for official evaluation runs ([pricing overview](https://www.cloudzero.com/blog/mistral-api-pricing/)) | $0 in development; a few dollars per full evaluation run (estimate, see below) |
| Embeddings | Mistral embeddings, or a small open multilingual model | Cents |
| PII redaction | Presidio (runs inside the API container) | Free |

**Avoid on this budget:** Azure AI Search Basic or above (a monthly fee that would consume the credit in about a month; the free tier has only 50 MB, 3 indexes and no semantic ranker), Azure Container Registry, always-on VMs, and Airflow hosted on Azure. Airflow can run locally in Docker to demonstrate the DAG; production scheduling uses the Container Apps Job.

## LLM budget estimate

- Evaluation: about 300 questions × 2 conditions (RAG, closed-book) × 3 runs ≈ 1,800 answer calls, plus about the same number of judge calls.
- Roughly 5k input and 0.5k output tokens per RAG call, so on the order of 20M tokens per full evaluation.
- At small-model prices (from about $0.10 per million input tokens; check Mistral's current price list), that's **a few dollars per full run**. Do development iterations on the free tier or a 30-question dev slice.

## Data-handling rules

- Send only public legal texts and synthetic or hand-written questions to external APIs, never real personal data. Check the free tier's data-use terms (free API tiers may allow the provider to use inputs), which is another reason to redact PII before any call.
- Deploy in an EU region allowed by the student policy (check the allowed-regions list in the portal).

## Safety rails on the $100 credit (set these in the portal before creating anything)

1. **Budget alerts** in Cost Management at $10, $25 and $50.
2. One resource group for the project, so everything can be inspected and deleted together.
3. Container Apps with `minReplicas: 0`.
4. A weekly look at Cost Analysis.

## First checks (about 30 minutes, in the Azure portal)

- [ ] Budget alerts created.
- [ ] Allowed regions for the subscription noted (pick an EU one).
- [ ] Try deploying one small model in Foundry. If it works, note which models and regions; if not, go with Mistral as planned.
- [ ] Create the PostgreSQL B1MS server and confirm it shows under free services, then enable the `vector` extension.
- [ ] Create a Mistral account (Experiment tier) and note the rate limits shown in the console.
