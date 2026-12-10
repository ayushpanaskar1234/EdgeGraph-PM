from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_root_reports_name_and_version() -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert response.json() == {"message": "EdgeGraph-PM API", "version": "0.1.0"}


def test_health_reports_api_availability_only() -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "EdgeGraph-PM",
        "version": "0.1.0",
    }
