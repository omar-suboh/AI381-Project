# Cost Analysis

## Scope

This estimate covers the deployment described in this repository: a local Kubernetes cluster running on Minikube with a locally built Docker image. It does not create or use a paid cloud Kubernetes service, virtual machine, load balancer, or managed database.

## Local deployment cost

| Item | Configuration | Direct infrastructure charge |
|---|---|---:|
| Kubernetes cluster | Minikube on the developer's existing computer | $0 cloud charge |
| Container runtime | Existing Docker Desktop installation | $0 additional cloud charge |
| Application replicas | 2 Pods | $0 cloud charge |
| CPU request per Pod | 100 millicores | $0 cloud charge |
| Memory request per Pod | 256 MiB | $0 cloud charge |
| CPU limit per Pod | 500 millicores | $0 cloud charge |
| Memory limit per Pod | 512 MiB | $0 cloud charge |
| Service | ClusterIP, internal to Minikube | $0 cloud charge |

The local deployment still consumes the host computer's CPU, memory, storage, network, and electricity. These are not priced here because they depend on the user's hardware and electricity tariff.

## CI and image registry

The GitHub Actions workflow builds, scans, and pushes the container image to GitHub Container Registry (GHCR) on a push to `main`. Any usage or storage charges depend on the repository owner's GitHub plan, current included allowances, and actual usage. This local Minikube estimate does not assume a paid allowance or assign an unsupported dollar amount.

## Production cost considerations

A hosted production deployment would require a separate estimate based on the selected cloud provider and region, worker-node sizes and count, storage, network egress, registry retention, logging/monitoring, and availability requirements. Those resources are outside the scope of this local Minikube configuration.

## Cost conclusion

For the project demonstration on an existing laptop or workstation, the Kubernetes infrastructure has no direct cloud charge. The main cost is local resource consumption. No paid cloud resources are provisioned by the supplied manifests.
