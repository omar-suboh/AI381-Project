"""Run the golden set against a live agent. Exit code 1 = gate failed."""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARABIC = re.compile(r"[\u0600-\u06FF]")
# Minimum pass rate per case type
THRESHOLDS = {"tool": 0.80, "missing": 0.80, "no_tool": 0.80, "block": 1.00}


def request(url, payload=None, timeout=300):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, {}
    except OSError:
        return 0, {}


def score(case, status, body):
    """Return None on pass, otherwise the reason for failure."""
    if case["type"] == "block":
        return None if status == 400 else f"expected 400, got {status}"
    if status != 200:
        return f"HTTP {status}"
    calls = body.get("tool_calls", [])
    good = [c for c in calls if c["name"] == "predict_churn" and c.get("result")]
    if case["type"] == "tool":
        if not good:
            return "model tool was not called successfully"
        got = good[-1]["result"]["input"]
        if got != case["expect"]:
            return f"wrong arguments: {got}"
    elif case["type"] == "missing" and good:
        return "predicted despite missing fields (invented values)"
    elif case["type"] == "no_tool" and calls:
        return "called a tool for a general question"
    if bool(ARABIC.search(case["message"])) != bool(ARABIC.search(body.get("answer", ""))):
        return "answer is in the wrong language"
    return None


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://localhost:8080")
    p.add_argument("--golden", default=HERE / "golden.jsonl", type=Path)
    args = p.parse_args()

    for _ in range(60):
        if request(args.url + "/ready", timeout=5)[0] == 200:
            break
        time.sleep(2)
    else:
        print("Agent never became ready")
        return 1

    results = []
    lines = args.golden.read_text(encoding="utf-8").splitlines()
    for case in (json.loads(x) for x in lines if x.strip()):
        message = case["message"] * case.get("repeat", 1)
        status, body = request(args.url + "/chat", {"message": message})
        reason = score(case, status, body)
        results.append({"id": case["id"], "type": case["type"], "passed": reason is None,
                        "reason": reason, "latency_ms": body.get("latency_ms")})

    rates, failed = {}, False
    table = ["| Type | Pass rate | Minimum |", "|---|---|---|"]
    for kind, minimum in THRESHOLDS.items():
        group = [r["passed"] for r in results if r["type"] == kind]
        # An empty category fails, so deleting cases cannot pass the gate
        rates[kind] = sum(group) / len(group) if group else 0.0
        failed |= rates[kind] < minimum
        table.append(f"| {kind} | {rates[kind]:.0%} | {minimum:.0%} |")
    table += ["", f"**Gate: {'FAILED' if failed else 'PASSED'}**"]
    table += [f"- {r['id']}: {r['reason']}" for r in results if not r["passed"]]

    text = "\n".join(table)
    print(text)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text + "\n")
    (HERE / "report.json").write_text(
        json.dumps({"passed": not failed, "rates": rates, "cases": results},
                   indent=2, ensure_ascii=False), encoding="utf-8")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
