"""Promotion gate: decides whether a candidate model may replace production.

Pure Python on purpose (no MLflow import) so the rules can be unit-tested
quickly in CI. promote_model.py feeds it metrics read from MLflow.

Rules
-----
1. Every required metric must be present on the candidate run.
2. Absolute quality bar: roc_auc >= min_roc_auc and f1 >= min_f1.
3. No regression: if a production (champion) model exists, the candidate's
   primary metric may not drop more than ``max_regression`` below it.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class GateConfig:
    min_roc_auc: float = 0.70
    min_f1: float = 0.35
    primary_metric: str = "roc_auc"
    max_regression: float = 0.01

    @classmethod
    def from_env(cls) -> "GateConfig":
        """Allow CI / a demo to tighten or loosen thresholds without code changes."""
        default = cls()
        return cls(
            min_roc_auc=float(os.getenv("GATE_MIN_ROC_AUC", default.min_roc_auc)),
            min_f1=float(os.getenv("GATE_MIN_F1", default.min_f1)),
            primary_metric=os.getenv("GATE_PRIMARY_METRIC", default.primary_metric),
            max_regression=float(os.getenv("GATE_MAX_REGRESSION", default.max_regression)),
        )


@dataclass
class Check:
    name: str
    passed: bool
    detail: str


@dataclass
class GateResult:
    checks: list[Check] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return bool(self.checks) and all(c.passed for c in self.checks)

    @property
    def failures(self) -> list[Check]:
        return [c for c in self.checks if not c.passed]

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "checks": [c.__dict__ for c in self.checks],
        }


def evaluate_gate(
    candidate: dict[str, float],
    champion: dict[str, float] | None = None,
    config: GateConfig | None = None,
) -> GateResult:
    config = config or GateConfig()
    result = GateResult()

    required = {"roc_auc", "f1", config.primary_metric}
    missing = sorted(m for m in required if m not in candidate)
    if missing:
        result.checks.append(
            Check("metrics_present", False, f"candidate is missing metrics: {missing}")
        )
        return result
    result.checks.append(Check("metrics_present", True, "all required metrics logged"))

    roc_auc = candidate["roc_auc"]
    result.checks.append(Check(
        "min_roc_auc",
        roc_auc >= config.min_roc_auc,
        f"roc_auc={roc_auc:.4f} (threshold >= {config.min_roc_auc:.4f})",
    ))

    f1 = candidate["f1"]
    result.checks.append(Check(
        "min_f1",
        f1 >= config.min_f1,
        f"f1={f1:.4f} (threshold >= {config.min_f1:.4f})",
    ))

    metric = config.primary_metric
    if champion is None or metric not in champion:
        result.checks.append(Check(
            "no_regression", True, "no production model yet - first promotion"
        ))
    else:
        floor = champion[metric] - config.max_regression
        result.checks.append(Check(
            "no_regression",
            candidate[metric] >= floor,
            f"{metric}: candidate={candidate[metric]:.4f} vs "
            f"production={champion[metric]:.4f} (must be >= {floor:.4f})",
        ))

    return result
