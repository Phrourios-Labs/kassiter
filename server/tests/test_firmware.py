from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from padstack_server.api_projects import router
from padstack_server.store import ProjectStore


@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    return ProjectStore(tmp_path / "data")


@pytest.fixture
def client(store: ProjectStore) -> TestClient:
    app = FastAPI()
    app.state.store = store
    app.include_router(router)
    return TestClient(app)


def _create(client: TestClient, **body: Any) -> dict[str, Any]:
    response = client.post("/api/projects", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_new_projects_get_blink_sketch_firmware(client: TestClient) -> None:
    for template in ("blink-uno", "blank"):
        project = _create(client, template=template)
        firmware = project["firmware"]
        assert firmware["entry"] == "main.ino"
        assert len(firmware["files"]) == 1
        assert firmware["files"][0]["path"] == "main.ino"
        source = firmware["files"][0]["content"]
        assert "const int LED_PIN = 13;" in source
        assert "void setup()" in source
        assert "pinMode(LED_PIN, OUTPUT);" in source
        assert "void loop()" in source
        assert "digitalWrite(LED_PIN, HIGH);" in source
        assert "digitalWrite(LED_PIN, LOW);" in source
        assert "delay(1000);" in source

        fetched = client.get(f"/api/projects/{project['id']}")
        assert fetched.status_code == 200
        assert fetched.json()["firmware"] == firmware


def test_firmware_edit_saves_with_revision_and_conflict(client: TestClient) -> None:
    project = _create(client)
    project_id = project["id"]
    edited = copy.deepcopy(project)
    edited["firmware"] = {
        "entry": "main.ino",
        "files": [
            {"path": "main.ino", "content": "void setup() {}\nvoid loop() {}\n"},
            {"path": "notes.h", "content": "#define BLINK_MS 500\n"},
        ],
    }

    response = client.put(
        f"/api/projects/{project_id}",
        json={"project": edited, "expected_revision": 1},
    )
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["revision"] == 2
    assert saved["firmware"] == edited["firmware"]
    fetched = client.get(f"/api/projects/{project_id}").json()
    assert fetched["revision"] == 2
    assert fetched["firmware"] == edited["firmware"]

    stale = copy.deepcopy(project)
    stale["firmware"]["files"][0]["content"] = "// stale\n"
    conflict = client.put(
        f"/api/projects/{project_id}",
        json={"project": stale, "expected_revision": 1},
    )
    assert conflict.status_code == 409
    body = conflict.json()
    assert body["error"] == "conflict"
    assert body["project"]["revision"] == 2
    assert body["project"]["firmware"] == edited["firmware"]
    assert client.get(f"/api/projects/{project_id}").json()["firmware"] == edited["firmware"]


@pytest.mark.parametrize(
    "bad_firmware",
    [
        None,
        [],
        "main.ino",
        {},
        {"entry": "", "files": [{"path": "main.ino", "content": ""}]},
        {"entry": "main.ino", "files": []},
        {"entry": "main.ino", "files": "nope"},
        {"entry": "other.ino", "files": [{"path": "main.ino", "content": ""}]},
        {"entry": "main.ino", "files": ["main.ino"]},
        {"entry": "main.ino", "files": [{"path": "", "content": ""}]},
        {"entry": "main.ino", "files": [{"path": "main.ino"}]},
        {"entry": "main.ino", "files": [{"path": "main.ino", "content": 42}]},
        {
            "entry": "main.ino",
            "files": [
                {"path": "main.ino", "content": ""},
                {"path": "main.ino", "content": "duplicate"},
            ],
        },
    ],
)
def test_invalid_firmware_is_rejected_on_save(
    client: TestClient, bad_firmware: Any
) -> None:
    project = _create(client)
    project_id = project["id"]
    candidate = copy.deepcopy(project)
    candidate["firmware"] = bad_firmware
    response = client.put(
        f"/api/projects/{project_id}",
        json={"project": candidate, "expected_revision": 1},
    )
    assert response.status_code == 400, response.text
    body = response.json()
    assert body["error"] == "validation_error"
    assert body["message"]
    stored = client.get(f"/api/projects/{project_id}").json()
    assert stored["revision"] == 1
    assert stored["firmware"] == project["firmware"]


def test_old_project_without_firmware_loads_and_saves(
    client: TestClient, store: ProjectStore
) -> None:
    project = _create(client)
    project_id = project["id"]
    project_path = store.projects_dir / project_id / "project.json"
    on_disk = json.loads(project_path.read_text(encoding="utf-8"))
    del on_disk["firmware"]
    project_path.write_text(json.dumps(on_disk), encoding="utf-8")

    fetched = client.get(f"/api/projects/{project_id}")
    assert fetched.status_code == 200
    old = fetched.json()
    assert "firmware" not in old

    listing = client.get("/api/projects")
    assert listing.status_code == 200
    assert [item["id"] for item in listing.json()["projects"]] == [project_id]

    old["notes"] = ["kept"]
    saved_response = client.put(
        f"/api/projects/{project_id}",
        json={"project": old, "expected_revision": 1},
    )
    assert saved_response.status_code == 200, saved_response.text
    saved = saved_response.json()
    assert saved["revision"] == 2
    assert saved["notes"] == ["kept"]
    assert "firmware" not in saved

    with_firmware = copy.deepcopy(saved)
    with_firmware["firmware"] = {
        "entry": "main.ino",
        "files": [{"path": "main.ino", "content": "void setup() {}\nvoid loop() {}\n"}],
    }
    upgraded = client.put(
        f"/api/projects/{project_id}",
        json={"project": with_firmware, "expected_revision": 2},
    )
    assert upgraded.status_code == 200, upgraded.text
    assert upgraded.json()["revision"] == 3
    assert upgraded.json()["firmware"] == with_firmware["firmware"]
