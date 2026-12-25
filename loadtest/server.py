"""The real app with every model provider pointed at the mock.

    uvicorn loadtest.server:app --port 8000

All provider addresses and keys are replaced before the app is imported, so a load test cannot reach, or be
billed by, a real provider even when .env holds real keys.
"""
from __future__ import annotations

import os

MOCK = os.environ.get("MOCK_URL", "http://127.0.0.1:9100")
assert MOCK.startswith("http://127.0.0.1"), "the load test must only talk to a local mock"

os.environ.update({  # the production settings (infra/main.bicep), with a token cap a load test cannot hit
    "LLM_PROVIDER": "azure", "LLM_MODEL": "gpt-5-mini", "LLM_DAILY_TOKENS": "1000000000",
    "HELPER_PROVIDER": "azure", "HELPER_MODEL": "gpt-5-mini", "EMBED_PROVIDER": "azure", "EMBED_MODEL": "embed-small-eu",
    "AZURE_OPENAI_ENDPOINT": MOCK,
})
os.environ.pop("APPLICATIONINSIGHTS_CONNECTION_STRING", None)

from copilot import llm  # noqa: E402

for name, (_, key_var) in list(llm.PROVIDERS.items()):
    llm.PROVIDERS[name] = (f"{MOCK}/openai/v1", key_var)
    if key_var:
        os.environ[key_var] = "loadtest"

from copilot.api import app  # noqa: E402, F401
