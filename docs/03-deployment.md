# 03 — Deployment (Azure Container Apps) and CI

> Status: **CI verified on GitHub** (2026-09-25, first run green: ingest from the EU Publications Office, 54 tests, evaluation gate, Docker image built and pushed to GHCR; results identical to local runs). **Azure deployed** (2026-09-25, Italy North) after two template fixes listed under *Lessons from the first deployment*.

## Architecture

```
GitHub (push to main)
  └─ Actions "ci": ingest texts → pytest → evaluation gate → build image → push to GHCR
GitHub (manual "deploy")
  └─ OIDC login → az deployment group create (infra/main.bicep)

Azure resource group
  ├─ Container Apps environment ──────────── Log Analytics (30 days, 0.1 GB/day cap)
  │    ├─ copilot-api   (Container App, scale 0→1, HTTPS ingress, /api/health probe)
  │    └─ copilot-refresh (Container Apps Job, cron: Mondays 03:00 UTC)
  │         both mount /data  ← Azure Files share "copilot-data" (Storage account, LRS)
  └─ Application Insights ← OpenTelemetry spans (retrieval, LLM call, tokens; never question text)
```

- **One image, two roles.** The API runs `uvicorn copilot.api:app`; the job runs `python -m copilot.refresh` (fetch the regulations → rebuild chunks if a source changed → embed only new or changed chunks).
- **Shared data volume.** Raw texts, `chunks.parquet` and `embeddings.parquet` live on Azure Files at `/data`. Parquet writes are atomic (temp file + rename) so the API never reads a half-written file. The API loads data at start-up, so a new refresh is picked up at the next cold start (frequent with scale-to-zero).
- **No SQLite on the share.** SQLite locking is unsafe on SMB network shares, so response caches stay on local disk (`/tmp/copilot-cache`); the embedding job uses the Parquet file itself as its incremental cache.
- **Secrets** (Azure OpenAI key, App Insights connection string) are Container Apps secrets, injected as environment variables. Nothing is baked into the image.

## Decision: no PostgreSQL / pgvector yet

The earlier plan (docs/02) used PostgreSQL + pgvector for hybrid search. At the current corpus size (2,818 chunks × 1,024-d vectors ≈ 11 MB), in-memory DuckDB search is fast, costs nothing, and removes a stateful service to operate. pgvector becomes worthwhile when the CNIL corpus (tens of thousands of decisions) is added or when several API replicas need a shared index; the retriever interface (`search(query, lang, k)`) already isolates that change.

## Cost guard-rails (Azure for Students, $100)

| Resource | Expected cost |
|---|---|
| Container App + Job (0.5 vCPU / 1 GiB, scale to zero, weekly job) | Within the monthly free grant (180,000 vCPU-s / 360,000 GiB-s) |
| Storage account + 5 GB file share | Cents per month |
| Log Analytics + App Insights | Capped at 0.1 GB ingestion per day |
| Container registry | GHCR (free), not Azure Container Registry |

Before deploying, set **budget alerts** at $10 / $25 / $50 in Cost Management.

## First deployment (you run these; they create billable resources)

1. **Repository and image.** Every push to `main` runs CI and pushes `ghcr.io/<owner>/<repository>:<sha>` and `:latest` (here `ghcr.io/deimos2002/eu-compliance-copilot`). GHCR packages are private by default, so Azure needs pull credentials unless you make the package public: create a GitHub personal access token (classic) with only the `read:packages` scope, and pass it as `registryPassword` (username `Deimos2002`).
2. **Azure CLI** (install it, then):
   ```bash
   az login
   az provider register --namespace Microsoft.App      # also Microsoft.OperationalInsights, Microsoft.Storage
   az policy assignment list --query "[].parameters.listOfAllowedLocations.value"   # allowed regions
   az group create --name rg-copilot --location <allowed-EU-region>
   az deployment group create --resource-group rg-copilot --template-file infra/main.bicep \
     --parameters location=<allowed-EU-region> image=ghcr.io/deimos2002/eu-compliance-copilot:latest \
                  azureOpenAiEndpoint=https://<resource>.openai.azure.com/ azureOpenAiApiKey=<key> registryUsername=Deimos2002 registryPassword=<read:packages token>
   ```
   Pass the keys interactively or from local variables rather than typing them into a shared shell history.
3. **Load the data once** (the share starts empty; the API answers 503 until then):
   ```bash
   az containerapp job start --name copilot-refresh --resource-group rg-copilot
   ```
4. Open the `apiUrl` output. Check traces in Application Insights → Transaction search.

## Lessons from the first deployment

- **Region policy.** Azure for Students allows only five regions (here: Italy North, Poland Central, Austria East, Denmark East, Belgium Central). A resource group can be created elsewhere (it only holds metadata), but every resource is then refused with `RequestDisallowedByAzure`. Pass `location=` explicitly.
- **Express environments.** With `environmentMode` unset, the subscription got a Container Apps *express* environment, which does not support Azure Files volumes or jobs (`ExpressEnvironmentResourceNotSupported`). Adding a Consumption workload profile was not enough; the template now sets `environmentMode: 'WorkloadProfiles'` (API `2026-07-01`; Bicep warns BCP081 because its type definitions lag, which is harmless).

## Continuous deployment (optional)

`deploy.yml` deploys on demand from GitHub using OIDC (no stored Azure password): create an app registration with a federated credential for the repository, grant it Contributor on the resource group, then add secrets `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `AZURE_OPENAI_API_KEY`, `GHCR_READ_TOKEN` (the `read:packages` token) and variables `AZURE_OPENAI_ENDPOINT`, `AZURE_RESOURCE_GROUP`, `AZURE_LOCATION` (e.g. `italynorth`).

## CI evaluation gate

`python -m copilot.evals.gate` runs keyword retrieval (no API key) on all questions of both sets and fails the build if hit@6 or MRR drops below the floors in `eval/gates.json` (set ~0.03 below the 2026-09-25 values). Model-based evaluations (RAG, judge) stay manual: they need API keys and free-tier quotas are too small for every push.
