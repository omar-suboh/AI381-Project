import joblib
import pandas as pd
from pathlib import Path

MODEL_PATH = Path(__file__).resolve().parents[2] / "artifacts" / "model.joblib"

model = None

if MODEL_PATH.exists():
    model = joblib.load(MODEL_PATH)


def predict(data):
    df = pd.DataFrame([data])

    prediction = int(model.predict(df)[0])
    probability = float(model.predict_proba(df)[0][1])

    return {
        "prediction": prediction,
        "probability": probability
    }