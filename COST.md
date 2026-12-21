# AKS Monthly Cost Estimate (Illustrative)

This is a planning estimate for the same small student/demo service running on Azure Kubernetes Service (AKS). It is **not** a live Azure quote. Prices vary by region, date, VM SKU, operating system, support plan, and actual usage. Recalculate in the [Azure Pricing Calculator](https://azure.microsoft.com/en-us/pricing/calculator/) before provisioning.

## Assumptions

- One AKS cluster in a single Azure region, Linux worker nodes, approximately 730 hours per month.
- Two small general-purpose worker VMs (approximately 2 vCPU and 8 GiB RAM each), sufficient for a small demo API and basic monitoring stack.
- The API uses 2 replicas minimum and can scale to 5 replicas with HPA; each pod requests 100m CPU / 256Mi memory and is limited to 500m CPU / 512Mi.
- A standard load balancer, modest outbound traffic, and small container image storage are included as estimates.
- AKS Free management tier is assumed; this does not include a financially backed uptime SLA.

## Illustrative Monthly Cost Range

| Component | Assumption | Estimated USD/month |
|---|---|---:|
| Linux worker VMs | 2 general-purpose VMs, 730 hours | $120–$180 |
| Managed OS disks | 2 modest disks | $8–$16 |
| Standard load balancer / public IP | Basic demo traffic | $20–$30 |
| Container registry storage | Small image footprint | $1–$5 |
| Network egress | Low demo traffic | $5–$15 |
| AKS management | Free tier assumption | $0 |
| **Estimated total** | **Illustrative range** | **$154–$246** |

## Trade-offs and Limitations

- The range is an estimate for planning, not a guaranteed monthly bill. The exact result depends on the Azure region, VM SKU, disks, load-balancer configuration, and traffic.
- A single-node cluster could lower VM cost but would reduce availability and capacity for Prometheus/Grafana.
- HPA increases the number of pods; it does not automatically add worker nodes. A cluster autoscaler or larger nodes may be needed if pods cannot be scheduled.
- Monitoring retention and log ingestion can become major cost drivers. Use short retention for a student/demo environment.
- The current submission runs locally on Minikube and has **not** provisioned AKS. The AKS amount above is a hypothetical estimate for the same workload.

Reference: [AKS pricing](https://azure.microsoft.com/en-us/pricing/details/kubernetes-service/) · [AKS pricing tiers](https://learn.microsoft.com/en-us/azure/aks/free-standard-pricing-tiers) · [Azure Pricing Calculator](https://azure.microsoft.com/en-us/pricing/calculator/).
