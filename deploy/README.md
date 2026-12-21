# GitOps deployment manifests

This folder is the Lab 5 GitOps deployment source for the `deployment-docs` branch. It is a Kustomize root (`kustomization.yaml`) and contains the current working Minikube manifests copied from `k8s/` so Argo CD can point to the required `deploy/` path.

After the CI workflow publishes the image to GHCR and updates `newTag`, Argo CD can sync this folder. The `k8s/` folder is retained for backward compatibility with the original local setup; make future GitOps changes in this `deploy/` folder.
