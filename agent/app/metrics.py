"""Prometheus metrics for the Grafana dashboard (golden signals + tokens)."""
from prometheus_client import Counter, Histogram

REQUESTS = Counter(
    "agent_requests_total", "Chat requests by outcome", ["status"]  # ok|blocked|llm_error|error
)
REQUEST_LATENCY = Histogram(
    "agent_request_duration_seconds", "End-to-end /chat latency",
    buckets=(0.5, 1, 2, 5, 10, 20, 30, 60, 120),
)
LLM_LATENCY = Histogram(
    "agent_llm_call_duration_seconds", "Latency of one LLM call",
    buckets=(0.25, 0.5, 1, 2, 5, 10, 20, 30, 60),
)
TOKENS = Counter("agent_llm_tokens_total", "LLM tokens", ["type"])  # prompt|completion
TOOL_CALLS = Counter("agent_tool_calls_total", "Tool calls", ["tool", "status"])
TOOL_LATENCY = Histogram(
    "agent_tool_call_duration_seconds", "Tool call latency", ["tool"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5),
)
GUARDRAIL_BLOCKS = Counter("agent_guardrail_blocks_total", "Blocked inputs", ["reason"])
