"""Train the churn model, evaluate it, and track the run in MLflow.

Outputs (always):
  artifacts/model.joblib   - model loaded by the FastAPI service
  artifacts/metrics.json   - hold-out metrics

When MLflow is installed (requirements-train.txt) and not disabled, the run's
params, metrics and model are logged, and the model is registered as a new
version of ``churn-model``. promote_model.py then decides whether that
version becomes the "production" alias.

  python train_model.py                       # default hyper-parameters
  python train_model.py --class-weight balanced --min-samples-leaf 5
  python train_model.py --no-mlflow           # Docker build / tests
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

import joblib
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "churn_v1.csv"
ARTIFACTS = ROOT / "artifacts"
MODEL_NAME = os.getenv("MLFLOW_MODEL_NAME", "churn-model")
EXPERIMENT = os.getenv("MLFLOW_EXPERIMENT_NAME", "churn-prediction")
CATEGORICAL = ["contract", "internet_service"]


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--n-estimators", type=int, default=100)
    p.add_argument("--max-depth", type=int, default=None)
    p.add_argument("--min-samples-leaf", type=int, default=1)
    p.add_argument("--class-weight", choices=["balanced"], default=None)
    p.add_argument("--random-state", type=int, default=42)
    p.add_argument("--no-mlflow", action="store_true",
                   help="skip MLflow tracking even if it is installed")
    return p.parse_args(argv)


def build_model(args) -> Pipeline:
    preprocessor = ColumnTransformer(
        transformers=[("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL)],
        remainder="passthrough",
    )
    return Pipeline([
        ("preprocessor", preprocessor),
        ("classifier", RandomForestClassifier(
            n_estimators=args.n_estimators,
            max_depth=args.max_depth,
            min_samples_leaf=args.min_samples_leaf,
            class_weight=args.class_weight,
            random_state=args.random_state,
        )),
    ])


def evaluate(model, X_test, y_test) -> dict[str, float]:
    pred = model.predict(X_test)
    proba = model.predict_proba(X_test)[:, 1]
    return {
        "accuracy": float(accuracy_score(y_test, pred)),
        "f1": float(f1_score(y_test, pred)),
        "precision": float(precision_score(y_test, pred, zero_division=0)),
        "recall": float(recall_score(y_test, pred)),
        "roc_auc": float(roc_auc_score(y_test, proba)),
    }


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_mlflow(disabled: bool):
    if disabled or os.getenv("MLFLOW_DISABLE", "").lower() in {"1", "true", "yes"}:
        return None
    try:
        import mlflow
    except ImportError:
        print("MLflow not installed - skipping tracking (pip install -r requirements-train.txt)")
        return None
    return mlflow


def log_to_mlflow(mlflow, model, params, metrics, X_train) -> dict:
    """Log the run, register the model, and return run/version info."""
    from mlflow.tracking import MlflowClient

    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "sqlite:///mlflow.db"))
    mlflow.set_experiment(EXPERIMENT)

    with mlflow.start_run() as run:
        mlflow.set_tags({
            "model_type": "RandomForestClassifier",
            "git_sha": os.getenv("GITHUB_SHA", "local"),
        })
        mlflow.log_params(params)
        mlflow.log_metrics(metrics)
        mlflow.log_artifact(str(ARTIFACTS / "metrics.json"))
        info = mlflow.sklearn.log_model(
            sk_model=model,
            name="model",
            input_example=X_train.head(5),
            registered_model_name=MODEL_NAME,
            skops_trusted_types=["sklearn.tree._tree.Tree"],
        )
        run_id = run.info.run_id

    version = getattr(info, "registered_model_version", None)
    if version is None:  # fallback for MLflow versions without this attribute
        versions = MlflowClient().search_model_versions(f"run_id='{run_id}'")
        version = max(int(v.version) for v in versions)

    return {"run_id": run_id, "model_name": MODEL_NAME, "version": str(version)}


def main(argv=None) -> dict[str, float]:
    args = parse_args(argv)
    ARTIFACTS.mkdir(parents=True, exist_ok=True)

    df = pd.read_csv(DATA_PATH)
    X = df.drop(columns=["customer_id", "churn"])
    y = df["churn"]

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y
    )

    model = build_model(args)
    model.fit(X_train, y_train)
    metrics = evaluate(model, X_test, y_test)

    for name, value in metrics.items():
        print(f"{name:>10}: {value:.4f}")

    joblib.dump(model, ARTIFACTS / "model.joblib")
    (ARTIFACTS / "metrics.json").write_text(json.dumps(metrics, indent=2))
    print("Model saved to artifacts/model.joblib")

    mlflow = load_mlflow(args.no_mlflow)
    if mlflow is not None:
        params = {
            "n_estimators": args.n_estimators,
            "max_depth": args.max_depth,
            "min_samples_leaf": args.min_samples_leaf,
            "class_weight": args.class_weight,
            "random_state": args.random_state,
            "test_size": 0.2,
            "data_file": DATA_PATH.name,
            "data_sha256": file_sha256(DATA_PATH)[:12],
            "n_train_rows": len(X_train),
        }
        run_info = log_to_mlflow(mlflow, model, params, metrics, X_train)
        (ARTIFACTS / "run_info.json").write_text(json.dumps(run_info, indent=2))
        print(f"Logged MLflow run {run_info['run_id']} -> "
              f"{run_info['model_name']} v{run_info['version']}")

    return metrics


if __name__ == "__main__":
    main()
