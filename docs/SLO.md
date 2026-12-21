# Churn API Availability SLO

## Objective

For the `POST /predict` endpoint, at least **99% of requests should complete without an HTTP 5xx response** over the evaluation window. This is a project demonstration target, not a production availability guarantee.

## Prometheus expression

```promql
1 - (
  sum(rate(http_requests_total{endpoint="/predict",status=~"5.."}[5m]))
  /
  clamp_min(sum(rate(http_requests_total{endpoint="/predict"}[5m])), 1)
)
```

The alert fires when the 5xx ratio exceeds 1% for five minutes, meaning the 99% availability objective has been breached.

## Apply and verify

```powershell
kubectl apply -f monitoring/prometheus-rules.yaml
kubectl get prometheusrules -n monitoring
```

Prometheus must be running and scraping the `churn-api` ServiceMonitor. Generate test traffic before expecting populated request metrics. Capture the Prometheus Rules / Alerts page as evidence after the rule has been loaded.
