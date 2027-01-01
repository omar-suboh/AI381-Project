"""Runtime settings, read from environment variables (set in k8s/agent.yaml)."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    ollama_url: str = os.getenv("OLLAMA_URL", "http://ollama:11434")
    model: str = os.getenv("LLM_MODEL", "qwen2.5:1.5b")
    churn_api_url: str = os.getenv("CHURN_API_URL", "http://churn-api:8000")
    # Generation limits keep CPU latency and token cost bounded.
    max_output_tokens: int = int(os.getenv("LLM_MAX_OUTPUT_TOKENS", "256"))
    temperature: float = float(os.getenv("LLM_TEMPERATURE", "0"))
    llm_timeout_s: float = float(os.getenv("LLM_TIMEOUT_SECONDS", "120"))
    tool_timeout_s: float = float(os.getenv("TOOL_TIMEOUT_SECONDS", "10"))
    # Max LLM round-trips per request (tool call + final answer = 2).
    max_steps: int = int(os.getenv("AGENT_MAX_STEPS", "3"))
    max_input_chars: int = int(os.getenv("MAX_INPUT_CHARS", "2000"))


settings = Settings()
