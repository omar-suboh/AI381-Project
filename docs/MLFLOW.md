# MLflow tracking and promotion gate

Every training run is tracked in MLflow and registered as a new version of
`churn-model`. A version only becomes **production** if it passes the
promotion gate. In CI, a failed gate stops the Docker image from being built
and pushed.

```
train_model.py ──► MLflow run (params, metrics, model)
                   └─► registered model "churn-model" vN
promote_model.py ──► gate (src/ml/gate.py) ──► PASS: alias "production" = vN
                                           └─► FAIL: exit 1, production unchanged
```

## Gate rules

| Check | Rule (default) | Why |
|---|---|---|
| `metrics_present` | `roc_auc` and `f1` were logged | Can't judge a model without its metrics |
| `min_roc_auc` | ROC-AUC ≥ 0.70 | Ranking quality, works with class imbalance |
| `min_f1` | F1 ≥ 0.35 | Makes sure the model actually finds churners |
| `no_regression` | ROC-AUC ≥ production − 0.01 | A new model must not be worse than the live one |
| `smoke_test` | Registered model loads and predicts `sample_request.json` | The artifact really works |

Why not accuracy? Only 25% of customers churn, so a model that always
predicts "no churn" scores 75% accuracy with F1 = 0. The weak-model demo
below shows the gate rejecting exactly that kind of model.

Thresholds can be changed without code changes: `GATE_MIN_ROC_AUC`,
`GATE_MIN_F1`, `GATE_MAX_REGRESSION`, `GATE_PRIMARY_METRIC`.

## Run locally

```bash
pip install -r requirements-train.txt
export MLFLOW_TRACKING_URI=sqlite:///mlflow.db   # default if unset

python train_model.py            # run 1 -> v1
python promote_model.py          # PASS -> production = v1

python train_model.py --n-estimators 1 --max-depth 1   # weak model -> v2
python promote_model.py          # FAIL (exit 1), production stays v1

python train_model.py --class-weight balanced --min-samples-leaf 5 --n-estimators 200  # v3
python promote_model.py          # PASS -> production = v3, previous = v1

python promote_model.py --rollback   # production -> v1

mlflow ui --backend-store-uri sqlite:///mlflow.db   # http://localhost:5000
```

Outputs: `artifacts/metrics.json`, `artifacts/run_info.json` (run id and
version), and `artifacts/gate_report.json` (the decision and each check).

## In CI

The `mlflow-gate` job runs after `test`. It trains, logs to a SQLite store,
and runs the gate. `build-scan-push` needs this job, so a model that fails
the gate never becomes an image. The gate table appears in the job summary,
and the MLflow store plus the reports are uploaded as a workflow artifact
(`mlflow-run-<sha>`, kept for 14 days).

CI starts from an empty store, so there is no production model yet and only
the absolute thresholds apply. The `no_regression` rule applies wherever
the store persists, either locally or on a shared MLflow server set through
`MLFLOW_TRACKING_URI`.

The serving image does not install MLflow. The Dockerfile trains with
`--no-mlflow` and the API keeps loading `artifacts/model.joblib`.
