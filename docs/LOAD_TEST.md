# Churn API Load Test (k6)

The Lab 5 instructions explicitly request k6 or Locust. `loadtest/churn-api.js` is the k6 test; it sends valid `POST /predict` requests through the local Envoy Gateway and ramps virtual users in stages.

## Preconditions

- Minikube node and `churn-api` Pods are Ready.
- `minikube tunnel` remains open.
- `Invoke-RestMethod http://127.0.0.1/health` returns `status: ok`.

## Run on Windows PowerShell

Install k6 if it is not already installed, then check `k6 version`. In one PowerShell window keep the tunnel open. In another window, from the repository root run:

```powershell
$env:BASE_URL = "http://127.0.0.1"
k6 run .\loadtest\churn-api.js
```

In a third terminal, observe HPA scaling:

```powershell
kubectl get hpa -w
```

The k6 output reports request count, failure rate, throughput, and p95 latency. The thresholds in the script are demonstration guardrails, not a production SLA. Stop the run if the local Minikube node becomes unstable.
