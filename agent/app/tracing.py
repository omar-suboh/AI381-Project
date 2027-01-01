"""Tracing hook for LLM and tool calls.

Uses the OpenTelemetry *API* only. With no SDK configured every span is a
no-op, so the agent runs anywhere. Tracing is switched on by installing and
configuring the OpenTelemetry SDK + an exporter (e.g. OTLP to Jaeger/Tempo)
at startup - that part belongs to the tracing work (Member 3); the spans and
attributes below are already in place.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

try:
    from opentelemetry import trace as _otel_trace

    _tracer = _otel_trace.get_tracer("churn-agent")
except ImportError:  # pragma: no cover - keeps local runs dependency-free
    _otel_trace = None
    _tracer = None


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
