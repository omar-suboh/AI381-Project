"""Churn agent API: an LLM that answers churn questions using the Part 1 model."""
from __future__ import annotations

import time
from typing import Any

from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field

from . import metrics
from .agent import ToolCallRecord, run_agent
from .config import settings
from .guardrails import check_input
from .llm import LLMError, LLMReply, OllamaClient
from .tools import ChurnTool
from .tracing import configure_tracing, current_trace_id, span

class UTF8JSONResponse(JSONResponse):
    # Some clients (Windows PowerShell 5.1) mis-decode Arabic without an explicit charset.
    media_type = "application/json; charset=utf-8"


app = FastAPI(title="Churn Agent", version="1.0.0", default_response_class=UTF8JSONResponse)
@app.on_event("startup")
def startup_tracing():
    configure_tracing()
app.state.llm = OllamaClient(
    settings.ollama_url, settings.model,
    temperature=settings.temperature,
    max_output_tokens=settings.max_output_tokens,
    timeout_s=settings.llm_timeout_s,
)
app.state.tools = [ChurnTool(settings.churn_api_url, timeout_s=settings.tool_timeout_s)]


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, examples=["Will a customer with a month-to-month "
                                                 "contract, 12 months tenure, fiber, $85/month "
                                                 "and 4 support calls churn?"])


class ToolCallOut(BaseModel):
    name: str
    arguments: Any
    result: dict[str, Any] | None = None
    error: str | None = None
    latency_ms: float


class Usage(BaseModel):
    prompt_tokens: int
    completion_tokens: int


class ChatResponse(BaseModel):
    answer: str
    tool_calls: list[ToolCallOut]
    model: str
    usage: Usage
    latency_ms: float
    trace_id: str | None = None


def _record_llm(reply: LLMReply, seconds: float) -> None:
    metrics.LLM_LATENCY.observe(seconds)
    metrics.TOKENS.labels("prompt").inc(reply.prompt_tokens)
    metrics.TOKENS.labels("completion").inc(reply.completion_tokens)


def _record_tool(record: ToolCallRecord) -> None:
    status = "error" if record.error else "ok"
    metrics.TOOL_CALLS.labels(record.name or "unknown", status).inc()
    metrics.TOOL_LATENCY.labels(record.name or "unknown").observe(record.latency_ms / 1000)


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    started = time.perf_counter()
    with span("agent.chat", **{"input.chars": len(request.message)}):
        guard = check_input(request.message, settings.max_input_chars)
        if not guard.allowed:
            metrics.REQUESTS.labels("blocked").inc()
            metrics.GUARDRAIL_BLOCKS.labels(guard.reason).inc()
            raise HTTPException(status_code=400, detail=guard.reason)

        llm = app.state.llm
        try:
            result = run_agent(
                guard.text, llm, app.state.tools, max_steps=settings.max_steps,
                on_llm=_record_llm, on_tool=_record_tool,
            )
        except LLMError as exc:
            metrics.REQUESTS.labels("llm_error").inc()
            raise HTTPException(status_code=503, detail="LLM unavailable") from exc
        except Exception:
            metrics.REQUESTS.labels("error").inc()
            raise

        elapsed = time.perf_counter() - started
        metrics.REQUESTS.labels("ok").inc()
        metrics.REQUEST_LATENCY.observe(elapsed)
        return ChatResponse(
            answer=result.answer,
            tool_calls=[ToolCallOut(**vars(c)) for c in result.tool_calls],
            model=llm.model,
            usage=Usage(prompt_tokens=result.prompt_tokens,
                        completion_tokens=result.completion_tokens),
            latency_ms=round(elapsed * 1000, 1),
            trace_id=current_trace_id(),
        )


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness: the process is up. Cheap on purpose (no LLM call)."""
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, str]:
    """Readiness: Ollama answers and the model is pulled."""
    if not app.state.llm.is_ready():
        raise HTTPException(status_code=503, detail="LLM not ready")
    return {"status": "ready", "model": app.state.llm.model}


@app.get("/metrics")
def prometheus_metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
