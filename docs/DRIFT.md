# Evidently Drift Report

The report compares a reference sample from `churn_v1.csv` with a deliberately shifted synthetic request sample built from the same input features accepted by the API: `tenure_months`, `monthly_charges`, `contract`, `internet_service`, and `support_calls`.

## Generate the report (PowerShell)

```powershell
python -m pip install -r requirements-train.txt
python -m pip install -r requirements-monitoring.txt
python scripts/generate_drift_report.py --data churn_v1.csv --simulate-shift
```

The HTML and JSON reports are written under `reports/drift/`. The script labels the run as simulated drift; it must not be described as drift measured from live production traffic. Keep the generated HTML report and a screenshot as submission evidence.
