"""Thin client for Ollama's /api/chat with tool calling."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class LLMError(RuntimeError):
    """The LLM server could not be reached or returned an error."""


@dataclass
class LLMReply:
    content: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    raw_message: dict[str, Any] = field(default_factory=dict)


class OllamaClient:
    def __init__(self, base_url: str, model: str, *, temperature: float = 0.0,
                 max_output_tokens: int = 256, timeout_s: float = 120.0):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.temperature = temperature
        self.max_output_tokens = max_output_tokens
        self.timeout_s = timeout_s

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMReply:
        import httpx

        payload = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "stream": False,
            "keep_alive": "30m",  # keep weights in RAM between requests
            "options": {"temperature": self.temperature, "num_predict": self.max_output_tokens},
        }
        try:
            response = httpx.post(f"{self.base_url}/api/chat", json=payload, timeout=self.timeout_s)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise LLMError(f"Ollama request failed: {exc}") from exc

        data = response.json()
        message = data.get("message", {}) or {}
        return LLMReply(
            content=message.get("content", "") or "",
            tool_calls=message.get("tool_calls") or [],
            prompt_tokens=int(data.get("prompt_eval_count", 0) or 0),
            completion_tokens=int(data.get("eval_count", 0) or 0),
            raw_message=message,
        )

    def extract(self, text: str, schema: dict[str, Any]) -> tuple[dict[str, Any] | None, LLMReply]:
        """Structured output: ask for JSON that matches `schema` (Ollama `format`).

        Much easier for a small model than free-form tool calling, so the agent
        uses it as a fallback when the model skips the tool.
        """
        import json

        import httpx

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": (
                    "Extract the customer's details from the user's message as JSON. "
                    "The message may be in Arabic or English. Use null for any value "
                    "that is not stated. Never invent values. Contract: monthly / "
                    "شهري = month-to-month, yearly / سنوي = one-year, two years / "
                    "سنتين = two-year. Internet: fiber / فايبر / ألياف = fiber, "
                    "DSL = dsl, no internet = none.")},
                {"role": "user", "content": text},
            ],
            "format": schema,
            "stream": False,
            "keep_alive": "30m",
            "options": {"temperature": 0, "num_predict": 128},
        }
        try:
            response = httpx.post(f"{self.base_url}/api/chat", json=payload, timeout=self.timeout_s)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise LLMError(f"Ollama request failed: {exc}") from exc

        data = response.json()
        content = (data.get("message") or {}).get("content", "") or ""
        reply = LLMReply(
            content=content,
            prompt_tokens=int(data.get("prompt_eval_count", 0) or 0),
            completion_tokens=int(data.get("eval_count", 0) or 0),
        )
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            return None, reply
        return (parsed if isinstance(parsed, dict) else None), reply

    def is_ready(self) -> bool:
        """True when Ollama answers and the configured model is pulled."""
        import httpx

        try:
            tags = httpx.get(f"{self.base_url}/api/tags", timeout=3).json()
        except (httpx.HTTPError, ValueError):
            return False
        names = {m.get("name") for m in tags.get("models", [])}
        return self.model in names or f"{self.model}:latest" in names
