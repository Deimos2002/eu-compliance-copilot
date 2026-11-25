"""Builds the 'Demo activity' Azure Monitor workbook from queries.py and writes the ARM body.

    python infra/workbook/build.py <workspace resource id> <out.json>

See infra/workbook/README.md for the deploy command.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from queries import PANELS  # noqa: E402


def text(md: str) -> dict:
    return {"type": 1, "content": {"json": md}}


def query(ws: str, name: str, title: str, viz: str, width: str = "100", **extra) -> dict:
    content = {
        "version": "KqlItem/1.0",
        "query": PANELS[name].replace("\n| render timechart", ""),
        "size": 0,
        "title": title,
        "timeContextFromParameter": "TimeRange",
        "queryType": 0,
        "resourceType": "microsoft.operationalinsights/workspaces",
        "crossComponentResources": [ws],
        "visualization": viz,
        "noDataMessage": "Nothing logged in this time range.",
        **extra,
    }
    return {"type": 3, "name": name, "content": content, "customWidth": width}


def build(ws: str) -> dict:
    """The ARM body for the workbook, reading the Log Analytics workspace ``ws``."""
    tiles = {
        "titleContent": {"columnMatch": "k"},
        "leftContent": {"columnMatch": "v", "formatter": 12, "formatOptions": {"palette": "auto"},
                        "numberFormat": {"unit": 17, "options": {"maximumSignificantDigits": 4}}},
        "showBorder": True,
    }

    items = [
        {"type": 9, "name": "params", "content": {"version": "KqlParameterItem/1.0", "parameters": [{
            "id": "time", "version": "KqlParameterItem/1.0", "name": "TimeRange", "label": "Time range",
            "type": 4, "isRequired": True, "value": {"durationMs": 604800000},
            "typeSettings": {"selectableValues": [{"durationMs": ms} for ms in (
                3600000, 86400000, 259200000, 604800000, 2592000000)]},
        }]}},
        text("## Demo activity\nWhat visitors did on the three public demos, parsed from the one-line events each app "
             "writes to `ContainerAppConsoleLogs_CL`. Visitor text is never logged, only lengths. Lines written before "
             "25 Nov 2026 lack the model and token fields and show as *not logged*."),
        query(ws, "kpis", "Totals", "tiles", tileSettings=tiles),
        query(ws, "activity", "Actions per hour", "timechart"),
        text("### Food coach playground"),
        query(ws, "food_outcomes", "Reviews by outcome", "table", "50"),
        query(ws, "food_errors", "Checker rejections by rule (first attempts that failed)", "barchart", "50"),
        query(ws, "food_flags", "Reviewer flags", "table", "50"),
        text("### Compliance copilot"),
        query(ws, "copilot_status", "Questions by status and answering model", "table"),
        text("### alert2attack"),
        query(ws, "a2a_runs", "Investigations: finished and failed", "table", "50"),
        query(ws, "a2a_reviews", "Analyst reviews and feedback", "table", "50"),
        text("### Problems"),
        query(ws, "problems", "Failures, refusals by the model provider, and errors (latest 50)", "table"),
    ]

    workbook = {"version": "Notebook/1.0", "items": items, "isLocked": False,
                "fallbackResourceIds": [ws]}
    body = {
        "location": "italynorth",
        "kind": "shared",
        "properties": {"displayName": "Demo activity", "category": "workbook", "sourceId": ws,
                       "serializedData": json.dumps(workbook)},
        "tags": {"hidden-title": "Demo activity"},
    }
    return body


if __name__ == "__main__":
    Path(sys.argv[2]).write_text(json.dumps(build(sys.argv[1])), encoding="utf-8")
