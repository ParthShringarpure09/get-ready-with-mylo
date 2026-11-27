from fastapi.testclient import TestClient

from mylo_api.main import app


def test_health_check_returns_expected_payload() -> None:
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "application": "Get Ready With Mylo",
    }
