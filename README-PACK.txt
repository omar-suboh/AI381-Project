AI381 Lab 5 - Integrated Overlay for the existing deployment-docs branch

HOW TO MERGE
1. Extract this ZIP directly into C:\AI381-Project-main\AI381-Project-git (the repository root), allowing Windows to merge folders and overwrite the named files.
2. The current k8s/ folder is preserved. The new deploy/ folder contains the same working manifests in a Kustomize root, as required by the Lab 5 GitHub/Argo CD deliverable.
3. Do NOT apply argocd/application.yaml yet. First push the merged files and wait for the CI workflow to pass and publish the GHCR image. Set the GHCR package visibility to Public if Minikube does not have credentials for a private package. Then apply argocd/application.yaml to point the existing Argo CD Application at deploy/.

FILES ADDED / UPDATED
- deploy/: Kustomize manifests copied from the working k8s/ deployment; this becomes the GitOps path.
- .github/workflows/ci.yml: expands CI to deployment-docs and updates deploy/kustomization.yaml with the tested image tag after a successful build/scan/push.
- argocd/application.yaml: Argo CD Application definition for repo branch deployment-docs and path deploy; preserves the HPA replica ignore rule.
- grafana/churn-api-dashboard.json: four panels matching metrics emitted by src/app/main.py (requests/sec, p95 latency, 5xx error rate, prediction distribution).
- monitoring/prometheus-rules.yaml and docs/SLO.md: a 99% /predict availability SLO and alert.
- loadtest/churn-api.js and docs/LOAD_TEST.md: k6 load test (the Lab 5 instructions specify k6 or Locust).
- scripts/generate_drift_report.py and docs/DRIFT.md: Evidently report with an explicit --simulate-shift option.
- COST.md: illustrative AKS monthly cost range with assumptions and limitations.
- repo.txt: GitHub repository URL.

VERIFY BEFORE CLAIMING COMPLETION
- CI has a successful run on deployment-docs and a GHCR image tag exists.
- Argo CD Application path is deploy and status is Synced / Healthy.
- PrometheusRule applies and is visible in monitoring namespace.
- Import the dashboard and confirm that all four panels have data after requests are sent.
- Run k6 and show HPA changes under load.
- Run the Evidently script with --simulate-shift and confirm reports/drift/evidently_drift_report.html exists.

The ZIP does not contain a generated Evidently HTML report or actual k6 results because those must be produced on the student's machine from the active Minikube service. Do not present them as already executed.
