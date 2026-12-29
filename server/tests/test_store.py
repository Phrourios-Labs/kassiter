from __future__ import annotations

import copy
import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from padstack_server import store as store_module
from padstack_server.api_projects import router
from padstack_server.store import (
    ProjectConflict,
    ProjectNotFound,
    ProjectStore,
)

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"fake image payload\x00\x01\x02"
TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$")


@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    return ProjectStore(tmp_path / "data")


@pytest.fixture
def client(store: ProjectStore) -> TestClient:
    app = FastAPI()
    app.state.store = store
    app.include_router(router)
    return TestClient(app)


@pytest.fixture
def bare_client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def _create(client: TestClient, **body: Any) -> dict[str, Any]:
    response = client.post("/api/projects", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _assert_error(
    response: Any, status_code: int, code: str | None = None
) -> dict[str, Any]:
    assert response.status_code == status_code, response.text
    body = response.json()
    assert isinstance(body, dict)
    assert isinstance(body.get("error"), str) and body["error"]
    assert isinstance(body.get("message"), str) and body["message"]
    if code is not None:
        assert body["error"] == code
    return body


def _project_with_attachment(
    client: TestClient,
) -> tuple[str, str, dict[str, Any]]:
    created = _create(client)
    project_id = created["id"]
    response = client.post(
        f"/api/projects/{project_id}/attachments",
        files={"file": ("board.png", PNG_BYTES, "image/png")},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    return project_id, body["attachment"]["id"], body["project"]


def test_create_blink_and_blank_templates(client: TestClient) -> None:
    blink = _create(client)
    assert blink["version"] == 1
    assert re.fullmatch(r"blink-on-uno-[0-9a-f]{4}", blink["id"])
    assert blink["name"] == "Blink on Uno"
    assert blink["mode"] == "learn"
    assert blink["lesson"] == "blink-uno"
    assert blink["revision"] == 1
    assert TIMESTAMP_RE.match(blink["created_at"])
    assert TIMESTAMP_RE.match(blink["updated_at"])
    assert blink["created_at"] == blink["updated_at"]
    assert blink["boards"] == [
        {
            "id": "uno-1",
            "template": "arduino-uno-r3",
            "position": [-8.4, 0, -4.6],
            "rotation": [0, 0.28, 0],
        }
    ]
    assert blink["parts"] == []
    assert blink["wires"] == []
    assert blink["attachments"] == []
    assert blink["notes"] == []
    assert blink["bench"] == {"power": False, "outputs": {"D13": "high"}}

    blank = _create(client, template="blank")
    assert re.fullmatch(r"lab-bench-[0-9a-f]{4}", blank["id"])
    assert blank["name"] == "Lab bench"
    assert blank["mode"] == "lab"
    assert blank["lesson"] is None
    assert blank["bench"] == {"power": False, "outputs": {}}
    assert blank["boards"] == blink["boards"]
    assert blank["parts"] == []
    assert blank["wires"] == []

    custom = _create(client, template="blank", name="Desk Lab")
    assert custom["name"] == "Desk Lab"
    assert re.fullmatch(r"desk-lab-[0-9a-f]{4}", custom["id"])

    response = client.post("/api/projects", json={"template": "nope"})
    _assert_error(response, 400, "validation_error")


def test_create_project_unique_ids_and_collision_reroll(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ProjectStore(tmp_path)
    ids = {store.create_project(name="Bench")["id"] for _ in range(12)}
    assert len(ids) == 12

    sequence = iter(["abcd", "abcd", "1234"])
    monkeypatch.setattr(
        store_module.secrets, "token_hex", lambda n=0: next(sequence)
    )
    first = store.create_project()
    second = store.create_project()
    assert first["id"] == "blink-on-uno-abcd"
    assert second["id"] == "blink-on-uno-1234"


def test_list_projects_sorted_summary(client: TestClient) -> None:
    first = _create(client, name="First")
    time.sleep(0.002)
    second = _create(client, name="Second")

    response = client.get("/api/projects")
    assert response.status_code == 200
    projects = response.json()["projects"]
    assert [project["id"] for project in projects] == [second["id"], first["id"]]
    assert set(projects[0]) == {
        "id",
        "name",
        "mode",
        "lesson",
        "updated_at",
        "revision",
    }

    time.sleep(0.002)
    updated = copy.deepcopy(first)
    updated["notes"] = ["updated"]
    response = client.put(
        f"/api/projects/{first['id']}",
        json={"project": updated, "expected_revision": 1},
    )
    assert response.status_code == 200, response.text
    projects = client.get("/api/projects").json()["projects"]
    assert [project["id"] for project in projects] == [first["id"], second["id"]]
    assert projects[0]["revision"] == 2


def test_get_missing_and_traversal(client: TestClient, store: ProjectStore) -> None:
    _assert_error(client.get("/api/projects/missing-id"), 404, "not_found")
    _assert_error(
        client.get("/api/projects/..%2F..%2Fetc%2Fpasswd"), 404, "not_found"
    )
    _assert_error(client.get("/api/projects/..%5Csecret"), 404, "not_found")
    _assert_error(client.get("/api/projects/Bad_ID"), 404, "not_found")
    with pytest.raises(ProjectNotFound):
        store.get_project("../secret")
    with pytest.raises(ProjectNotFound):
        store.get_project("UPPER")


def test_save_project_updates_revision_and_keeps_identity(
    client: TestClient,
) -> None:
    created = _create(client, name="Board One")
    changed = copy.deepcopy(created)
    changed["id"] = "evil-id"
    changed["created_at"] = "2000-01-01T00:00:00Z"
    changed["parts"] = [
        {
            "id": "r1",
            "kind": "resistor",
            "name": "R1",
            "value": 220,
            "pins": {"a": "e14", "b": "e18"},
        }
    ]
    changed["future_section"] = {"kept": True}
    time.sleep(0.002)
    response = client.put(
        f"/api/projects/{created['id']}",
        json={"project": changed, "expected_revision": 1},
    )
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["id"] == created["id"]
    assert saved["created_at"] == created["created_at"]
    assert saved["revision"] == 2
    assert TIMESTAMP_RE.match(saved["updated_at"])
    assert saved["updated_at"] != created["updated_at"]
    assert saved["parts"] == changed["parts"]
    assert saved["future_section"] == {"kept": True}
    assert client.get(f"/api/projects/{created['id']}").json() == saved

    # Saving without expected_revision still increments the revision.
    response = client.put(
        f"/api/projects/{created['id']}", json={"project": saved}
    )
    assert response.status_code == 200, response.text
    assert response.json()["revision"] == 3


def test_save_project_conflict_returns_current(
    client: TestClient, store: ProjectStore
) -> None:
    created = _create(client)
    updated = copy.deepcopy(created)
    updated["name"] = "Second"
    response = client.put(
        f"/api/projects/{created['id']}",
        json={"project": updated, "expected_revision": 1},
    )
    assert response.status_code == 200, response.text
    second = response.json()

    stale = copy.deepcopy(created)
    stale["name"] = "Stale"
    response = client.put(
        f"/api/projects/{created['id']}",
        json={"project": stale, "expected_revision": 1},
    )
    body = _assert_error(response, 409, "conflict")
    assert body["project"] == second
    assert body["project"]["revision"] == 2

    with pytest.raises(ProjectConflict) as excinfo:
        store.save_project(created["id"], stale, expected_revision=1)
    assert excinfo.value.current["revision"] == 2
    assert client.get(f"/api/projects/{created['id']}").json()["name"] == "Second"


@pytest.mark.parametrize(
    "mutation",
    [
        lambda doc: doc.update(version=2),
        lambda doc: doc.update(mode="play"),
        lambda doc: doc.update(lesson="other"),
        lambda doc: doc.update(boards={}),
        lambda doc: doc.update(parts=None),
        lambda doc: doc.update(wires="x"),
        lambda doc: doc.update(attachments={}),
        lambda doc: doc.update(notes=1),
        lambda doc: doc.update(bench=[]),
        lambda doc: doc.pop("lesson"),
        lambda doc: doc.pop("bench"),
    ],
    ids=[
        "version",
        "mode",
        "lesson",
        "boards",
        "parts",
        "wires",
        "attachments",
        "notes",
        "bench",
        "no-lesson",
        "no-bench",
    ],
)
def test_save_project_rejects_invalid_shape(
    client: TestClient, mutation: Any
) -> None:
    created = _create(client)
    changed = copy.deepcopy(created)
    mutation(changed)
    response = client.put(
        f"/api/projects/{created['id']}",
        json={"project": changed, "expected_revision": 1},
    )
    _assert_error(response, 400, "validation_error")
    after = client.get(f"/api/projects/{created['id']}").json()
    assert after["revision"] == 1


def test_save_unknown_project_returns_404(client: TestClient) -> None:
    response = client.put("/api/projects/no-such-id", json={"project": {}})
    _assert_error(response, 404, "not_found")


def test_attachment_upload_fetch_and_metadata(
    client: TestClient, store: ProjectStore
) -> None:
    created = _create(client)
    project_id = created["id"]
    response = client.post(
        f"/api/projects/{project_id}/attachments",
        files={"file": ("photo.png", PNG_BYTES, "image/png")},
        data={"kind": "board-photo"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    attachment = body["attachment"]
    project = body["project"]
    assert re.fullmatch(r"att-[0-9a-f]{8}", attachment["id"])
    assert attachment["file"] == f"assets/{attachment['id']}.png"
    assert attachment["kind"] == "board-photo"
    assert attachment["mime"] == "image/png"
    assert attachment["bytes"] == len(PNG_BYTES)
    assert attachment["sha256"] == hashlib.sha256(PNG_BYTES).hexdigest()
    assert TIMESTAMP_RE.match(attachment["created_at"])
    assert attachment["annotations"] == []
    assert project["revision"] == 2
    assert project["attachments"] == [attachment]

    stored = store.data_dir / "projects" / project_id / attachment["file"]
    assert stored.read_bytes() == PNG_BYTES

    filename = Path(attachment["file"]).name
    asset = client.get(f"/api/projects/{project_id}/assets/{filename}")
    assert asset.status_code == 200
    assert asset.content == PNG_BYTES
    assert asset.headers["content-type"].startswith("image/png")
    assert (
        asset.headers["content-disposition"] == f'inline; filename="{filename}"'
    )


@pytest.mark.parametrize(
    ("filename", "mime", "stored_ext"),
    [
        ("a.png", "image/png", "png"),
        ("a.jpg", "image/jpeg", "jpg"),
        ("a.jpeg", "image/jpeg", "jpg"),
        ("a.webp", "image/webp", "webp"),
        ("a.gif", "image/gif", "gif"),
    ],
)
def test_attachment_supported_extensions(
    client: TestClient, filename: str, mime: str, stored_ext: str
) -> None:
    created = _create(client)
    project_id = created["id"]
    response = client.post(
        f"/api/projects/{project_id}/attachments",
        files={"file": (filename, PNG_BYTES, "application/octet-stream")},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    attachment = body["attachment"]
    assert attachment["mime"] == mime
    assert attachment["file"].endswith(f".{stored_ext}")
    assert attachment["kind"] == "board-photo"

    fetch = client.get(
        f"/api/projects/{project_id}/assets/{Path(attachment['file']).name}"
    )
    assert fetch.status_code == 200
    assert fetch.content == PNG_BYTES
    assert fetch.headers["content-type"].startswith(mime)


def test_attachment_errors(client: TestClient, store: ProjectStore) -> None:
    created = _create(client)
    project_id = created["id"]
    url = f"/api/projects/{project_id}/attachments"

    response = client.post(
        url, files={"file": ("notes.txt", b"hello", "text/plain")}
    )
    _assert_error(response, 415, "unsupported_media_type")
    response = client.post(
        url,
        files={"file": ("noext", b"hello", "application/octet-stream")},
    )
    _assert_error(response, 415, "unsupported_media_type")
    response = client.post(url, files={"file": ("empty.png", b"", "image/png")})
    _assert_error(response, 400, "validation_error")
    response = client.post(url, data={"kind": "board-photo"})
    _assert_error(response, 400, "validation_error")

    big = b"\x00" * (15 * 1024 * 1024 + 1)
    response = client.post(
        url, files={"file": ("big.png", big, "image/png")}
    )
    _assert_error(response, 413, "attachment_too_large")

    project = client.get(f"/api/projects/{project_id}").json()
    assert project["revision"] == 1
    assert project["attachments"] == []
    assets_dir = store.data_dir / "projects" / project_id / "assets"
    assert list(assets_dir.iterdir()) == []

    response = client.post(
        "/api/projects/missing-id/attachments",
        files={"file": ("a.png", PNG_BYTES, "image/png")},
    )
    _assert_error(response, 404, "not_found")


def test_asset_traversal_and_missing(client: TestClient, store: ProjectStore) -> None:
    created = _create(client)
    project_id = created["id"]
    for url in [
        f"/api/projects/{project_id}/assets/..%2Fproject.json",
        f"/api/projects/{project_id}/assets/%2e%2e%2fproject.json",
        f"/api/projects/{project_id}/assets/..%5Cproject.json",
        f"/api/projects/{project_id}/assets/missing.png",
        "/api/projects/missing-id/assets/none.png",
    ]:
        _assert_error(client.get(url), 404, "not_found")
    with pytest.raises(FileNotFoundError):
        store.asset_path(project_id, "../project.json")
    with pytest.raises(FileNotFoundError):
        store.asset_path(project_id, "missing.png")
    with pytest.raises(ProjectNotFound):
        store.asset_path("missing-id", "a.png")


VALID_MARKS = [
    {
        "id": "m1",
        "kind": "box",
        "x": 0.1,
        "y": 0.2,
        "w": 0.3,
        "h": 0.2,
        "label": "U1 regulator",
        "color": "amber",
        "source": "agent",
        "certainty": "inferred",
    },
    {"id": "m2", "kind": "pin", "x": 0.5, "y": 0.5, "r": 0.05, "label": "pin"},
    {"id": "m3", "kind": "arrow", "x": 0.1, "y": 0.1, "x2": 0.9, "y2": 0.9},
    {"id": "m4", "kind": "text", "x": 0.2, "y": 0.3, "label": "hello"},
    {
        "id": "m5",
        "kind": "box",
        "x": 0.0,
        "y": 0.0,
        "w": 1.0,
        "h": 1.0,
        "label": "L" * 200,
        "color": "c" * 32,
    },
    {"id": "m6", "kind": "pin", "x": 0.0, "y": 1.0, "r": 0.2},
]


def test_annotations_accept_and_persist(
    client: TestClient, store: ProjectStore
) -> None:
    project_id, attachment_id, project = _project_with_attachment(client)
    assert project["revision"] == 2
    url = (
        f"/api/projects/{project_id}/attachments/{attachment_id}/annotations"
    )
    response = client.put(url, json={"annotations": VALID_MARKS})
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["revision"] == 3
    saved_marks = updated["attachments"][0]["annotations"]
    assert len(saved_marks) == len(VALID_MARKS)
    assert saved_marks[0] == VALID_MARKS[0]
    for mark in saved_marks[1:]:
        assert mark["source"] == "user"
        assert mark["certainty"] == "unknown"
    assert saved_marks[3]["label"] == "hello"

    fetched = client.get(f"/api/projects/{project_id}").json()
    assert fetched["revision"] == 3
    assert fetched["attachments"][0]["annotations"] == saved_marks
    on_disk = json.loads(
        (store.data_dir / "projects" / project_id / "project.json").read_text(
            encoding="utf-8"
        )
    )
    assert on_disk["attachments"][0]["annotations"] == saved_marks

    response = client.put(url, json={"annotations": []})
    assert response.status_code == 200, response.text
    cleared = response.json()
    assert cleared["revision"] == 4
    assert cleared["attachments"][0]["annotations"] == []


def test_annotations_reject_invalid_marks(client: TestClient) -> None:
    project_id, attachment_id, project = _project_with_attachment(client)
    assert project["revision"] == 2
    url = (
        f"/api/projects/{project_id}/attachments/{attachment_id}/annotations"
    )
    invalid: list[Any] = [
        {"id": "", "kind": "box", "x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2},
        {"id": "m", "kind": "box", "x": 0.1, "y": 0.1, "w": 0.2},
        {"id": "m", "kind": "box", "x": 1.2, "y": 0.1, "w": 0.2, "h": 0.2},
        {"id": "m", "kind": "box", "x": 0.9, "y": 0.1, "w": 0.2, "h": 0.2},
        {"id": "m", "kind": "box", "x": 0.1, "y": 0.9, "w": 0.2, "h": 0.2},
        {"id": "m", "kind": "box", "x": -0.1, "y": 0.1, "w": 0.2, "h": 0.2},
        {"id": "m", "kind": "box", "x": 0.1, "y": 0.1, "w": 0, "h": 0.2},
        {"id": "m", "kind": "pin", "x": 0.5, "y": 0.5, "r": 0},
        {"id": "m", "kind": "pin", "x": 0.5, "y": 0.5, "r": 0.3},
        {"id": "m", "kind": "pin", "x": 1.5, "y": 0.5},
        {"id": "m", "kind": "arrow", "x": 0.1, "y": 0.1, "x2": 1.1, "y2": 0.2},
        {"id": "m", "kind": "text", "x": 0.1, "y": 0.1},
        {"id": "m", "kind": "text", "x": 0.1, "y": 0.1, "label": ""},
        {
            "id": "m",
            "kind": "box",
            "x": 0.1,
            "y": 0.1,
            "w": 0.2,
            "h": 0.2,
            "label": "x" * 201,
        },
        {
            "id": "m",
            "kind": "box",
            "x": 0.1,
            "y": 0.1,
            "w": 0.2,
            "h": 0.2,
            "source": "robot",
        },
        {
            "id": "m",
            "kind": "box",
            "x": 0.1,
            "y": 0.1,
            "w": 0.2,
            "h": 0.2,
            "certainty": "sure",
        },
        {
            "id": "m",
            "kind": "box",
            "x": 0.1,
            "y": 0.1,
            "w": 0.2,
            "h": 0.2,
            "color": "c" * 33,
        },
        {"id": "m", "kind": "triangle", "x": 0.1, "y": 0.1},
        "not-an-object",
    ]
    for mark in invalid:
        response = client.put(url, json={"annotations": [mark]})
        _assert_error(response, 400, "validation_error")
    response = client.put(url, json={"annotations": {"bad": True}})
    _assert_error(response, 400, "validation_error")

    response = client.put(
        f"/api/projects/{project_id}/attachments/att-00000000/annotations",
        json={"annotations": []},
    )
    _assert_error(response, 404, "not_found")
    response = client.put(
        "/api/projects/missing-id/attachments/att-00000000/annotations",
        json={"annotations": []},
    )
    _assert_error(response, 404, "not_found")

    after = client.get(f"/api/projects/{project_id}").json()
    assert after["revision"] == 2
    assert after["attachments"][0]["annotations"] == []


def test_chat_empty_save_and_persist(
    client: TestClient, store: ProjectStore
) -> None:
    created = _create(client)
    project_id = created["id"]
    response = client.get(f"/api/projects/{project_id}/chat")
    assert response.status_code == 200
    assert response.json() == {"messages": []}
    _assert_error(client.get("/api/projects/missing-id/chat"), 404, "not_found")

    messages = [
        {"role": "user", "content": "hello"},
        {
            "role": "assistant",
            "content": "hi there",
            "created_at": "2026-12-28T22:00:00Z",
        },
    ]
    response = client.put(
        f"/api/projects/{project_id}/chat", json={"messages": messages}
    )
    assert response.status_code == 200, response.text
    saved = response.json()["messages"]
    assert len(saved) == 2
    assert saved[0]["role"] == "user"
    assert saved[0]["content"] == "hello"
    assert TIMESTAMP_RE.match(saved[0]["created_at"])
    assert saved[1] == messages[1]
    assert client.get(f"/api/projects/{project_id}/chat").json() == {
        "messages": saved
    }
    # Chat saves do not touch the project revision.
    assert client.get(f"/api/projects/{project_id}").json()["revision"] == 1
    on_disk = json.loads(
        (store.data_dir / "projects" / project_id / "chat.json").read_text(
            encoding="utf-8"
        )
    )
    assert on_disk == saved


def test_chat_truncates_to_last_200(
    client: TestClient, store: ProjectStore
) -> None:
    created = _create(client)
    project_id = created["id"]
    messages = [
        {
            "role": "user" if index % 2 == 0 else "assistant",
            "content": f"m{index}",
        }
        for index in range(205)
    ]
    response = client.put(
        f"/api/projects/{project_id}/chat", json={"messages": messages}
    )
    assert response.status_code == 200, response.text
    saved = response.json()["messages"]
    assert len(saved) == 200
    assert saved[0]["content"] == "m5"
    assert saved[-1]["content"] == "m204"
    on_disk = json.loads(
        (store.data_dir / "projects" / project_id / "chat.json").read_text(
            encoding="utf-8"
        )
    )
    assert len(on_disk) == 200


def test_chat_validation(client: TestClient) -> None:
    created = _create(client)
    project_id = created["id"]
    url = f"/api/projects/{project_id}/chat"
    bad_payloads = [
        {"messages": [{"role": "system", "content": "nope"}]},
        {"messages": [{"role": "user", "content": "a" * 8001}]},
        {"messages": [{"role": "user", "content": 123}]},
        {"messages": [{"role": "user"}]},
        {"messages": [{"role": "user", "content": "hi", "created_at": 123}]},
        {"messages": "not-a-list"},
        {"messages": ["not-an-object"]},
        {},
    ]
    for payload in bad_payloads:
        response = client.put(url, json=payload)
        _assert_error(response, 400, "validation_error")
    response = client.put(url, content=b"")
    body = _assert_error(response, 400)
    assert body["error"] in {"invalid_json", "validation_error"}

    response = client.put(
        url, json={"messages": [{"role": "user", "content": "a" * 8000}]}
    )
    assert response.status_code == 200, response.text
    assert len(client.get(url).json()["messages"]) == 1

    response = client.put("/api/projects/missing-id/chat", json={"messages": []})
    _assert_error(response, 404, "not_found")


def test_store_unavailable_returns_503(bare_client: TestClient) -> None:
    endpoints = [
        ("get", "/api/projects", {}),
        ("post", "/api/projects", {"json": {}}),
        ("get", "/api/projects/abc", {}),
        ("put", "/api/projects/abc", {"json": {"project": {}}}),
        ("post", "/api/projects/abc/attachments", {}),
        ("get", "/api/projects/abc/assets/x.png", {}),
        (
            "put",
            "/api/projects/abc/attachments/att-00000000/annotations",
            {"json": {"annotations": []}},
        ),
        ("get", "/api/projects/abc/chat", {}),
        ("put", "/api/projects/abc/chat", {"json": {"messages": []}}),
    ]
    for method, path, kwargs in endpoints:
        response = getattr(bare_client, method)(path, **kwargs)
        _assert_error(response, 503, "store_unavailable")


def test_atomic_save_leaves_readable_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ProjectStore(tmp_path)
    created = store.create_project(name="Atomic Test")
    project_id = created["id"]
    path = store.data_dir / "projects" / project_id / "project.json"
    original_text = path.read_text(encoding="utf-8")
    assert json.loads(original_text)["name"] == "Atomic Test"

    updated = copy.deepcopy(created)
    updated["name"] = "Changed"

    def fail_replace(src: Any, dst: Any) -> None:
        raise OSError("simulated replace failure")

    with monkeypatch.context() as patch:
        patch.setattr(store_module.os, "replace", fail_replace)
        with pytest.raises(OSError):
            store.save_project(project_id, updated)

    after_failure = path.read_text(encoding="utf-8")
    assert after_failure == original_text
    assert json.loads(after_failure)["name"] == "Atomic Test"
    known = {"project.json", "assets", "chat.json"}
    assert [p.name for p in path.parent.iterdir() if p.name not in known] == []

    saved = store.save_project(project_id, updated)
    assert saved["revision"] == 2
    final = json.loads(path.read_text(encoding="utf-8"))
    assert final["name"] == "Changed"
    assert final["revision"] == 2
    assert [p.name for p in path.parent.iterdir() if p.name not in known] == []
