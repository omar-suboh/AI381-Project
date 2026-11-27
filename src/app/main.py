from fastapi import FastAPI, HTTPException
from src.app.schemas import PredictionRequest, PredictionResponse
from src.app import model

app = FastAPI(
    title="Customer Churn Prediction Service",
    version="1.0.0"
)


@app.get("/health")
def health():
    if model.model is None:
        raise HTTPException(
            status_code=503,
            detail="Model unavailable"
        )

    return {"status": "ok"}


@app.post("/predict", response_model=PredictionResponse)
def predict(request: PredictionRequest):
    if model.model is None:
        raise HTTPException(
            status_code=503,
            detail="Model unavailable"
        )

    return model.predict(request.model_dump())