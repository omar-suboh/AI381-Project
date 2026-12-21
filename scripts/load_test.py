#!/usr/bin/env python3
"""Small dependency-free concurrent load test for the Churn API."""
from __future__ import annotations

import argparse
import concurrent.futures
import csv
import json
import statistics
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PAYLOAD = ROOT / "sample_request.json"


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, round((pct / 100) * (len(ordered) - 1))))
    return ordered[index]


def send_one(url: str, payload: bytes, timeout: float, request_id: int) -> dict:
    request = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
            status = response.status
            ok = 200 <= status < 300
            error = "" if ok else body[:300]
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        status = 0
        ok = False
        error = str(exc)[:300]
    elapsed_ms = (time.perf_counter() - started) * 1000
    return {
        "request_id": request_id,
        "status": status,
        "success": ok,
        "latency_ms": round(elapsed_ms, 3),
        "error": error,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1/predict")
    parser.add_argument("--requests", type=int, default=60)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--payload", type=Path, default=DEFAULT_PAYLOAD)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "reports")
    args = parser.parse_args()

    if args.requests < 1 or args.concurrency < 1:
        parser.error("--requests and --concurrency must be positive integers")
    if not args.payload.is_file():
        parser.error(f"Payload file not found: {args.payload}")

    payload = json.dumps(json.loads(args.payload.read_text(encoding="utf-8"))).encode("utf-8")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futures = [pool.submit(send_one, args.url, payload, args.timeout, i + 1)
                   for i in range(args.requests)]
        results = [future.result() for future in concurrent.futures.as_completed(futures)]
    elapsed = time.perf_counter() - started

    latencies = [row["latency_ms"] for row in results]
    successes = sum(bool(row["success"]) for row in results)
    failures = len(results) - successes
    summary = {
        "target_url": args.url,
        "total_requests": len(results),
        "successful_requests": successes,
        "failed_requests": failures,
        "success_rate_percent": round(successes / len(results) * 100, 2),
        "duration_seconds": round(elapsed, 3),
        "throughput_requests_per_second": round(len(results) / elapsed, 3) if elapsed else 0,
        "latency_ms": {
            "min": round(min(latencies), 3) if latencies else 0,
            "mean": round(statistics.mean(latencies), 3) if latencies else 0,
            "p50": round(percentile(latencies, 50), 3),
            "p95": round(percentile(latencies, 95), 3),
            "max": round(max(latencies), 3) if latencies else 0,
        },
        "note": "Results are from this local test run; they are not a production SLA measurement.",
    }

    csv_path = args.output_dir / "load_test_results.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["request_id", "status", "success", "latency_ms", "error"])
        writer.writeheader()
        writer.writerows(sorted(results, key=lambda row: row["request_id"]))

    json_path = args.output_dir / "load_test_summary.json"
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"Saved: {csv_path}")
    print(f"Saved: {json_path}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
