from fastapi.testclient import TestClient

from api.main import app


def test_prediction():
    with TestClient(app) as client:
        response = client.post("/predict", json={"features": [5.1, 3.5, 1.4, 0.2]})
        assert response.status_code == 200
        assert response.json()["prediction"] == "setosa"
        assert 0 < response.json()["confidence"] <= 1
        assert client.get("/metrics").json()["calls"] == 1
        assert client.get("/version").json()["model"] == "1.0.0"
        assert client.get("/health").json()["load_ms"] >= 0


def test_invalid():
    with TestClient(app) as client:
        assert client.post("/predict", json={"features": [1, -2, 3]}).status_code == 422


def test_missing_body():
    with TestClient(app) as client:
        assert client.post("/predict").status_code == 422
