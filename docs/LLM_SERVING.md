# LLM serving and the churn agent

A tool-calling agent answers churn questions in Arabic or English. It runs an
LLM on CPU inside minikube, and it calls the Part 1 churn model as a tool.

```
user ──► churn-agent (FastAPI, :8080)
            │  1. POST /api/chat with tool spec      ┌──────────────┐
            ├──────────────────────────────────────► │ ollama       │ qwen2.5:1.5b
            │  2. tool_call: predict_churn(args)     │ (CPU, :11434)│
            │◄────────────────────────────────────── └──────────────┘
            │  3. POST /predict (validated args)     ┌──────────────┐
            ├──────────────────────────────────────► │ churn-api    │ Part 1 model
            │◄────────────────────────────────────── └──────────────┘
            │  4. tool result back to the LLM → final answer
```

## Why Ollama instead of vLLM

| | vLLM on CPU | Ollama (chosen) |
|---|---|---|
| Install on CPU | Must be built from source for the CPU backend; no ready CPU image on a laptop | Official `ollama/ollama` image runs on CPU as-is |
| Memory | Loads full-precision weights (about 3 GB for 1.5B at fp16) | 4-bit quantized GGUF (about 1 GB for 1.5B) |
| Fits next to minikube on a 16 GB laptop | Tight | Yes, with room for churn-api, Prometheus and Grafana |
| Tool calling | Yes | Yes, native in `/api/chat` |
| Throughput under load | Better (continuous batching) | Lower; fine for a one-user demo |

vLLM wins on throughput at scale, which matters on GPUs with many users. For a
CPU-only cluster on a laptop, Ollama's quantized models are the practical
choice. The model stays swappable through `LLM_MODEL`.

**Model:** `qwen2.5:1.5b`. It is small enough for CPU, supports tool calling,
and handles Arabic well. To compare models for the memo, change `LLM_MODEL` in
both `k8s/ollama.yaml` and `k8s/agent.yaml`, for example to `qwen2.5:3b`.

## Deploy on minikube

Give minikube enough memory first, since the LLM needs about 2 to 4 GB:

```powershell
minikube start --cpus 4 --memory 8192
```

Build both images and load them into minikube, then apply the manifests:

```powershell
docker build -t churn-api:local .
docker build -t churn-agent:local agent/
minikube image load churn-api:local
minikube image load churn-agent:local

kubectl apply -f k8s/
kubectl get pods -w     # first start pulls the model (~1 GB), wait for ollama to be Ready
```

Test the agent:

```powershell
kubectl port-forward service/churn-agent 8080:8080
# in a second terminal:
$body = @{ message = "Will a customer with a month-to-month contract, 12 months tenure, fiber internet, 85.5 a month and 4 support calls churn?" } | ConvertTo-Json
Invoke-RestMethod -Uri http://localhost:8080/chat -Method Post -ContentType "application/json" -Body $body
```

The first request is slow (about 10 to 30 s) while the model loads into RAM.
After that, it stays loaded for 30 minutes (`OLLAMA_KEEP_ALIVE`).

## Agent API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/chat` | `{"message": "..."}` → `answer`, `tool_calls` (name, arguments, result, latency), `usage` (tokens), `latency_ms`, `trace_id` |
| `GET` | `/health` | Liveness: the process is up |
| `GET` | `/ready` | Readiness: Ollama answers and the model is pulled |
| `GET` | `/metrics` | Prometheus metrics |

Status codes: `400` when a guardrail blocks the input, `422` for a malformed
body, and `503` when the LLM is unreachable.

## Design choices

- **The LLM never produces the prediction.** It only proposes tool arguments.
  `agent/app/tools.py` validates and normalises them (for example "monthly" to
  `month-to-month`) before calling the churn API. Invalid arguments go back to
  the LLM as an error, so it asks the user instead of guessing.
- **Bounded cost and latency.** `temperature=0`, at most 256 output tokens, and
  at most 3 LLM round trips per request (`AGENT_MAX_STEPS`).
- **Failures are explicit.** If the churn API is down, the tool error reaches
  the LLM and the answer says so. If Ollama is down, `/chat` returns 503 and
  `/ready` fails, so Kubernetes stops routing traffic to the agent.

## Hooks for the rest of the team

| Area | Where | What is already there |
|---|---|---|
| Guardrails (Member 3) | `agent/app/guardrails.py` → `check_input` | Empty input and `MAX_INPUT_CHARS` limit. Add PII and prompt-injection checks here; blocked requests already return 400 and count in `agent_guardrail_blocks_total{reason}` |
| Tracing (Member 3) | `agent/app/tracing.py` | Spans `agent.chat`, `llm.chat` (model, step, tokens) and `tool.call` (name, status, latency) through the OpenTelemetry API. Configure the SDK and an exporter to send them |
| Golden-set eval (Members 2 and 3) | `POST /chat` | The response includes `tool_calls`, so a test can check both the answer and that `predict_churn` was called with the right arguments |
| Dashboard (Member 4) | `GET /metrics` | `agent_requests_total{status}`, `agent_request_duration_seconds`, `agent_llm_call_duration_seconds`, `agent_llm_tokens_total{type}`, `agent_tool_calls_total{tool,status}`, `agent_tool_call_duration_seconds` |

## Tests

```powershell
cd agent
pip install -r requirements.txt
pytest -v
```

The tests replace Ollama and the churn API with scripted fakes, so they run
offline and in CI (`agent-tests` job).
