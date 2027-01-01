"""Scripted stand-ins for Ollama and the churn API, so tests run offline."""
from app.llm import LLMError, LLMReply
from app.tools import ChurnTool

CUSTOMER = {
    "tenure_months": 12, "monthly_charges": 85.5, "contract": "month-to-month",
    "internet_service": "fiber", "support_calls": 4,
}


def tool_call(args, name="predict_churn"):
    return {"function": {"name": name, "arguments": args}}


class ScriptedLLM:
    """Returns the queued replies in order and records what it was sent."""

    model = "fake-llm"

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def chat(self, messages, tools):
        self.calls.append({"messages": [dict(m) for m in messages], "tools": tools})
        if not self.replies:
            raise AssertionError("LLM called more times than scripted")
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def is_ready(self):
        return True


class ExtractingLLM(ScriptedLLM):
    """ScriptedLLM that also supports the structured-output fallback."""

    def __init__(self, extracted, *replies):
        super().__init__(*replies)
        self.extracted = extracted
        self.extract_calls = 0

    def extract(self, text, schema):
        self.extract_calls += 1
        return self.extracted, reply('{"json": true}', prompt=30, completion=20)


def reply(content="", tool_calls=None, prompt=50, completion=10):
    return LLMReply(content=content, tool_calls=tool_calls or [],
                    prompt_tokens=prompt, completion_tokens=completion)


def churn_tool(prediction=1, probability=0.8, fail=None):
    sent = []

    def post(url, payload, timeout):
        sent.append(payload)
        if fail:
            raise fail
        return {"prediction": prediction, "probability": probability}

    tool = ChurnTool("http://churn-api:8000", post=post)
    tool.sent = sent
    return tool


__all__ = ["CUSTOMER", "ExtractingLLM", "LLMError", "ScriptedLLM", "churn_tool", "reply", "tool_call"]
