# Customer Churn Prediction Service

A containerized FastAPI service that predicts customer churn using a scikit-learn model. The model is trained while the Docker image is built and loaded by the API at startup.

## API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Confirms that the model is available and returns model/tracking metadata |
| `POST` | `/predict` | Returns `churn_probability` and the `model_version` used for prediction |

The prediction request fields are `tenure_months`, `monthly_charges`, `contract`, `internet_service`, and `support_calls`. See [`sample_request.json`](sample_request.json) for an example. In the deployed API response verified for this project, `/predict` returns a probability value in `churn_probability` and the model identifier in `model_version`. The exact values depend on the packaged model and input.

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

```powershell
kubectl apply -f k8s/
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

## Architecture

See [`docs/architecture.mmd`](docs/architecture.mmd) for the Mermaid architecture diagram source.

## Cost assumptions

See [`COST.md`](COST.md). The documented deployment is a local Minikube deployment and does not provision paid cloud infrastructure.
