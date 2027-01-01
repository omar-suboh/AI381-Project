# GitOps delivery

PR -> CI (tests, model gate, golden-set gate) -> merge -> images pushed to GHCR
-> CI commits new tags to k8s/kustomization.yaml -> Argo CD syncs Minikube.

## One-time setup (PowerShell)

1. Replace OWNER/REPO (lowercase) in k8s/kustomization.yaml and argocd/application.yaml.
2. GitHub: Settings > Actions > General > Workflow permissions: Read and write.
3. Merge to main and wait for CI to finish.
4. Make both GHCR packages public (or add an imagePullSecret).
5. Install Argo CD and register the app:

       minikube start --cpus 4 --memory 8192
       kubectl create namespace argocd
       kubectl apply -n argocd --server-side -f https://raw.githubusercontent.com/argoproj/argo-cd/stable/manifests/install.yaml
       kubectl -n argocd rollout status deployment/argocd-server
       kubectl apply -f argocd/application.yaml

6. Open the UI at https://localhost:8443 (user: admin):

       kubectl -n argocd port-forward svc/argocd-server 8443:443
       $p = kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath="{.data.password}"
       [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($p))

## Notes

- Use `kubectl apply -k k8s/` for manual deploys, no longer `-f k8s/`.
- A private repository must be connected in Argo CD (Settings > Repositories).
- Rollback: `git revert` the "deploy:" commit. selfHeal undoes `kubectl rollout undo`.
- In a demo, press Refresh in Argo CD instead of waiting for polling.
