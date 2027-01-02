"""The tool-calling loop: LLM -> (tool -> LLM)* -> answer."""
from __future__ import annotations

import json
import re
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


# Small models sometimes answer a churn question without calling the tool and
# invent a number. These patterns drive one reminder and a final safety check.
CHURN_INTENT = re.compile(
    r"churn|leave|cancel|quit|retention|risk|يترك|يغادر|تسرب|إلغاء|يلغي",
    re.IGNORECASE,
)
NUMBER_CLAIM = re.compile(
    r"\d+(?:\.\d+)?\s*%|probability|likelihood|احتمال|نسبة",
    re.IGNORECASE,
)
ARABIC = re.compile(r"[\u0600-\u06FF]")

TOOL_REMINDER = (
    "You did not call predict_churn. Call it now with the customer's details from "
    "my message. If any required value is missing, ask me for it. Do not estimate "
    "the probability yourself."
)
NEEDS_DETAILS_EN = (
    "I can only give a churn prediction from the churn model. Please give the "
    "customer's tenure (months), monthly charges, contract (month-to-month, "
    "one-year or two-year), internet service (fiber, dsl or none) and number of "
    "support calls."
)
NEEDS_DETAILS_AR = (
    "أقدر أعطي توقع churn بس من موديل الـ churn. رجاءً اعطيني: مدة الاشتراك "
    "بالأشهر، الفاتورة الشهرية، نوع العقد (month-to-month أو one-year أو two-year)، "
    "نوع الإنترنت (fiber أو dsl أو none)، وعدد مكالمات الدعم."
)


# Schema for the structured-output fallback. Every field may be null so the
# model is not forced to invent a value that the user did not give.
EXTRACT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "tenure_months": {"type": ["integer", "null"]},
        "monthly_charges": {"type": ["number", "null"]},
        "contract": {"type": ["string", "null"],
                     "enum": ["month-to-month", "one-year", "two-year", None]},
        "internet_service": {"type": ["string", "null"], "enum": ["fiber", "dsl", "none", None]},
        "support_calls": {"type": ["integer", "null"]},
    },
    "required": ["tenure_months", "monthly_charges", "contract",
                 "internet_service", "support_calls"],
}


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


# The model may only use details that the user actually gave.
STATED = {
    "month-to-month": r"month[- ]to[- ]month|monthly(?! (charge|bill|fee|payment))|شهري",
    "one-year": r"(one|1)[- ]year|yearly|annual|سنوي|سنة",
    "two-year": r"(two|2)[- ]year|سنتين|سنتان",
    "fiber": r"fib(er|re)|فايبر|ألياف|الياف",
    "dsl": r"dsl",
    "none": r"no internet|without internet|بدون|لا يوجد|ما في",
}


def _all_stated(args: dict[str, Any], message: str) -> bool:
    text = message.lower()
    numbers = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)}
    if re.search(r"\bno\b|zero|بدون|ولا", text):
        numbers.add(0.0)
    return (all(float(args[k]) in numbers
                for k in ("tenure_months", "monthly_charges", "support_calls"))
            and all(re.search(STATED[args[k]], text)
                    for k in ("contract", "internet_service")))


def run_agent(user_message: str, llm: ChatModel, tools: list[Tool], *, max_steps: int = 3,
              on_llm: OnLLM | None = None, on_tool: OnTool | None = None) -> AgentResult:
    registry = {tool.name: tool for tool in tools}
    specs = [tool.spec for tool in tools]
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_message},
    ]
    result = AgentResult(answer="")
    # A churn question that includes numbers is asking for a prediction.
    wants_prediction = (bool(CHURN_INTENT.search(user_message))
                        and bool(re.search(r"\d", user_message))
                        and "predict_churn" in registry)
    reminded = False

    for step in range(1, max_steps + 1):
        result.steps = step
        with span("llm.chat", **{"llm.model": llm.model, "agent.step": step}) as s:
            started = time.perf_counter()
            reply = llm.chat(messages, specs if wants_prediction else [])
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
            grounded = any(c.name == "predict_churn" and c.result for c in result.tool_calls)
            failed = any(c.name == "predict_churn" and c.error for c in result.tool_calls)
            if wants_prediction and not grounded and not failed and not reminded \
                    and step < max_steps:
                # One reminder: the model skipped the tool on a churn question.
                reminded = True
                messages.append({"role": "assistant", "content": reply.content})
                messages.append({"role": "user", "content": TOOL_REMINDER})
                continue
            # Skipped the tool twice, or called it with bad arguments:
            # fall back to schema-constrained extraction.
            if wants_prediction and not grounded and hasattr(llm, "extract"):
                extracted = _extract_and_predict(user_message, llm, registry, messages,
                                                 specs, result, on_llm, on_tool)
                if extracted is not None:
                    result.answer = extracted
                    return result
            result.answer = _grounded_answer(reply.content.strip(), result.tool_calls, user_message)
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
            if (wants_prediction and record.result
                    and not _all_stated(record.result["input"], user_message)):
                record.result, record.error = None, "details not given by the user"

                if hasattr(llm, "extract"):
                    extracted = _extract_and_predict(
                        user_message, llm, registry, messages,
                        specs, result, on_llm, on_tool
                    )
                    if extracted is not None:
                        result.answer = extracted
                        return result

                result.answer = NEEDS_DETAILS_AR if ARABIC.search(user_message) else NEEDS_DETAILS_EN
                return result
            payload = record.result if record.error is None else {"error": record.error}
            messages.append({
                "role": "tool",
                "tool_name": record.name,
                "content": json.dumps(payload),
            })

    # The model kept asking for tools: answer from the last tool result.
    result.answer = _grounded_answer("", result.tool_calls, user_message)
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


