from fastapi.testclient import TestClient
from src.app.main import app
from src.app import model

client = TestClient(app)

valid_data = {
    "tenure_months": 12,
    "monthly_charges": 85.5,
    "contract": "month-to-month",
    "internet_service": "fiber",
    "support_calls": 4
}


def test_health():
    response = client.get("/health")
    assert response.status_code == 200


def test_health_response():
    response = client.get("/health")
    assert response.json() == {"status": "ok"}


def test_predict():
    response = client.post("/predict", json=valid_data)
    assert response.status_code == 200


def test_response_schema():
    response = client.post("/predict", json=valid_data)
    result = response.json()
    assert "prediction" in result
    assert "probability" in result


def test_prediction_value():
    response = client.post("/predict", json=valid_data)
    assert response.json()["prediction"] in [0, 1]


def test_probability_range():
    response = client.post("/predict", json=valid_data)
    probability = response.json()["probability"]
    assert 0 <= probability <= 1


def test_missing_field():
    data = valid_data.copy()
    del data["tenure_months"]
    response = client.post("/predict", json=data)
    assert response.status_code == 422


def test_invalid_type():
    data = valid_data.copy()
    data["monthly_charges"] = "invalid"
    response = client.post("/predict", json=data)
    assert response.status_code == 422


def test_negative_value():
    data = valid_data.copy()
    data["support_calls"] = -5
    response = client.post("/predict", json=data)
    assert response.status_code == 422


def test_invalid_category():
    data = valid_data.copy()
    data["internet_service"] = "invalid"
    response = client.post("/predict", json=data)
    assert response.status_code == 422


def test_empty_request():
    response = client.post("/predict", json={})
    assert response.status_code == 422


def test_model_unavailable(monkeypatch):
    monkeypatch.setattr(model, "model", None)
    response = client.post("/predict", json=valid_data)
    assert response.status_code == 503