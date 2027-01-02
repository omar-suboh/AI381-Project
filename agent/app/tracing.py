
"""OpenTelemetry tracing for the churn agent."""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Any, Iterator

try:
    from opentelemetry import trace as _otel_trace
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
        OTLPSpanExporter,
    )

    _tracer = _otel_trace.get_tracer("churn-agent")
except ImportError:
    _otel_trace = None
    _tracer = None


def configure_tracing() -> None:
    """Enable OTLP tracing when an exporter endpoint is configured."""

    if _otel_trace is None:
        return

    endpoint = (
        os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
        or os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    )

    if not endpoint:
        return

    provider = TracerProvider(
        resource=Resource.create({"service.name": "churn-agent"})
    )

    exporter = OTLPSpanExporter()
    provider.add_span_processor(BatchSpanProcessor(exporter))

    _otel_trace.set_tracer_provider(provider)


@contextmanager
def span(name: str, **attributes: Any) -> Iterator[Any]:
    if _tracer is None:
        yield None
        return

    with _tracer.start_as_current_span(name) as current:
        for key, value in attributes.items():
            if value is not None:
                current.set_attribute(key, value)
        yield current


def set_attributes(current: Any, **attributes: Any) -> None:
    if current is None:
        return

    for key, value in attributes.items():
        if value is not None:
            current.set_attribute(key, value)


def current_trace_id() -> str | None:
    if _otel_trace is None:
        return None

    ctx = _otel_trace.get_current_span().get_span_context()
    return format(ctx.trace_id, "032x") if ctx.is_valid else None
