from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from kassiter_server import __version__
from kassiter_server.build_steps import build_steps
from kassiter_server.config import Settings
from kassiter_server.fabrication import render_bom_csv
from kassiter_server.main import create_app

TOOL_NAMES = [
    "list_boards",
    "list_parts",
    "list_modules",
    "list_projects",
    "read_project",
    "check_circuit",
    "build_steps",
    "bom_csv",
]


def _blink_parts() -> list[dict[str, Any]]:
    return [
        {
            "id": "r1",
            "kind": "resistor",
            "name": "R1",
            "value": 220,
            "pins": {"a": "e14", "b": "e18"},
        },
        {
            "id": "d1",
            "kind": "led",
            "name": "D1",
            "color": "red",
            "pins": {"anode": "e20", "cathode": "e22"},
        },
    ]


def _blink_wires() -> list[dict[str, str]]:
    return [
        {"id": "w1", "from": "uno-1:D13", "to": "e14", "color": "amber"},
        {"id": "w2", "from": "e18", "to": "e20", "color": "amber"},
        {"id": "w3", "from": "e22", "to": "uno-1:GND1", "color": "black"},
    ]


def _settings(tmp_path: Path, **overrides) -> Settings:
    values = {"data_dir": tmp_path / "data", "web_dist": tmp_path / "missing-web"}
    values.update(overrides)
    return Settings(**values)


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(_settings(tmp_path)))


def _rpc(client: TestClient, payload: Any, **kwargs):
    return client.post("/mcp", json=payload, **kwargs)


def _call(
    client: TestClient,
    name: str,
    arguments: dict[str, Any] | None = None,
    msg_id: int = 1,
):
    payload: dict[str, Any] = {
        "jsonrpc": "2.0",
        "id": msg_id,
        "method": "tools/call",
        "params": {"name": name},
    }
    if arguments is not None:
        payload["params"]["arguments"] = arguments
    return _rpc(client, payload)


def _save_project(client: TestClient) -> dict[str, Any]:
    created = client.post("/api/projects", json={"name": "MCP Test"})
    assert created.status_code == 201, created.text
    project = created.json()
    changed = copy.deepcopy(project)
    changed["parts"] = _blink_parts()
    changed["wires"] = _blink_wires()
    changed["bench"] = {"power": False, "outputs": {"D13": "high"}}
    saved = client.put(
        f"/api/projects/{project['id']}",
        json={"project": changed, "expected_revision": project["revision"]},
    )
    assert saved.status_code == 200, saved.text
    return saved.json()


def _tool_text(response) -> tuple[str, dict[str, Any]]:
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["jsonrpc"] == "2.0"
    assert "error" not in body
    result = body["result"]
    assert result["isError"] is False
    assert len(result["content"]) == 1
    item = result["content"][0]
    assert item["type"] == "text"
    assert isinstance(item["text"], str)
    return item["text"], body


def test_initialize_and_protocol_version(client: TestClient) -> None:
    response = _rpc(
        client,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "0"},
            },
        },
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert "mcp-session-id" not in response.headers
    body = response.json()
    assert body == {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {
            "protocolVersion": "2025-03-26",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "kassiter", "version": __version__},
        },
    }

    default = _rpc(client, {"jsonrpc": "2.0", "id": 2, "method": "initialize"})
    assert default.status_code == 200
    assert default.json()["result"]["protocolVersion"] == "2025-06-18"

    odd = _rpc(
        client,
        {
            "jsonrpc": "2.0",
            "id": "abc",
            "method": "initialize",
            "params": {"protocolVersion": 5},
        },
    )
    assert odd.status_code == 200
    assert odd.json()["id"] == "abc"
    assert odd.json()["result"]["protocolVersion"] == "2025-06-18"


def test_notifications_return_202_with_empty_body(client: TestClient) -> None:
    for payload in [
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {}},
        {"jsonrpc": "2.0", "method": "unknown/notification"},
    ]:
        response = _rpc(client, payload)
        assert response.status_code == 202, payload
        assert response.content == b""


def test_ping(client: TestClient) -> None:
    response = _rpc(client, {"jsonrpc": "2.0", "id": 7, "method": "ping"})
    assert response.status_code == 200
    assert response.json() == {"jsonrpc": "2.0", "id": 7, "result": {}}


