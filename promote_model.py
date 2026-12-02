"""Promotion gate: promote a registered model version to "production" only if
it passes the rules in src/ml/gate.py.

  python promote_model.py                 # version from artifacts/run_info.json
  python promote_model.py --version 3     # gate a specific version

On PASS: the version gets alias "production" (the old champion gets
"previous", for rollback) and tag gate_status=passed. Exit code 0.
On FAIL: tag gate_status=failed, production is left untouched. Exit code 1,
which fails the CI job and blocks the image build/push.

Rollback:  python promote_model.py --rollback
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import mlflow
import pandas as pd
from mlflow.exceptions import MlflowException
from mlflow.tracking import MlflowClient

from src.ml.gate import Check, GateConfig, evaluate_gate

ROOT = Path(__file__).resolve().parent
ARTIFACTS = ROOT / "artifacts"
SAMPLE_REQUEST = ROOT / "sample_request.json"
PROD_ALIAS = "production"
PREV_ALIAS = "previous"


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="MLflow promotion gate")
    p.add_argument("--model-name", default=os.getenv("MLFLOW_MODEL_NAME", "churn-model"))
    p.add_argument("--version", help="model version to gate (default: last training run)")
    p.add_argument("--rollback", action="store_true",
                   help="point 'production' back to the 'previous' version")
    return p.parse_args(argv)


def get_alias(client, name, alias):
    try:
        return client.get_model_version_by_alias(name, alias)
    except MlflowException:
        return None


def candidate_version(args) -> str:
    if args.version:
        return str(args.version)
    run_info = ARTIFACTS / "run_info.json"
    if not run_info.exists():
        sys.exit("No --version given and artifacts/run_info.json not found. "
                 "Run `python train_model.py` with MLflow installed first.")
    return json.loads(run_info.read_text())["version"]


def smoke_test(name: str, version: str) -> Check:
    """Load the registered model exactly as a consumer would and predict once."""
    try:
        model = mlflow.sklearn.load_model(f"models:/{name}/{version}")
        df = pd.DataFrame([json.loads(SAMPLE_REQUEST.read_text())])
        pred = int(model.predict(df)[0])
        proba = float(model.predict_proba(df)[0][1])
        ok = pred in (0, 1) and 0.0 <= proba <= 1.0
        return Check("smoke_test", ok, f"sample_request -> prediction={pred}, probability={proba:.3f}")
    except Exception as exc:  # any load/predict error must block promotion
        return Check("smoke_test", False, f"model failed to load/predict: {exc}")


def write_report(report: dict) -> None:
    ARTIFACTS.mkdir(exist_ok=True)
    (ARTIFACTS / "gate_report.json").write_text(json.dumps(report, indent=2))

    lines = [
        f"## MLflow promotion gate: {'✅ PASSED' if report['passed'] else '❌ FAILED'}",
        f"Model `{report['model_name']}` v{report['candidate_version']} "
        f"(production before: {report['production_version_before'] or 'none'})",
        "",
        "| Check | Result | Detail |",
        "|---|---|---|",
    ]
    for c in report["checks"]:
        lines.append(f"| {c['name']} | {'pass' if c['passed'] else 'FAIL'} | {c['detail']} |")
    text = "\n".join(lines)
    print(text)

    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")


def rollback(client, name) -> int:
    prev = get_alias(client, name, PREV_ALIAS)
    if prev is None:
        print("No 'previous' version to roll back to.")
        return 1
    current = get_alias(client, name, PROD_ALIAS)
    client.set_registered_model_alias(name, PROD_ALIAS, prev.version)
    if current is not None:
        client.set_registered_model_alias(name, PREV_ALIAS, current.version)
    print(f"Rolled back: production -> v{prev.version}")
    return 0


def main(argv=None) -> int:
    args = parse_args(argv)
    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "sqlite:///mlflow.db"))
    client = MlflowClient()
    name = args.model_name

    if args.rollback:
        return rollback(client, name)

    version = candidate_version(args)
    candidate = client.get_model_version(name, version)
    candidate_metrics = client.get_run(candidate.run_id).data.metrics

    champion = get_alias(client, name, PROD_ALIAS)
    if champion is not None and champion.version == candidate.version:
        print(f"v{version} is already in production - nothing to do.")
        return 0
    champion_metrics = client.get_run(champion.run_id).data.metrics if champion else None

    config = GateConfig.from_env()
    result = evaluate_gate(candidate_metrics, champion_metrics, config)
    result.checks.append(smoke_test(name, version))
    passed = result.passed

    status = "passed" if passed else "failed"
    client.set_model_version_tag(name, version, "gate_status", status)
    client.set_tag(candidate.run_id, "gate_status", status)
    if not passed:
        reasons = "; ".join(c.name for c in result.failures)
        client.set_model_version_tag(name, version, "gate_failed_checks", reasons)

    if passed:
        if champion is not None:
            client.set_registered_model_alias(name, PREV_ALIAS, champion.version)
        client.set_registered_model_alias(name, PROD_ALIAS, version)

    write_report({
        "model_name": name,
        "candidate_version": version,
        "production_version_before": champion.version if champion else None,
        "config": config.__dict__,
        **result.to_dict(),
    })
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
