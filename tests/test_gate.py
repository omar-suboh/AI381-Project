import json
from pathlib import Path

import pytest

from src.ml.gate import GateConfig, evaluate_gate

ROOT = Path(__file__).resolve().parents[1]

GOOD = {"roc_auc": 0.80, "f1": 0.55, "accuracy": 0.78}
CONFIG = GateConfig(min_roc_auc=0.70, min_f1=0.35, max_regression=0.01)


def test_first_model_passes_when_above_thresholds():
    result = evaluate_gate(GOOD, champion=None, config=CONFIG)
    assert result.passed
    assert not result.failures


def test_low_roc_auc_is_rejected():
    result = evaluate_gate({**GOOD, "roc_auc": 0.60}, config=CONFIG)
    assert not result.passed
    assert [c.name for c in result.failures] == ["min_roc_auc"]


def test_low_f1_is_rejected():
    result = evaluate_gate({**GOOD, "f1": 0.10}, config=CONFIG)
    assert not result.passed
    assert [c.name for c in result.failures] == ["min_f1"]


def test_missing_metric_is_rejected():
    result = evaluate_gate({"accuracy": 0.9}, config=CONFIG)
    assert not result.passed
    assert result.failures[0].name == "metrics_present"


def test_regression_against_production_is_rejected():
    champion = {"roc_auc": 0.85, "f1": 0.60}
    result = evaluate_gate(GOOD, champion=champion, config=CONFIG)  # 0.80 < 0.85 - 0.01
    assert not result.passed
    assert [c.name for c in result.failures] == ["no_regression"]


def test_small_drop_within_tolerance_passes():
    champion = {"roc_auc": 0.805, "f1": 0.55}
    assert evaluate_gate(GOOD, champion=champion, config=CONFIG).passed


def test_better_than_production_passes():
    champion = {"roc_auc": 0.75, "f1": 0.40}
    assert evaluate_gate(GOOD, champion=champion, config=CONFIG).passed


def test_config_from_env(monkeypatch):
    monkeypatch.setenv("GATE_MIN_ROC_AUC", "0.9")
    monkeypatch.setenv("GATE_MAX_REGRESSION", "0")
    cfg = GateConfig.from_env()
    assert cfg.min_roc_auc == 0.9
    assert cfg.max_regression == 0.0
    assert cfg.min_f1 == GateConfig().min_f1
    assert not evaluate_gate(GOOD, config=cfg).passed


def test_current_trained_model_passes_gate():
    """The model the API serves (trained by conftest) must clear the quality bar."""
    metrics_file = ROOT / "artifacts" / "metrics.json"
    if not metrics_file.exists():
        pytest.skip("metrics.json not produced by this training run")
    metrics = json.loads(metrics_file.read_text())
    result = evaluate_gate(metrics, config=GateConfig())
    assert result.passed, [c.detail for c in result.failures]