def test_tools_list_definitions(client: TestClient) -> None:
    response = _rpc(client, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    tools = response.json()["result"]["tools"]
    assert [tool["name"] for tool in tools] == TOOL_NAMES
    for tool in tools:
        assert set(tool) == {"name", "description", "inputSchema"}
        assert isinstance(tool["description"], str) and tool["description"]
        schema = tool["inputSchema"]
        assert schema["type"] == "object"
        assert isinstance(schema["properties"], dict)
    by_name = {tool["name"]: tool for tool in tools}
    for name in ("read_project", "check_circuit", "build_steps", "bom_csv"):
        assert by_name[name]["inputSchema"]["required"] == ["project_id"]
    for name in ("list_boards", "list_parts", "list_modules", "list_projects"):
        assert "required" not in by_name[name]["inputSchema"]


def test_tool_list_boards(client: TestClient) -> None:
    text, _ = _tool_text(_call(client, "list_boards"))
    boards = json.loads(text)
    assert isinstance(boards, list)
    by_template = {board["template"]: board for board in boards}
    assert {
        "arduino-uno-r3",
        "raspberry-pi-pico",
        "esp32-devkitc-v4",
        "esp32-devkit-v1",
    } <= set(by_template)
    uno = by_template["arduino-uno-r3"]
    assert uno["name"] == "Arduino Uno R3"
    assert uno["logic_v"] == 5.0
    assert {"pin": "5V", "voltage": 5.0, "resistance": 0.1} in uno["supplies"]
    pins = {pin["name"]: pin for pin in uno["pins"]}
    assert pins["D13"]["use"] == "gpio"
    assert pins["GND1"]["use"] == "gnd"
    assert pins["5V"]["use"] == "supply"
    assert pins["A0"]["use"] == "other"
    assert len(pins) == 32


def test_tool_list_parts(client: TestClient) -> None:
    text, _ = _tool_text(_call(client, "list_parts"))
    data = json.loads(text)
    parts = {entry["kind"]: entry for entry in data["parts"]}
    assert list(parts) == [
        "resistor",
        "led",
        "button",
        "capacitor",
        "electrolytic",
        "diode",
        "buzzer",
    ]
    assert parts["resistor"]["defaults"] == {"value": 220}
    assert parts["led"]["choices"] == ["red", "yellow", "green", "blue", "white"]
    assert parts["capacitor"]["pins"] == ["a", "b"]
    assert parts["capacitor"]["defaults"] == {"capacitance_nf": 100}
    assert parts["electrolytic"]["pins"] == ["plus", "minus"]
    assert parts["electrolytic"]["defaults"] == {
        "capacitance_uf": 10,
        "voltage": 25,
    }
    assert parts["diode"]["choices"] == ["1N4148", "1N4007"]
    assert parts["diode"]["defaults"] == {"model": "1N4007"}
    assert parts["buzzer"]["choices"] == [3.3, 5, 12]
    assert parts["buzzer"]["defaults"] == {"rated_v": 5}


def test_tool_list_projects_and_read_project(client: TestClient) -> None:
    project = _save_project(client)
    text, _ = _tool_text(_call(client, "list_projects"))
    listed = json.loads(text)["projects"]
    assert len(listed) == 1
    assert set(listed[0]) == {"id", "name", "mode", "revision", "updated_at"}
    assert listed[0]["id"] == project["id"]
    assert listed[0]["name"] == "MCP Test"
    assert listed[0]["mode"] == project["mode"]
    assert listed[0]["revision"] == project["revision"]
    assert isinstance(listed[0]["updated_at"], str)

    text, _ = _tool_text(
        _call(client, "read_project", {"project_id": project["id"]})
    )
    assert json.loads(text) == project


def test_tool_check_circuit(client: TestClient) -> None:
    project = _save_project(client)
    before = copy.deepcopy(project)
    text, _ = _tool_text(
        _call(client, "check_circuit", {"project_id": project["id"]})
    )
    data = json.loads(text)
    assert set(data) == {
        "status",
        "powered",
        "warnings",
        "nets",
        "supply",
        "resistors",
        "leds",
        "buttons",
        "capacitors",
        "diodes",
        "buzzers",
        "modules",
        "probes",
    }
    assert data["status"] == "off"
    assert data["powered"] is False
    assert data["warnings"] == []
    assert data["nets"]
    for net in data["nets"]:
        assert set(net) == {"id", "label", "kind"}
    assert data["supply"]["current_ma"] == 0.0
    assert [part["name"] for part in data["resistors"]] == ["R1"]
    assert [part["name"] for part in data["leds"]] == ["D1"]
    assert data["probes"]
    assert {"anchor", "net_id", "net_label", "kind", "voltage", "source"} <= set(
        data["probes"][0]
    )
    assert client.get(f"/api/projects/{project['id']}").json() == before


def test_tool_build_steps_and_bom_csv(client: TestClient) -> None:
    project = _save_project(client)
    text, _ = _tool_text(
        _call(client, "build_steps", {"project_id": project["id"]})
    )
    assert json.loads(text) == build_steps(project)

    text, _ = _tool_text(_call(client, "bom_csv", {"project_id": project["id"]}))
    assert text == render_bom_csv(project)
    assert text.startswith("Reference,Kind,Value,Notes\n")
    assert "R1,Resistor,220 ohm,part r1; e14 to e18" in text


def test_tool_failures_return_is_error(client: TestClient) -> None:
    project = _save_project(client)

    cases = [
        ("read_project", {"project_id": "missing-id"}),
        ("check_circuit", {"project_id": "missing-id"}),
        ("build_steps", {"project_id": "missing-id"}),
        ("bom_csv", {"project_id": "missing-id"}),
        ("read_project", {}),
        ("check_circuit", {"project_id": 5}),
        ("build_steps", {"project_id": ""}),
        ("bom_csv", {"project_id": "../escape"}),
        ("build_steps", None),
    ]
    for name, arguments in cases:
        response = _call(client, name, arguments)
        assert response.status_code == 200, (name, arguments, response.text)
        body = response.json()
        assert "error" not in body, (name, arguments, body)
        result = body["result"]
        assert result["isError"] is True, (name, arguments, body)
        content = result["content"]
        assert len(content) == 1 and content[0]["type"] == "text"
        assert isinstance(content[0]["text"], str) and content[0]["text"]
        if arguments and arguments.get("project_id") == "missing-id":
            assert "not found" in content[0]["text"].lower()

    not_object = _call(client, "read_project", None)
    body = not_object.json()
    assert body["result"]["isError"] is True
    # Extra JSON value instead of an object.
    response = _rpc(
        client,
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "read_project", "arguments": ["x"]},
        },
    )
    assert response.status_code == 200
    assert response.json()["result"]["isError"] is True
    assert project["id"]


