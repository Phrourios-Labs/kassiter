from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kassiter_server.config import BindRefused, Settings, require_loopback
from kassiter_server.main import create_app


def _settings(tmp_path: Path, **overrides) -> Settings:
    values = {"data_dir": tmp_path / "data", "web_dist": tmp_path / "missing-web"}
    values.update(overrides)
    return Settings(**values)


def test_health_reports_phase_and_local_only(tmp_path: Path) -> None:
    client = TestClient(create_app(_settings(tmp_path)))
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {
        "name": "kassiter",
        "version": "0.6.0",
        "status": "ok",
        "phase": 1,
        "local_only": True,
    }


def test_security_headers_are_present(tmp_path: Path) -> None:
    client = TestClient(create_app(_settings(tmp_path)))
    response = client.get("/api/health")
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["permissions-policy"] == "camera=(self), microphone=(self), geolocation=()"


def test_built_web_is_served_at_root(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><h1>Kassiter</h1>", encoding="utf-8")
    client = TestClient(create_app(_settings(tmp_path, web_dist=dist)))
    response = client.get("/")
    assert response.status_code == 200
    assert "Kassiter" in response.text
    assert client.get("/api/health").status_code == 200


def test_missing_web_build_explains_itself(tmp_path: Path) -> None:
    client = TestClient(create_app(_settings(tmp_path)))
    response = client.get("/")
    assert response.status_code == 200
    assert "Web build missing" in response.json()["message"]


def test_non_loopback_bind_is_refused() -> None:
    require_loopback("127.0.0.1")
    require_loopback("0.0.0.0", allow_non_loopback=True)
    with pytest.raises(BindRefused):
        require_loopback("0.0.0.0")


def test_default_host_is_loopback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("KASSITER_HOST", raising=False)
    settings = Settings.from_env()
    assert settings.host == "127.0.0.1"
    assert settings.port == 8768


def test_projects_and_circuit_check_are_wired_into_the_app(tmp_path: Path) -> None:
    client = TestClient(create_app(_settings(tmp_path)))
    created = client.post("/api/projects", json={"template": "blink-uno"})
    assert created.status_code == 201
    project = created.json()
    assert project["lesson"] == "blink-uno"

    checked = client.post("/api/circuit/check", json={"project": project})
    assert checked.status_code == 200
    body = checked.json()
    assert body["status"] == "off"
    assert body["powered"] is False
    assert body["lesson"]["id"] == "blink-uno"
    assert len(body["lesson"]["steps"]) == 6
    assert client.get(f"/api/projects/{project['id']}").status_code == 200
