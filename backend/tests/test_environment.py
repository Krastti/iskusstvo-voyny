from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


def test_health_can_open_sqlite(tmp_path: Path, monkeypatch) -> None:
    database = tmp_path / "smoke.sqlite3"
    monkeypatch.setenv("SQLITE_PATH", str(database))

    with TestClient(app) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["sqlite"].startswith("3.")
    assert database.is_file()


def test_websocket_smoke() -> None:
    with TestClient(app) as client, client.websocket_connect("/api/ws") as websocket:
        assert websocket.receive_json() == {"type": "ready", "stage": "environment-smoke"}
