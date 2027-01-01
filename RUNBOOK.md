# Operations Runbook

This runbook covers the local Minikube deployment of the Customer Churn Prediction Service.

## 1. Prerequisites

- Docker Desktop is running.
- Minikube and `kubectl` are installed.
- Commands below use PowerShell and are run from the repository root.

## 2. Start the cluster and deploy

```powershell
minikube status
```

If the cluster is stopped or does not exist:

```powershell
minikube start
```

Build the application image and load it into Minikube:

```powershell
docker build -t churn-api:local .
minikube image load churn-api:local
```

Apply the manifests and wait for the Deployment to become available:
"The manifests use images from GHCR. Normal deployment is through Argo CD (see docs/GITOPS.md)."

```powershell
kubectl apply -k k8s/
kubectl rollout status deployment/churn-api
kubectl get pods -l app=churn-api -o wide
kubectl get service churn-api
```

## 3. Verify service health and predictions

Start port forwarding and leave this terminal running:

```powershell
kubectl port-forward service/churn-api 8000:8000
```

In a second PowerShell terminal:

```powershell
Invoke-RestMethod http://localhost:8000/health
$body = Get-Content .\sample_request.json -Raw
Invoke-RestMethod -Uri http://localhost:8000/predict -Method Post -ContentType "application/json" -Body $body
```

Expected health response: a JSON object with `status: "ok"` plus model metadata, which may include the model version, MLflow run/version, data hash, evaluation metrics, and training timestamp. These values depend on the packaged model.

The deployed `/predict` response verified for this project contains `churn_probability` (between 0 and 1) and `model_version`. For example:

```json
{
  "churn_probability": 0.832,
  "model_version": "<model-version>"
}
```

The probability and model version are examples; actual values depend on the input and packaged model.

## 4. Inspect logs and events

```powershell
kubectl get pods -l app=churn-api
kubectl logs deployment/churn-api --all-pods=true --tail=100
kubectl describe deployment churn-api
kubectl get events --sort-by=.metadata.creationTimestamp
```

For one specific Pod:

```powershell
kubectl logs <POD_NAME>
kubectl describe pod <POD_NAME>
```

Replace `<POD_NAME>` with a name returned by `kubectl get pods`.

## 5. Demonstrate automatic Pod recreation

List the Pods and copy one Pod name:

```powershell
kubectl get pods -l app=churn-api
```

Delete that Pod (replace the placeholder with the real name):

```powershell
kubectl delete pod <POD_NAME>
```

Watch the Deployment restore the desired replica count:

```powershell
kubectl get pods -l app=churn-api -w
```

Press `Ctrl+C` to stop watching. The Deployment controller creates a replacement Pod because the desired state is two replicas. The replacement Pod receives a new name.

## 6. Restart and rollback

Restart the Deployment:

```bash
kubectl rollout restart deployment/churn-api
kubectl rollout status deployment/churn-api
```

Argo CD keeps the cluster matching Git and undoes `kubectl rollout undo`. To roll back, revert the deploy commit:

```bash
git switch main
git pull
git log --oneline -10            # find the "deploy: sha-..." commit
git revert <deploy-commit-hash>
git push
```

The push also starts CI. If CI passes, it writes a new deploy commit with new tags, so to undo a bad code change, revert that change as well.

## 7. Common problems

### Pod is `ImagePullBackOff` or `ErrImagePull`

The image may not have been loaded into Minikube, or the image name/tag in the manifest may differ from the local image.

```powershell
docker images churn-api
minikube image ls
minikube image load churn-api:local
kubectl describe pod <POD_NAME>
```

Confirm that `k8s/deployment.yaml` references `churn-api:local` and `imagePullPolicy: IfNotPresent`.

### Pod is `CrashLoopBackOff`

Inspect container logs and Pod events:

```powershell
kubectl logs <POD_NAME> --previous
kubectl describe pod <POD_NAME>
```

The application needs the trained model at `/app/artifacts/model.joblib`; the supplied Dockerfile trains and packages this model during image build. Rebuild and reload the image after relevant Dockerfile or application changes.

### Readiness or liveness probe fails

Check logs and events first. The probes call `GET /health` on port `8000`. A healthy response is HTTP 200 with `{"status":"ok"}`. If the model cannot be loaded, the endpoint returns HTTP 503 and the Pod will not become Ready.

### Port 8000 is already in use locally

Stop the existing port-forward process with `Ctrl+C`, or use a different local port:

```powershell
kubectl port-forward service/churn-api 8001:8000
```

Then send requests to `http://localhost:8001`.

## 8. Remove the deployment

```powershell
kubectl delete -f argocd/application.yaml
kubectl delete -k k8s/
```

This removes the Kubernetes Deployment and Service; it does not delete the source code or local Docker image.
