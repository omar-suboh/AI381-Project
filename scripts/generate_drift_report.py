#!/usr/bin/env python3
"""Generate an Evidently tabular data-drift report from churn_v1.csv.

Default mode compares a deterministic 80/20 split of the provided dataset.
Use --simulate-shift only for a clearly labelled demonstration of drift detection;
it shifts the first numeric feature in the current sample and is not live data.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd
from sklearn.model_selection import train_test_split
from evidently import Report
from evidently.presets import DataDriftPreset

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "churn_v1.csv")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "reports" / "drift")
    parser.add_argument("--simulate-shift", action="store_true")
    args = parser.parse_args()

    if not args.data.is_file():
        parser.error(f"Dataset not found: {args.data}")

    frame = pd.read_csv(args.data)
    # Identifier and target are excluded: this report evaluates input-feature drift.
    features = frame.drop(columns=["customer_id", "churn"], errors="ignore")
    if features.empty or len(features) < 10:
        parser.error("Dataset must contain at least 10 rows and at least one feature column")

    reference, current = train_test_split(features, test_size=0.2, random_state=42)
    reference = reference.reset_index(drop=True)
    current = current.reset_index(drop=True)

    shifted_feature = None
    if args.simulate_shift:
        numeric_columns = current.select_dtypes(include="number").columns.tolist()
        if not numeric_columns:
            parser.error("Cannot simulate drift: no numeric feature columns found")
        shifted_feature = numeric_columns[0]
        scale = float(reference[shifted_feature].std())
        if not scale or pd.isna(scale):
            scale = 1.0
        current[shifted_feature] = current[shifted_feature] + (2.0 * scale)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    snapshot = Report([DataDriftPreset()]).run(
        current_data=current,
        reference_data=reference,
    )
    html_path = args.output_dir / "evidently_drift_report.html"
    json_path = args.output_dir / "evidently_drift_report.json"
    snapshot.save_html(str(html_path))
    snapshot.save_json(str(json_path))

    print(f"Reference rows: {len(reference)}")
    print(f"Current rows:   {len(current)}")
    print(f"Features:       {len(features.columns)}")
    if shifted_feature:
        print(f"SIMULATED drift applied to feature: {shifted_feature}")
        print("This is a synthetic demonstration, not observed production drift.")
    else:
        print("No synthetic changes applied; this compares the original dataset split.")
    print(f"HTML report: {html_path}")
    print(f"JSON report: {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
