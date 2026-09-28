"""Tracing with OpenTelemetry, exported to Azure Application Insights when configured.

If APPLICATIONINSIGHTS_CONNECTION_STRING is set and the `azure` extra is installed, spans go to
Application Insights. Otherwise every call here is a no-op, so tests and local runs need nothing.
Span attributes follow the OpenTelemetry GenAI semantic conventions (gen_ai.*). Question text is
never recorded — only lengths, counts, statuses and token usage.
"""
from __future__ import annotations

import contextlib
import logging
import os

log = logging.getLogger("copilot.telemetry")
_tracer = None


def setup() -> bool:
    """Configure export once. Returns True when tracing is active."""
    global _tracer
    if _tracer is not None:
        return True
    conn = os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING")
    if not conn:
        return False
    try:
        from azure.monitor.opentelemetry import configure_azure_monitor
        from opentelemetry import trace
    except ImportError:
        log.warning("APPLICATIONINSIGHTS_CONNECTION_STRING set but the 'azure' extra is not installed; tracing off")
        return False
    configure_azure_monitor(connection_string=conn)
    # get_tracer exists at runtime; opentelemetry-api's lazy exports hide it from mypy when the package is installed.
    _tracer = trace.get_tracer("compliance-copilot")  # type: ignore[attr-defined, unused-ignore]
    return True


@contextlib.contextmanager
def span(name: str, **attributes):
    """Context manager yielding a span (or None when tracing is off)."""
    if _tracer is None:
        yield None
        return
    with _tracer.start_as_current_span(name) as s:
        for k, v in attributes.items():
            if v is not None:
                s.set_attribute(k, v)
        yield s


def set_attrs(s, **attributes) -> None:
    if s is None:
        return
    for k, v in attributes.items():
        if v is not None:
            s.set_attribute(k, v)
