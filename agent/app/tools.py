"""The Part 1 churn model, exposed to the LLM as a tool.

The LLM only proposes arguments. They are validated and normalised here
before anything is sent to the churn API, so a small model that writes
"monthly" or "fibre" still produces a valid request.
"""
from __future__ import annotations

import json
from typing import Any, Callable

PREDICT_CHURN_SPEC: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "predict_churn",
        "description": (
            "Predict whether a telecom customer will churn (leave), using the "
            "team's trained churn model. Call it whenever the user describes a "
            "customer and asks about churn risk."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "tenure_months": {"type": "integer", "description": "Months as a customer (>= 0)"},
                "monthly_charges": {"type": "number", "description": "Monthly bill (>= 0)"},
                "contract": {"type": "string", "enum": ["month-to-month", "one-year", "two-year"]},
                "internet_service": {"type": "string", "enum": ["fiber", "dsl", "none"]},
                "support_calls": {"type": "integer", "description": "Support calls made (>= 0)"},
            },
            "required": [
                "tenure_months", "monthly_charges", "contract",
                "internet_service", "support_calls",
            ],
        },
    },
}

_CONTRACT_ALIASES = {
    "month-to-month": "month-to-month", "month to month": "month-to-month",
    "monthly": "month-to-month", "month": "month-to-month",
    "one-year": "one-year", "one year": "one-year", "1 year": "one-year",
    "1-year": "one-year", "yearly": "one-year", "annual": "one-year",
    "two-year": "two-year", "two year": "two-year", "2 year": "two-year", "2-year": "two-year",
    "شهري": "month-to-month", "شهرية": "month-to-month",
    "سنوي": "one-year", "سنة": "one-year", "سنة واحدة": "one-year",
    "سنتين": "two-year", "سنتان": "two-year",
}
_INTERNET_ALIASES = {
    "fiber": "fiber", "fibre": "fiber", "fiber optic": "fiber", "fiber-optic": "fiber",
    "dsl": "dsl", "none": "none", "no": "none", "no internet": "none",
    "فايبر": "fiber", "ألياف": "fiber", "الياف": "fiber", "ألياف ضوئية": "fiber",
    "بدون": "none", "لا يوجد": "none", "ما في": "none",
}


class ToolArgumentError(ValueError):
    """The LLM produced arguments the churn model cannot accept."""


def normalise_churn_args(raw: dict[str, Any] | str) -> dict[str, Any]:
    if isinstance(raw, str):  # some models return arguments as a JSON string
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ToolArgumentError(f"arguments are not valid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise ToolArgumentError("arguments must be an object")

    missing = [k for k in PREDICT_CHURN_SPEC["function"]["parameters"]["required"] if k not in raw]
    if missing:
        raise ToolArgumentError(f"missing fields: {missing}")

    def number(name: str, cast):
        try:
            value = cast(float(raw[name]))
        except (TypeError, ValueError) as exc:
            raise ToolArgumentError(f"{name} must be a number") from exc
        if value < 0:
            raise ToolArgumentError(f"{name} must be >= 0")
        return value

    contract = _CONTRACT_ALIASES.get(str(raw["contract"]).strip().lower())
    if contract is None:
        raise ToolArgumentError(f"unknown contract: {raw['contract']!r}")
    internet = _INTERNET_ALIASES.get(str(raw["internet_service"]).strip().lower())
    if internet is None:
        raise ToolArgumentError(f"unknown internet_service: {raw['internet_service']!r}")

    return {
        "tenure_months": number("tenure_months", int),
        "monthly_charges": number("monthly_charges", float),
        "contract": contract,
        "internet_service": internet,
        "support_calls": number("support_calls", int),
    }


class ChurnTool:
    """Calls POST {churn_api_url}/predict. `post` is injectable for tests."""

    name = "predict_churn"
    spec = PREDICT_CHURN_SPEC

    def __init__(self, base_url: str, timeout_s: float = 10.0,
                 post: Callable[[str, dict, float], dict] | None = None):
        self.url = base_url.rstrip("/") + "/predict"
        self.timeout_s = timeout_s
        self._post = post or _httpx_post

    def __call__(self, raw_args: dict[str, Any] | str) -> dict[str, Any]:
        args = normalise_churn_args(raw_args)
        result = self._post(self.url, args, self.timeout_s)

        probability = float(
            result.get("churn_probability", result.get("probability"))
        )

        prediction = result.get("prediction")
        if prediction is None:
            prediction = int(probability >= 0.5)

        return {
            "input": args,
            **result,
            "probability": probability,
            "prediction": int(prediction),
        }


def _httpx_post(url: str, payload: dict, timeout_s: float) -> dict:
    import httpx

    response = httpx.post(url, json=payload, timeout=timeout_s)
    response.raise_for_status()
    return response.json()
