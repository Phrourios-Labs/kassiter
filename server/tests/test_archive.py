from __future__ import annotations

import copy
import hashlib
import io
import json
import re
import stat
import warnings
import zipfile
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from padstack_server import archive as archive_module
from padstack_server import store as store_module
from padstack_server.config import Settings
from padstack_server.main import create_app

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"fake image payload\x00\x01\x02"
TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$")
MARKS = [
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
    {"id": "m2", "kind": "text", "x": 0.2, "y": 0.3, "label": "hello"},
]


@pytest.fixture
def app(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path / "data", web_dist=tmp_path / "missing-web"
    )
    return create_app(settings)


@pytest.fixture
def client(app: Any) -> TestClient:
    return TestClient(app)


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


def _base_payload(name: str = "Old Bench") -> dict[str, Any]:
    return {
        "version": 1,
        "id": "seed-0000",
        "name": name,
        "mode": "lab",
        "lesson": None,
        "created_at": "2026-12-01T00:00:00Z",
        "updated_at": "2026-12-01T00:00:00Z",
        "revision": 7,
        "boards": [],
        "parts": [],
        "wires": [],
        "bench": {"power": False, "outputs": {}},
        "attachments": [],
        "notes": [],
    }


def _make_zip(entries: list[tuple[Any, bytes]]) -> bytes:
    buffer = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with zipfile.ZipFile(
            buffer, "w", compression=zipfile.ZIP_DEFLATED
        ) as zf:
            for name, content in entries:
                zf.writestr(name, content)
    return buffer.getvalue()


def _project_zip(payload: dict[str, Any], chat: Any = None) -> bytes:
    entries: list[tuple[Any, bytes]] = [
        ("project.json", json.dumps(payload).encode("utf-8"))
    ]
    if chat is not None:
        entries.append(("chat.json", json.dumps(chat).encode("utf-8")))
    return _make_zip(entries)


def _rewrite_zip(
    raw: bytes,
    *,
    replace: dict[str, bytes] | None = None,
    remove: set[str] | None = None,
) -> bytes:
    replacements = replace or {}
    removed = remove or set()
    with zipfile.ZipFile(io.BytesIO(raw)) as source:
        entries = [
            (info.filename, source.read(info)) for info in source.infolist()
        ]
    rewritten: list[tuple[Any, bytes]] = []
    for name, content in entries:
        if name in removed:
            continue
        rewritten.append((name, replacements.get(name, content)))
    return _make_zip(rewritten)


def _mark_encrypted(raw: bytes, target: str) -> bytes:
    data = bytearray(raw)
    offset = 0
    while True:
        idx = data.find(b"PK\x03\x04", offset)
        if idx == -1:
            break
        name_len = int.from_bytes(data[idx + 26 : idx + 28], "little")
        extra_len = int.from_bytes(data[idx + 28 : idx + 30], "little")
        comp_size = int.from_bytes(data[idx + 18 : idx + 22], "little")
        name = bytes(data[idx + 30 : idx + 30 + name_len]).decode()
        if name == target:
            flags = int.from_bytes(data[idx + 6 : idx + 8], "little")
            data[idx + 6 : idx + 8] = (flags | 1).to_bytes(2, "little")
        offset = idx + 30 + name_len + extra_len + comp_size
    offset = 0
    while True:
        idx = data.find(b"PK\x01\x02", offset)
        if idx == -1:
            break
        name_len = int.from_bytes(data[idx + 28 : idx + 30], "little")
        extra_len = int.from_bytes(data[idx + 30 : idx + 32], "little")
        comment_len = int.from_bytes(data[idx + 32 : idx + 34], "little")
        name = bytes(data[idx + 46 : idx + 46 + name_len]).decode()
        if name == target:
            flags = int.from_bytes(data[idx + 8 : idx + 10], "little")
            data[idx + 8 : idx + 10] = (flags | 1).to_bytes(2, "little")
        offset = idx + 46 + name_len + extra_len + comment_len
    return bytes(data)