def test_unknown_tool_and_unknown_method(client: TestClient) -> None:
    response = _call(client, "delete_project", {"project_id": "x"}, msg_id=11)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert body["id"] == 11
    assert "result" not in body
    assert body["error"]["code"] == -32602
    assert isinstance(body["error"]["message"], str)

    missing_name = _rpc(
        client,
        {
            "jsonrpc": "2.0",
            "id": 12,
            "method": "tools/call",
            "params": {},
        },
    )
    assert missing_name.status_code == 200
    assert missing_name.json()["error"]["code"] == -32602

    unknown = _rpc(
        client, {"jsonrpc": "2.0", "id": 13, "method": "resources/list"}
    )
    assert unknown.status_code == 200
    assert unknown.json()["error"]["code"] == -32601
    assert "resources/list" in unknown.json()["error"]["message"]


def test_parse_and_invalid_request_errors(client: TestClient) -> None:
    parse_error = client.post(
        "/mcp",
        content=b"{not json",
        headers={"content-type": "application/json"},
    )
    assert parse_error.status_code == 400
    assert parse_error.headers["content-type"].startswith("application/json")
    body = parse_error.json()
    assert body["jsonrpc"] == "2.0"
    assert body["id"] is None
    assert body["error"]["code"] == -32700

    bad_utf8 = client.post(
        "/mcp",
        content=b"\xff\xfe",
        headers={"content-type": "application/json"},
    )
    assert bad_utf8.status_code == 400
    assert bad_utf8.json()["error"]["code"] == -32700

    invalid_payloads: list[Any] = [
        [],
        "ping",
        {"jsonrpc": "1.0", "id": 1, "method": "ping"},
        {"jsonrpc": "2.0", "id": 1},
        {"id": 1, "method": "ping"},
        {"jsonrpc": "2.0", "id": 1, "method": 5},
    ]
    for payload in invalid_payloads:
        response = _rpc(client, payload)
        assert response.status_code == 400, payload
        assert response.headers["content-type"].startswith("application/json")
        body = response.json()
        assert body["error"]["code"] == -32600, (payload, body)


def test_no_tool_mutates_a_stored_project(client: TestClient) -> None:
    project = _save_project(client)
    project_id = project["id"]
    before = copy.deepcopy(project)
    calls = [
        ("list_boards", None),
        ("list_parts", None),
        ("list_modules", None),
        ("list_projects", None),
        ("read_project", {"project_id": project_id}),
        ("check_circuit", {"project_id": project_id}),
        ("build_steps", {"project_id": project_id}),
        ("bom_csv", {"project_id": project_id}),
    ]
    for name, arguments in calls:
        _tool_text(_call(client, name, arguments))
    assert client.get(f"/api/projects/{project_id}").json() == before
    listed = client.get("/api/projects").json()["projects"]
    assert listed[0]["revision"] == before["revision"]


def test_mcp_and_build_routes_work_before_static_mount(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><h1>Kassiter</h1>", encoding="utf-8")
    client = TestClient(create_app(_settings(tmp_path, web_dist=dist)))
    ping = _rpc(client, {"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert ping.status_code == 200
    assert ping.json()["result"] == {}

    created = client.post("/api/projects", json={"name": "Static"})
    assert created.status_code == 201
    project = created.json()
    steps = client.get(f"/api/projects/{project['id']}/build-steps")
    assert steps.status_code == 200
    assert steps.json()["project_id"] == project["id"]
    markdown = client.get(f"/api/projects/{project['id']}/export/build-steps.md")
    assert markdown.status_code == 200
    assert markdown.headers["content-type"] == "text/markdown; charset=utf-8"
    assert client.get("/").status_code == 200
