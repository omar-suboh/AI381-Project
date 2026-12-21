from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST

from src.app.schemas import PredictionRequest, PredictionResponse
from src.app import model
import time

app = FastAPI(
    title="Customer Churn Prediction Service",
    version="1.1.0"
)

REQUESTS = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status"]
)

ERRORS = Counter(
    "http_requests_errors_total",
    "Total failed HTTP requests",
    ["endpoint"]
)

LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration",
    ["method", "endpoint"]
)

PREDICTIONS = Counter(
    "churn_predictions_total",
    "Total churn predictions",
    ["prediction"]
)


@app.middleware("http")
async def monitor_requests(request: Request, call_next):
    if request.url.path == "/metrics":
        return await call_next(request)

    start = time.perf_counter()
    status = 500

    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        endpoint = request.url.path
        elapsed = time.perf_counter() - start

        REQUESTS.labels(
            request.method, endpoint, str(status)
        ).inc()

        LATENCY.labels(
            request.method, endpoint
        ).observe(elapsed)

        if status >= 400:
            ERRORS.labels(endpoint).inc()


@app.get("/health")
def health():
    if model.model is None:
        raise HTTPException(status_code=503, detail="Model unavailable")
    return {"status": "ok"}


@app.get("/ready")
def readiness():
    if model.model is None:
        raise HTTPException(status_code=503, detail="Model unavailable")
    return {"status": "ready"}


@app.get("/metrics")
def metrics():
    return Response(
        content=generate_latest(),
        media_type=CONTENT_TYPE_LATEST
    )


@app.post("/predict", response_model=PredictionResponse)
def predict(request: PredictionRequest):
    if model.model is None:
        raise HTTPException(status_code=503, detail="Model unavailable")

    result = model.predict(request.model_dump())

    PREDICTIONS.labels(
        prediction=str(result["prediction"])
    ).inc()

    return result