def _project_with_content(
    client: TestClient,
) -> tuple[str, dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    created = client.post(
        "/api/projects", json={"name": "Archive Bench", "template": "blink-uno"}
    )
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    attachment_response = client.post(
        f"/api/projects/{project_id}/attachments",
        files={"file": ("board.png", PNG_BYTES, "image/png")},
    )
    assert attachment_response.status_code == 201, attachment_response.text
    attachment = attachment_response.json()["attachment"]
    annotations_response = client.put(
        f"/api/projects/{project_id}/attachments/{attachment['id']}/annotations",
        json={"annotations": MARKS},
    )
    assert annotations_response.status_code == 200, annotations_response.text
    project = copy.deepcopy(annotations_response.json())
    project["firmware"] = {
        "entry": "main.ino",
        "files": [
            {"path": "main.ino", "content": "void setup() {}\nvoid loop() {}\n"},
            {"path": "config.h", "content": "#define BLINK_MS 500\n"},
        ],
    }
    project["notes"] = ["note one"]
    project["parts"] = [
        {
            "id": "r1",
            "kind": "resistor",
            "name": "R1",
            "value": 220,
            "pins": {"a": "e14", "b": "e18"},
        }
    ]
    project["wires"] = [
        {"id": "w1", "from": "uno-1:D13", "to": "e14", "color": "amber"}
    ]
    project["bench"] = {"power": False, "outputs": {"D13": "high"}}
    saved = client.put(
        f"/api/projects/{project_id}",
        json={"project": project, "expected_revision": project["revision"]},
    )
    assert saved.status_code == 200, saved.text
    project = saved.json()
    messages = [
        {"role": "user", "content": "what is this?"},
        {
            "role": "assistant",
            "content": "Looks like a board.",
            "created_at": "2026-12-28T22:00:00Z",
        },
    ]
    chat = client.put(
        f"/api/projects/{project_id}/chat", json={"messages": messages}
    )
    assert chat.status_code == 200, chat.text
    return project_id, project, attachment, chat.json()["messages"]


def test_roundtrip_preserves_project_under_new_id_and_keeps_source(
    client: TestClient, tmp_path: Path
) -> None:
    project_id, project, attachment, messages = _project_with_content(client)
    source_dir = tmp_path / "data" / "projects" / project_id
    source_files = {
        "project.json": (source_dir / "project.json").read_bytes(),
        "chat.json": (source_dir / "chat.json").read_bytes(),
        attachment["file"]: (source_dir / attachment["file"]).read_bytes(),
    }

    response = client.get(f"/api/projects/{project_id}/archive.zip")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/zip")
    assert (
        response.headers["content-disposition"]
        == f'attachment; filename="{project_id}-padstack.zip"'
    )
    raw = response.content
    assert client.get(f"/api/projects/{project_id}/archive.zip").content == raw
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        names = set(zf.namelist())
        assert names == {"project.json", "chat.json", attachment["file"]}
        assert json.loads(zf.read("project.json")) == project
        assert json.loads(zf.read("chat.json")) == messages
        assert zf.read(attachment["file"]) == PNG_BYTES

    imported_response = client.post(
        "/api/projects/import",
        files={"file": ("backup.zip", raw, "application/zip")},
    )
    assert imported_response.status_code == 201, imported_response.text
    imported = imported_response.json()
    assert imported["id"] != project_id
    assert re.fullmatch(r"archive-bench-[0-9a-f]{4}", imported["id"])
    assert imported["version"] == 1
    assert imported["revision"] == 1
    assert TIMESTAMP_RE.match(imported["created_at"])
    assert TIMESTAMP_RE.match(imported["updated_at"])
    assert imported["created_at"] == imported["updated_at"]
    assert imported["created_at"] != project["created_at"]
    for key in (
        "name",
        "mode",
        "lesson",
        "boards",
        "parts",
        "wires",
        "bench",
        "firmware",
        "notes",
        "attachments",
    ):
        assert imported[key] == project[key]
    assert imported["attachments"][0]["annotations"] == project["attachments"][0][
        "annotations"
    ]
    assert client.get(f"/api/projects/{imported['id']}").json() == imported
    assert client.get(f"/api/projects/{imported['id']}/chat").json() == {
        "messages": messages
    }
    asset = client.get(
        f"/api/projects/{imported['id']}/assets/{Path(attachment['file']).name}"
    )
    assert asset.status_code == 200
    assert asset.content == PNG_BYTES

    for name, content in source_files.items():
        assert (source_dir / name).read_bytes() == content
    assert client.get(f"/api/projects/{project_id}/archive.zip").content == raw

    imported_dir = tmp_path / "data" / "projects" / imported["id"]
    assert (
        json.loads((imported_dir / "project.json").read_text(encoding="utf-8"))
        == imported
    )
    assert (imported_dir / attachment["file"]).read_bytes() == PNG_BYTES
    listed = {
        item["id"]
        for item in client.get("/api/projects").json()["projects"]
    }
    assert listed == {project_id, imported["id"]}


def test_old_project_without_firmware_or_chat_imports(
    client: TestClient,
) -> None:
    payload = _base_payload("Old Bench")
    response = client.post(
        "/api/projects/import",
        files={"file": ("old.zip", _project_zip(payload), "application/zip")},
    )
    assert response.status_code == 201, response.text
    imported = response.json()
    assert re.fullmatch(r"old-bench-[0-9a-f]{4}", imported["id"])
    assert imported["revision"] == 1
    assert "firmware" not in imported
    assert imported["name"] == "Old Bench"
    assert imported["mode"] == "lab"
    assert imported["lesson"] is None
    assert imported["boards"] == []
    assert imported["notes"] == []
    assert TIMESTAMP_RE.match(imported["created_at"])
    assert imported["created_at"] == imported["updated_at"]
    assert client.get(f"/api/projects/{imported['id']}/chat").json() == {
        "messages": []
    }


def test_export_missing_or_invalid_project_returns_404(
    client: TestClient,
) -> None:
    for path in (
        "/api/projects/missing-id/archive.zip",
        "/api/projects/Bad_ID/archive.zip",
        "/api/projects/..%2F..%2Fetc/archive.zip",
    ):
        _assert_error(client.get(path), 404, "not_found")


def test_export_skips_symlinked_asset_outside_project(
    client: TestClient, tmp_path: Path
) -> None:
    created = client.post("/api/projects", json={"name": "Symlink Bench"})
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    outside = tmp_path / "secret.txt"
    outside.write_text("outside data", encoding="utf-8")
    link = (
        tmp_path
        / "data"
        / "projects"
        / project_id
        / "assets"
        / "link.png"
    )
    link.symlink_to(outside)
    response = client.get(f"/api/projects/{project_id}/archive.zip")
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as zf:
        assert set(zf.namelist()) == {"project.json", "chat.json"}

    second = client.post("/api/projects", json={"name": "Linked Assets"})
    assert second.status_code == 201, second.text
    second_id = second.json()["id"]
    second_dir = tmp_path / "data" / "projects" / second_id
    (second_dir / "assets").rmdir()
    outside_dir = tmp_path / "outside-assets"
    outside_dir.mkdir()
    (outside_dir / "secret.png").write_bytes(PNG_BYTES)
    (second_dir / "assets").symlink_to(outside_dir)
    linked = client.get(f"/api/projects/{second_id}/archive.zip")
    assert linked.status_code == 200
    with zipfile.ZipFile(io.BytesIO(linked.content)) as zf:
        assert set(zf.namelist()) == {"project.json", "chat.json"}


@pytest.mark.parametrize(
    "entries",
    [
        [("chat.json", b"[]")],
        [("project.json", b"{not json")],
        [("project.json", b"[]")],
        [("project.json", b"{}"), ("chat.json", b'{"messages": []}')],
        [("project.json", b"{}"), ("chat.json", b"{bad")],
    ],
    ids=[
        "missing-project",
        "malformed-project",
        "project-not-object",
        "chat-not-list",
        "malformed-chat",
    ],
)
def test_import_rejects_malformed_archives(
    client: TestClient, entries: list[tuple[str, bytes]]
) -> None:
    response = client.post(
        "/api/projects/import",
        files={
            "file": ("bad.zip", _make_zip(entries), "application/zip")
        },
    )
    _assert_error(response, 400, "validation_error")
    assert client.get("/api/projects").json()["projects"] == []


def test_import_rejects_non_zip_upload(client: TestClient) -> None:
    response = client.post(
        "/api/projects/import",
        files={"file": ("bad.zip", b"not a zip archive", "application/zip")},
    )
    _assert_error(response, 400, "validation_error")


@pytest.mark.parametrize(
    "bad_name",
    [
        "../evil.txt",
        "assets/../evil.png",
        "assets/../../evil.png",
        "/absolute.png",
        "assets\\evil.png",
        "C:evil.txt",
        "assets/sub/evil.png",
        "notes.txt",
    ],
)
def test_import_rejects_unsafe_member_paths(
    client: TestClient, bad_name: str
) -> None:
    payload = _base_payload()
    raw = _make_zip(
        [
            ("project.json", json.dumps(payload).encode("utf-8")),
            ("chat.json", b"[]"),
            (bad_name, b"x"),
        ]
    )
    response = client.post(
        "/api/projects/import",
        files={"file": ("bad.zip", raw, "application/zip")},
    )
    _assert_error(response, 400, "validation_error")
    assert client.get("/api/projects").json()["projects"] == []


@pytest.mark.parametrize(
    "file_type",
    [stat.S_IFLNK, stat.S_IFIFO, stat.S_IFSOCK],
    ids=["symlink", "fifo", "socket"],
)
def test_import_rejects_symlink_and_special_members(
    client: TestClient, file_type: int
) -> None:
    info = zipfile.ZipInfo("assets/special.png")
    info.create_system = 3
    info.external_attr = (file_type | 0o777) << 16
    payload = _base_payload()
    raw = _make_zip(
        [
            ("project.json", json.dumps(payload).encode("utf-8")),
            ("chat.json", b"[]"),
            (info, b"/etc/passwd"),
        ]
    )
    response = client.post(
        "/api/projects/import",
        files={"file": ("bad.zip", raw, "application/zip")},
    )
    _assert_error(response, 400, "validation_error")


def test_import_rejects_encrypted_and_duplicate_members(
    client: TestClient,
) -> None:
    payload = _base_payload()
    raw = _make_zip(
        [
            ("project.json", json.dumps(payload).encode("utf-8")),
            ("chat.json", b"[]"),
            ("assets/secret.png", b"secret"),
        ]
    )
    encrypted = _mark_encrypted(raw, "assets/secret.png")
    response = client.post(
        "/api/projects/import",
        files={"file": ("encrypted.zip", encrypted, "application/zip")},
    )
    _assert_error(response, 400, "validation_error")

    duplicate = _make_zip(
        [
            ("project.json", json.dumps(payload).encode("utf-8")),
            ("chat.json", b"[]"),
            ("assets/dup.png", b"one"),
            ("assets/dup.png", b"two"),
        ]
    )
    response = client.post(
        "/api/projects/import",
        files={"file": ("duplicate.zip", duplicate, "application/zip")},
    )
    _assert_error(response, 400, "validation_error")
    assert client.get("/api/projects").json()["projects"] == []


def test_import_rejects_too_many_entries(client: TestClient) -> None:
    payload = _base_payload()
    entries: list[tuple[Any, bytes]] = [
        ("project.json", json.dumps(payload).encode("utf-8")),
        ("chat.json", b"[]"),
    ]
    entries.extend(
        (f"assets/a{index:04d}.png", b"")
        for index in range(archive_module.MAX_ARCHIVE_ENTRIES)
    )
    response = client.post(
        "/api/projects/import",
        files={
            "file": ("many.zip", _make_zip(entries), "application/zip")
        },
    )
    _assert_error(response, 413, "archive_too_large")
    assert client.get("/api/projects").json()["projects"] == []


def test_import_rejects_oversized_uncompressed_and_request(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = _base_payload()
    raw = _make_zip(
        [
            ("project.json", json.dumps(payload).encode("utf-8")),
            ("chat.json", b"[]"),
            ("assets/big.png", b"\x00" * 4096),
        ]
    )
    with monkeypatch.context() as patch:
        patch.setattr(archive_module, "MAX_ARCHIVE_UNCOMPRESSED_BYTES", 1024)
        response = client.post(
            "/api/projects/import",
            files={"file": ("zipbomb.zip", raw, "application/zip")},
        )
        _assert_error(response, 413, "archive_too_large")

    with monkeypatch.context() as patch:
        patch.setattr(archive_module, "MAX_ARCHIVE_REQUEST_BYTES", 128)
        response = client.post(
            "/api/projects/import",
            files={
                "file": ("oversized.zip", _project_zip(payload), "application/zip")
            },
        )
        _assert_error(response, 413, "archive_too_large")
    assert client.get("/api/projects").json()["projects"] == []


@pytest.mark.parametrize(
    "mutation",
    [
        lambda doc: doc.update(version=2),
        lambda doc: doc.update(mode="play"),
        lambda doc: doc.update(lesson="other"),
        lambda doc: doc.pop("bench"),
        lambda doc: doc.update(boards={}),
        lambda doc: doc.update(parts=None),
        lambda doc: doc.update(
            firmware={"entry": "main.ino", "files": []}
        ),
    ],
    ids=[
        "version",
        "mode",
        "lesson",
        "no-bench",
        "boards",
        "parts",
        "firmware",
    ],
)
def test_import_rejects_invalid_project_shape(
    client: TestClient, mutation: Any
) -> None:
    payload = _base_payload()
    mutation(payload)
    response = client.post(
        "/api/projects/import",
        files={
            "file": (
                "bad-shape.zip",
                _project_zip(payload, []),
                "application/zip",
            )
        },
    )
    _assert_error(response, 400, "validation_error")
    assert client.get("/api/projects").json()["projects"] == []


def test_import_requires_matching_attachment_files(
    client: TestClient,
) -> None:
    created = client.post("/api/projects", json={"name": "Asset Bench"})
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    upload = client.post(
        f"/api/projects/{project_id}/attachments",
        files={"file": ("board.png", PNG_BYTES, "image/png")},
    )
    assert upload.status_code == 201, upload.text
    attachment = upload.json()["attachment"]
    asset_name = attachment["file"]
    raw = client.get(f"/api/projects/{project_id}/archive.zip").content
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        project_payload = json.loads(zf.read("project.json"))

    missing = _rewrite_zip(raw, remove={asset_name})
    response = client.post(
        "/api/projects/import",
        files={"file": ("missing.zip", missing, "application/zip")},
    )
    _assert_error(response, 400, "validation_error")

    tampered = _rewrite_zip(
        raw, replace={asset_name: hashlib.sha256(b"other").digest()}
    )
    response = client.post(
        "/api/projects/import",
        files={"file": ("tampered.zip", tampered, "application/zip")},
    )
    _assert_error(response, 400, "validation_error")

    wrong_sha_payload = copy.deepcopy(project_payload)
    wrong_sha_payload["attachments"][0]["sha256"] = "0" * 64
    wrong_sha = _rewrite_zip(
        raw,
        replace={
            "project.json": json.dumps(wrong_sha_payload).encode("utf-8")
        },
    )
    response = client.post(
        "/api/projects/import",
        files={"file": ("wrong-sha.zip", wrong_sha, "application/zip")},
    )
    _assert_error(response, 400, "validation_error")

    wrong_bytes_payload = copy.deepcopy(project_payload)
    wrong_bytes_payload["attachments"][0]["bytes"] = len(PNG_BYTES) + 1
    wrong_bytes = _rewrite_zip(
        raw,
        replace={
            "project.json": json.dumps(wrong_bytes_payload).encode("utf-8")
        },
    )
    response = client.post(
        "/api/projects/import",
        files={"file": ("wrong-bytes.zip", wrong_bytes, "application/zip")},
    )
    _assert_error(response, 400, "validation_error")

    traversal_payload = copy.deepcopy(project_payload)
    traversal_payload["attachments"][0]["file"] = "assets/../evil.png"
    traversal = _rewrite_zip(
        raw,
        replace={
            "project.json": json.dumps(traversal_payload).encode("utf-8")
        },
    )
    response = client.post(
        "/api/projects/import",
        files={"file": ("traversal.zip", traversal, "application/zip")},
    )
    _assert_error(response, 400, "validation_error")
    assert len(client.get("/api/projects").json()["projects"]) == 1


def test_import_sanitizes_and_caps_chat(client: TestClient) -> None:
    payload = _base_payload("Chat Bench")
    chat: list[Any] = [
        {"role": "system", "content": "drop me"},
        {"role": "user", "content": 123},
        "not-an-object",
    ]
    chat.extend(
        {
            "role": "user" if index % 2 == 0 else "assistant",
            "content": f"m{index}",
        }
        for index in range(199)
    )
    chat.append({"role": "user", "content": "y" * 9000})
    response = client.post(
        "/api/projects/import",
        files={
            "file": (
                "chat.zip",
                _project_zip(payload, chat),
                "application/zip",
            )
        },
    )
    assert response.status_code == 201, response.text
    imported = response.json()
    messages = client.get(f"/api/projects/{imported['id']}/chat").json()[
        "messages"
    ]
    assert len(messages) == 200
    assert messages[0]["content"] == "m0"
    assert messages[-1]["role"] == "user"
    assert messages[-1]["content"] == "y" * 8000
    for message in messages:
        assert set(message) == {"role", "content", "created_at"}
        assert message["role"] in ("user", "assistant")
        assert TIMESTAMP_RE.match(message["created_at"])


def test_failed_import_cleans_up_staging(
    app: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = _project_zip(_base_payload("Cleanup Bench"))
    store = app.state.store
    real_write_json = store_module._atomic_write_json

    def fail_on_chat(path: Path, value: Any) -> None:
        if path.name == "chat.json":
            raise OSError("simulated write failure")
        real_write_json(path, value)

    with monkeypatch.context() as patch:
        patch.setattr(store_module, "_atomic_write_json", fail_on_chat)
        with pytest.raises(OSError):
            store.import_archive(raw)
    assert store.projects_dir.is_dir()
    assert list(store.projects_dir.iterdir()) == []
