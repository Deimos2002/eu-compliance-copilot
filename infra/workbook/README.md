# Demo activity workbook

An Azure Monitor workbook over the console logs of the three public demos that share this repository's
Container Apps environment: `copilot-api` (this project), `alert2attack-demo` and `foodcoach-demo`. It reads
the one-line events each app writes to `ContainerAppConsoleLogs_CL` in the workspace
`copilot-logs-<suffix>`:

- totals: food-coach live reviews and their cost, copilot questions and tokens, investigations started
  and failed
- actions per hour, per demo
- food coach: reviews by outcome, checker rejections by rule, reviewer flags
- copilot: questions by status and answering model, with p95 latency and tokens
- alert2attack: finished and failed investigations, analyst reviews and feedback
- problems: the latest 50 failures and errors

Visitor text is never logged, only lengths. The queries live in [`queries.py`](queries.py) and the layout
in [`build.py`](build.py).

## Who can see it

Only principals with read access to the resource group or the workspace: the workbook is a resource in
`rg-copilot`, and every panel runs its query with the viewer's own Azure identity. Nothing here is
reachable from the public demos. Check who has access with:

```bash
az role assignment list --scope <workspace resource id> --include-inherited -o table
```

## Deploy or update

```bash
WS=$(az monitor log-analytics workspace list -g rg-copilot --query "[0].id" -o tsv)
python infra/workbook/build.py "$WS" workbook.json
# First deploy: pick a new GUID. Update: reuse the existing workbook's name (az resource list -g rg-copilot
# --resource-type Microsoft.Insights/workbooks).
az rest --method put --body @workbook.json \
  --url "https://management.azure.com/subscriptions/<sub>/resourceGroups/rg-copilot/providers/Microsoft.Insights/workbooks/<guid>?api-version=2022-04-01"
```

Open it in the portal under Monitor → Workbooks → *Demo activity*.
