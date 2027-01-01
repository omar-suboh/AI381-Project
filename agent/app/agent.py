"""The tool-calling loop: LLM -> (tool -> LLM)* -> answer."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

from .llm import LLMReply
from .tools import ToolArgumentError
from .tracing import set_attributes, span

SYSTEM_PROMPT = """You are a customer-retention assistant for a telecom company.
You can call the tool predict_churn, which runs the company's trained churn model.

Rules:
- When the user describes a customer and asks about churn risk, call predict_churn.
  Never guess the probability yourself.
- The tool needs: tenure_months, monthly_charges, contract
  (month-to-month, one-year or two-year), internet_service (fiber, dsl or none)
  and support_calls. If any is missing, ask the user for it instead of inventing it.
- After the tool returns, state the prediction and the probability as a percentage,
  then give one or two short, practical retention suggestions.
- If the tool returns an error, explain it plainly.
- Reply in the same language as the user (Arabic or English). Keep answers short."""


class ChatModel(Protocol):
    model: str

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMReply: ...


class Tool(Protocol):
    name: str
    spec: dict[str, Any]

    def __call__(self, raw_args: dict[str, Any] | str) -> dict[str, Any]: ...


@dataclass
class ToolCallRecord:
    name: str
    arguments: Any
    result: dict[str, Any] | None = None
    error: str | None = None
    latency_ms: float = 0.0


@dataclass
class AgentResult:
    answer: str
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    steps: int = 0


# Observer callbacks let main.py record Prometheus metrics without this
# module depending on prometheus_client.
OnLLM = Callable[[LLMReply, float], None]
OnTool = Callable[[ToolCallRecord], None]


def run_agent(user_message: str, llm: ChatModel, tools: list[Tool], *, max_steps: int = 3,
              on_llm: OnLLM | None = None, on_tool: OnTool | None = None) -> AgentResult:
    registry = {tool.name: tool for tool in tools}
    specs = [tool.spec for tool in tools]
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_message},
    ]
    result = AgentResult(answer="")

    for step in range(1, max_steps + 1):
        result.steps = step
        with span("llm.chat", **{"llm.model": llm.model, "agent.step": step}) as s:
            started = time.perf_counter()
            reply = llm.chat(messages, specs)
            elapsed = time.perf_counter() - started
            set_attributes(s, **{
                "llm.prompt_tokens": reply.prompt_tokens,
                "llm.completion_tokens": reply.completion_tokens,
                "llm.tool_calls": len(reply.tool_calls),
            })
        result.prompt_tokens += reply.prompt_tokens
        result.completion_tokens += reply.completion_tokens
        if on_llm:
            on_llm(reply, elapsed)

        if not reply.tool_calls:
            result.answer = reply.content.strip()
            return result

        messages.append({
            "role": "assistant",
            "content": reply.content,
            "tool_calls": reply.tool_calls,
        })
        for call in reply.tool_calls:
            record = _run_tool(call, registry)
            result.tool_calls.append(record)
            if on_tool:
                on_tool(record)
            payload = record.result if record.error is None else {"error": record.error}
            messages.append({
                "role": "tool",
                "tool_name": record.name,
                "content": json.dumps(payload),
            })

    # The model kept asking for tools: answer from the last tool result.
    result.answer = _fallback_answer(result.tool_calls)
    return result


def _run_tool(call: dict[str, Any], registry: dict[str, Tool]) -> ToolCallRecord:
    function = call.get("function", {}) or {}
    name = function.get("name", "")
    record = ToolCallRecord(name=name, arguments=function.get("arguments", {}))
    tool = registry.get(name)

    with span("tool.call", **{"tool.name": name}) as s:
        started = time.perf_counter()
        if tool is None:
            record.error = f"unknown tool: {name}"
        else:
            try:
                record.result = tool(record.arguments)
            except ToolArgumentError as exc:
                record.error = f"invalid arguments: {exc}"
            except Exception as exc:  # network/HTTP errors from the churn API
                record.error = f"tool failed: {exc.__class__.__name__}: {exc}"
        record.latency_ms = (time.perf_counter() - started) * 1000
        set_attributes(s, **{
            "tool.status": "error" if record.error else "ok",
            "tool.error": record.error,
            "tool.latency_ms": round(record.latency_ms, 1),
        })
    return record


def _fallback_answer(calls: list[ToolCallRecord]) -> str:
    for call in reversed(calls):
        if call.result and "probability" in call.result:
            pct = round(float(call.result["probability"]) * 100)
            label = "likely to churn" if call.result.get("prediction") == 1 else "not likely to churn"
            return f"The model predicts this customer is {label} (churn probability {pct}%)."
    return "Sorry, I could not complete the request. Please try again."