def _extract_and_predict(user_message, llm, registry, messages, specs, result,
                         on_llm, on_tool) -> str | None:
    """Fallback: structured extraction -> churn tool -> final LLM answer.

    Returns the final answer, or None when the details are incomplete (then the
    caller asks the user for them).
    """
    with span("llm.extract", **{"llm.model": llm.model}) as s:
        started = time.perf_counter()
        args, reply = llm.extract(user_message, EXTRACT_SCHEMA)
        elapsed = time.perf_counter() - started
        set_attributes(s, **{"llm.prompt_tokens": reply.prompt_tokens,
                             "llm.completion_tokens": reply.completion_tokens,
                             "extract.ok": args is not None})
    result.prompt_tokens += reply.prompt_tokens
    result.completion_tokens += reply.completion_tokens
    if on_llm:
        on_llm(reply, elapsed)

    if not args or any(args.get(k) is None for k in EXTRACT_SCHEMA["required"]):
        return None

    call = {"function": {"name": "predict_churn", "arguments": args}}
    record = _run_tool(call, registry)
    result.tool_calls.append(record)
    if on_tool:
        on_tool(record)
    if record.error:
        return None
    if not _all_stated(record.result["input"], user_message):
        record.result, record.error = None, "details not given by the user"
        return None

    messages.append({"role": "assistant", "content": "", "tool_calls": [call]})
    messages.append({"role": "tool", "tool_name": "predict_churn",
                     "content": json.dumps(record.result)})
    with span("llm.chat", **{"llm.model": llm.model, "agent.step": "final"}) as s:
        started = time.perf_counter()
        final = llm.chat(messages, [])   # no tools: just write the answer
        elapsed = time.perf_counter() - started
        set_attributes(s, **{"llm.prompt_tokens": final.prompt_tokens,
                             "llm.completion_tokens": final.completion_tokens})
    result.prompt_tokens += final.prompt_tokens
    result.completion_tokens += final.completion_tokens
    if on_llm:
        on_llm(final, elapsed)
    return _grounded_answer(final.content.strip(), result.tool_calls, user_message)


NUMBER = re.compile(r"\d+(?:\.\d+)?")


def _grounded_answer(answer: str, calls: list[ToolCallRecord], user_message: str) -> str:
    """Never return a number that did not come from the churn model or the user."""
    arabic = bool(ARABIC.search(user_message))
    last = next((c for c in reversed(calls) if c.name == "predict_churn" and c.result), None)
    if last is None:
        if NUMBER_CLAIM.search(answer):
            return NEEDS_DETAILS_AR if arabic else NEEDS_DETAILS_EN
        return answer

    pct = round(float(last.result.get("probability", 0)) * 100)
    allowed = {float(pct), float(last.result.get("probability", 0))}
    allowed |= {float(n) for n in NUMBER.findall(user_message)}
    allowed |= {float(v) for v in (last.result.get("input") or {}).values()
                if isinstance(v, (int, float))}
    invented = [n for n in NUMBER.findall(answer) if float(n) not in allowed]
    if not answer or invented or str(pct) not in answer:
        return _template_answer(last.result, arabic)
    return answer


def _template_answer(result: dict[str, Any], arabic: bool) -> str:
    """Well-formed answer built only from the churn model's output."""
    pct = round(float(result.get("probability", 0)) * 100)
    churn = result.get("prediction") == 1
    if arabic:
        if churn:
            return (f"حسب موديل الـ churn، هذا الزبون على الأغلب رح يترك (احتمال الترك {pct}%). "
                    "اقتراح: تواصل معه لحل مشاكل الدعم، واعرض عليه عقد سنوي بسعر أفضل.")
        return (f"حسب موديل الـ churn، هذا الزبون على الأغلب ما رح يترك (احتمال الترك {pct}%). "
                "اقتراح: حافظ على جودة الخدمة وتابع رضاه بشكل دوري.")
    if churn:
        return (f"According to the churn model, this customer is likely to churn "
                f"(churn probability {pct}%). Suggestion: reach out to resolve their support "
                "issues and offer a discounted one-year contract.")
    return (f"According to the churn model, this customer is not likely to churn "
            f"(churn probability {pct}%). Suggestion: keep service quality high and check "
            "in on their satisfaction regularly.")


def _fallback_answer(calls: list[ToolCallRecord]) -> str:
    for call in reversed(calls):
        if call.result and "probability" in call.result:
            pct = round(float(call.result["probability"]) * 100)
            label = "likely to churn" if call.result.get("prediction") == 1 else "not likely to churn"
            return f"The model predicts this customer is {label} (churn probability {pct}%)."
    return "Sorry, I could not complete the request. Please try again."
