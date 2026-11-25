"""KQL for the demo-activity workbook. Each query parses the key=value lines the three demos write."""

BASE = "ContainerAppConsoleLogs_CL"

FOOD = f"""{BASE}
| where ContainerAppName_s == "foodcoach-demo" and Log_s has "app.demo review week="
| extend week = extract(@"week=(\\S+)", 1, Log_s), mode = extract(@"mode=(\\S+)", 1, Log_s),
    outcome = coalesce(extract(@"outcome=(\\S+)", 1, Log_s), "stored"),
    attempts = extract(@"attempts=(\\S+)", 1, Log_s), errors = extract(@" errors=(\\S+)", 1, Log_s),
    latency_ms = toint(extract(@"latency_ms=(\\d+)", 1, Log_s)),
    cost_eur = todouble(extract(@"cost_eur=([\\d.]+)", 1, Log_s))"""

COPILOT = f"""{BASE}
| where ContainerAppName_s == "copilot-api" and Log_s has "copilot.api ask id="
| extend status = extract(@"status=(\\S+)", 1, Log_s), lang = extract(@"lang=(\\S+)", 1, Log_s),
    latency_s = todouble(extract(@"latency=([\\d.]+)s", 1, Log_s)),
    model = coalesce(extract(@"model=(\\S+)", 1, Log_s), "not logged"),
    tokens_in = toint(extract(@"tokens_in=(\\d+)", 1, Log_s)),
    tokens_out = toint(extract(@"tokens_out=(\\d+)", 1, Log_s)),
    error = extract(@"error=(\\S+)", 1, Log_s)"""

A2A = f"""{BASE}
| where ContainerAppName_s == "alert2attack-demo" and Log_s has "investigation."
| extend event = extract(@"(investigation\\.\\w+)", 1, Log_s), model = coalesce(extract(@" model=(\\S+)", 1, Log_s), "not logged"),
    scenario = extract(@"scenario_id=(\\S+)", 1, Log_s), verdict = extract(@" verdict=(\\S+)", 1, Log_s),
    status = extract(@"verification_status=(\\S+)", 1, Log_s),
    duration_ms = toint(extract(@"duration_ms=(\\d+)", 1, Log_s)),
    budget_hit = extract(@"budget_hit=(\\S+)", 1, Log_s)"""

PANELS = {
    "activity": f"""{BASE}
| where ContainerAppName_s in ("foodcoach-demo", "copilot-api", "alert2attack-demo")
| where Log_s has_any ("app.demo review week=", "app.demo flag week=", "copilot.api ask id=", "investigation.start",
    "review.added", "feedback.added")
| summarize actions = count() by bin(TimeGenerated, 1h), demo = ContainerAppName_s
| render timechart""",
    "kpis": f"""let food = {FOOD};
let copilot = {COPILOT};
let a2a = {A2A};
union
  (food | where mode == "live" | summarize v = todouble(count()) | extend k = "Food coach live reviews"),
  (food | where mode == "live" | summarize v = round(sum(cost_eur), 4) | extend k = "Food coach cost (EUR)"),
  (copilot | summarize v = todouble(count()) | extend k = "Copilot questions"),
  (copilot | summarize v = todouble(sum(tokens_in + tokens_out)) | extend k = "Copilot tokens"),
  (a2a | where event == "investigation.start" | summarize v = todouble(count()) | extend k = "Investigations started"),
  (a2a | where event == "investigation.failed" | summarize v = todouble(count()) | extend k = "Investigations failed")
| project k, v""",
    "food_outcomes": f"""{FOOD}
| summarize reviews = count(), first_try = countif(attempts startswith "pass"), p95_latency_ms = percentile(latency_ms, 95),
    cost_eur = round(sum(cost_eur), 4) by outcome
| order by reviews desc""",
    "food_errors": f"""{FOOD}
| where isnotempty(errors) and errors != "-"
| mv-expand code = split(errors, ",") to typeof(string)
| summarize rejections = count() by code
| order by rejections desc""",
    "food_flags": f"""{BASE}
| where ContainerAppName_s == "foodcoach-demo" and Log_s has "app.demo flag week="
| extend week = extract(@"week=(\\S+)", 1, Log_s), reason = extract(@"reason=(\\S+)", 1, Log_s)
| summarize flag_count = count() by week, reason
| order by flag_count desc""",
    "copilot_status": f"""{COPILOT}
| summarize questions = count(), p95_latency_s = round(percentile(latency_s, 95), 2),
    tokens = sum(tokens_in + tokens_out) by status, model
| order by questions desc""",
    "a2a_runs": f"""{A2A}
| where event in ("investigation.done", "investigation.failed")
| summarize runs = count(), p95_duration_s = round(percentile(duration_ms, 95) / 1000.0, 1),
    budget_hits = countif(budget_hit == "True") by event, model, status
| order by runs desc""",
    "a2a_reviews": f"""{BASE}
| where ContainerAppName_s == "alert2attack-demo" and Log_s has_any ("review.added", "feedback.added")
| extend event = extract(@"(review\\.added|feedback\\.added)", 1, Log_s),
    decision = coalesce(extract(@" agrees=(\\S+)", 1, Log_s), extract(@" decision=(\\S+)", 1, Log_s))
| summarize count() by event, decision""",
    "problems": f"""{BASE}
| where ContainerAppName_s in ("foodcoach-demo", "copilot-api", "alert2attack-demo")
| where Log_s has_any ("investigation.failed", "outcome=no_review", "outcome=rate_limited", "Traceback", " ERROR ",
    "[error", "status=unavailable", "unavailable (")
| project TimeGenerated, demo = ContainerAppName_s, line = substring(Log_s, 0, 300)
| order by TimeGenerated desc
| take 50""",
}
