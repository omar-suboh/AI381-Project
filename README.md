# Customer Churn Prediction Service

A containerized FastAPI service that predicts customer churn using a scikit-learn model. The model is trained while the Docker image is built and loaded by the API at startup.

## API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Returns `{"status": "ok"}` when the model is loaded, or HTTP 503 if it is missing |
| `POST` | `/predict` | Returns `prediction` (0 or 1) and `probability` (churn probability between 0 and 1) |

The prediction request fields are `tenure_months`, `monthly_charges`, `contract`, `internet_service`, and `support_calls`. See [`sample_request.json`](sample_request.json) for an example. A successful `/predict` response looks like `{"prediction": 1, "probability": 0.8}`. Invalid input returns HTTP 422.

## Run locally with Docker

Run these commands from the repository root:

```powershell
docker build -t churn-api:local .
docker run --rm -p 8000:8000 churn-api:local
```

In another terminal, check the health endpoint:

```powershell
Invoke-RestMethod http://localhost:8000/health
```

Send a prediction request:

```powershell
$body = Get-Content .\sample_request.json -Raw
Invoke-RestMethod -Uri http://localhost:8000/predict -Method Post -ContentType "application/json" -Body $body
```

## Deploy to Minikube

Prerequisites: Docker Desktop, Minikube, and `kubectl` are installed and Docker Desktop is running.

Build the same Dockerfile used by CI, then make the image available to Minikube:

```powershell
docker build -t churn-api:local .
minikube status
minikube start
minikube image load churn-api:local
```

Apply the Kubernetes Deployment and Service:
"The manifests use images from GHCR. Normal deployment is through Argo CD (see docs/GITOPS.md)."

```powershell
kubectl apply -k k8s/
kubectl rollout status deployment/churn-api
kubectl get deployments,pods,services -l app=churn-api
```

Forward the Service to the local machine (keep this terminal open):

```powershell
kubectl port-forward service/churn-api 8000:8000
```

In a second terminal, verify the API:

```powershell
Invoke-RestMethod http://localhost:8000/health
$body = Get-Content .\sample_request.json -Raw
Invoke-RestMethod -Uri http://localhost:8000/predict -Method Post -ContentType "application/json" -Body $body
```

For troubleshooting, recovery, and the pod-recreation exercise, see [`RUNBOOK.md`](RUNBOOK.md). The Kubernetes resources are in [`k8s/`](k8s/).
## MLflow tracking and promotion gate

Every training run is logged to MLflow (parameters, metrics, data hash) and registered as a new version of `churn-model`. A version gets the `production` alias only if it passes the promotion gate:

| Check | Rule |
|---|---|
| Quality | ROC-AUC >= 0.70 and F1 >= 0.35 |
| No regression | ROC-AUC no more than 0.01 below the current production model |
| Smoke test | The registered model loads and predicts `sample_request.json` |

Accuracy is not used: only 25% of customers churn, so a model that always predicts "no churn" scores 75% accuracy with F1 = 0.

```powershell
pip install -r requirements-train.txt
python train_model.py
python promote_model.py            # exit code 1 if the gate fails
python promote_model.py --rollback # point production back to the previous version
```

In CI, the `mlflow-gate` job runs after the tests, and `build-scan-push` depends on it, so a model that fails the gate is never built or pushed. Details: [`docs/MLFLOW.md`](docs/MLFLOW.md).
## Architecture

See [`docs/architecture.mmd`](docs/architecture.mmd) for the Mermaid architecture diagram source.

## Cost assumptions

See [`COST.md`](COST.md). The documented deployment is a local Minikube deployment and does not provision paid cloud infrastructure.
