"""The demo-activity workbook builds, every panel has a query, and no resource id is baked in."""
import importlib.util
import json
from pathlib import Path

BUILD = Path(__file__).resolve().parents[1] / "infra" / "workbook" / "build.py"


def test_workbook_builds_for_the_given_workspace_only():
    spec = importlib.util.spec_from_file_location("workbook_build", BUILD)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    ws = "/subscriptions/x/resourceGroups/rg/providers/Microsoft.OperationalInsights/workspaces/w"
    body = module.build(ws)
    items = json.loads(body["properties"]["serializedData"])["items"]
    queries = [i["content"] for i in items if i["type"] == 3]
    assert {q["query"] for q in queries} and all(q["query"].strip() for q in queries)
    assert all(q["crossComponentResources"] == [ws] for q in queries)
    assert body["properties"]["sourceId"] == ws
    assert "/subscriptions/" not in BUILD.read_text() + BUILD.with_name("queries.py").read_text()
