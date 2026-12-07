from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app, create_app


def test_health_and_readiness() -> None:
    client = TestClient(app)
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/health").headers["X-Engine-App"] == "engine"
    assert client.get("/ready").json() == {"status": "ready"}


def test_hosted_access(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "hosted_access_password", "test-password")
    client = TestClient(create_app())

    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 401
    assert client.get("/tasks", auth=("engine", "wrong-password")).status_code == 401
    assert client.post("/tasks").status_code == 401

    response = client.get("/ready", auth=("engine", "test-password"))
    assert response.json() == {"status": "ready"}
    assert response.headers["Cache-Control"] == "private, no-store"
