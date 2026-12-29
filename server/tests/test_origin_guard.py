import pytest
from fastapi.testclient import TestClient

from kassiter_server.config import Settings
from kassiter_server.main import create_app

NAME = "bench.example.ts.net"


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(Settings(data_dir=tmp_path, allowed_hosts=(NAME,))))


@pytest.mark.parametrize(
    "host", ["127.0.0.1:8768", "localhost:8768", "[::1]:8768", "LOCALHOST", NAME, NAME + ":8768"]
)
def test_known_hosts_answer(client, host):
    assert client.get("/api/projects", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize(
    "host", ["evil.example", "127.0.0.1.evil.example", "evil.example:8768", "a@127.0.0.1", ""]
)
def test_rebound_host_is_refused(client, host):
    r = client.get("/api/projects", headers={"Host": host})
    assert r.status_code == 400
    assert r.json()["error"] == "host_not_allowed"


@pytest.mark.parametrize(
    "origin",
    ["https://evil.example", "null", "http://127.0.0.1:9999", "http://localhost:8768", "file://"],
)
def test_other_sites_cannot_write(client, origin):
    before = client.get("/api/projects").json()
    r = client.post("/api/projects", json={"name": "x"}, headers={"Origin": origin})
    assert r.status_code == 403
    assert client.get("/api/projects").json() == before


def test_same_origin_can_write(client):
    for host, origin in [
        ("127.0.0.1:8768", "http://127.0.0.1:8768"),
        (NAME + ":8768", f"https://{NAME}:8768"),
        (NAME, f"https://{NAME}"),
        (NAME + ":443", f"https://{NAME}"),
    ]:
        r = client.post(
            "/api/projects", json={"name": "x"}, headers={"Host": host, "Origin": origin}
        )
        assert r.status_code < 300, (host, r.text)


def test_cross_site_subresource_is_refused_but_a_link_works(client):
    bad = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "no-cors"}
    link = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate"}
    assert client.get("/api/projects", headers=bad).status_code == 403
    assert client.get("/api/health", headers=link).status_code == 200


def test_allowed_hosts_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("KASSITER_ALLOWED_HOSTS", f" {NAME} ,, other.example ")
    assert Settings.from_env().allowed_hosts == (NAME, "other.example")
