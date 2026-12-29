from __future__ import annotations

import copy
import csv
import io
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from padstack_server.config import Settings
from padstack_server.fabrication import (
    build_bom_rows,
    build_netlist,
    render_bom_csv,
    render_build_sheet,
)
from padstack_server.main import create_app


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


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    settings = Settings(
        data_dir=tmp_path / "data", web_dist=tmp_path / "missing-web"
    )
    return TestClient(create_app(settings))


def _create_blink(
    client: TestClient,
    parts: list[dict[str, Any]] | None = None,
    wires: list[dict[str, Any]] | None = None,
    power: bool = False,
) -> dict[str, Any]:
    created = client.post("/api/projects", json={"name": "Blink Test"})
    assert created.status_code == 201, created.text
    project = created.json()
    changed = copy.deepcopy(project)
    changed["parts"] = _blink_parts() if parts is None else parts
    changed["wires"] = _blink_wires() if wires is None else wires
    changed["bench"] = {"power": power, "outputs": {"D13": "high"}}
    saved = client.put(
        f"/api/projects/{project['id']}",
        json={"project": changed, "expected_revision": project["revision"]},
    )
    assert saved.status_code == 200, saved.text
    return saved.json()


def test_netlist_structure_and_nets(client: TestClient) -> None:
    project = _create_blink(client)
    response = client.get(f"/api/projects/{project['id']}/export/netlist.json")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["content-disposition"] == (
        f'attachment; filename="{project["id"]}-netlist.json"'
    )
    netlist = response.json()
    assert netlist["version"] == 1
    assert netlist["project"] == {
        "id": project["id"],
        "name": "Blink Test",
        "revision": 2,
    }
    assert [board["id"] for board in netlist["boards"]] == ["uno-1"]
    board = netlist["boards"][0]
    assert board["template"] == "arduino-uno-r3"
    assert board["name"] == "Arduino Uno R3"
    assert "uno-1:D13" in board["pins"]
    assert len(board["pins"]) == 32

    assert [c["ref"] for c in netlist["components"]] == ["R1", "D1"]
    resistor, led = netlist["components"]
    assert resistor["kind"] == "resistor"
    assert resistor["id"] == "r1"
    assert resistor["value"] == 220
    assert set(resistor["pins"]) == {"a", "b"}
    assert led["kind"] == "led"
    assert led["color"] == "red"
    assert set(led["pins"]) == {"anode", "cathode"}

    nets_by_anchor: dict[str, dict[str, Any]] = {}
    for net in netlist["nets"]:
        for anchor in net["anchors"]:
            nets_by_anchor[anchor] = net

    net_5v = nets_by_anchor["uno-1:5V"]
    assert net_5v["label"] == "5V"
    assert net_5v["board_pins"] == ["uno-1:5V"]

    net_gnd = nets_by_anchor["uno-1:GND1"]
    assert net_gnd["label"] == "GND"
    assert net_gnd["board_pins"] == [
        "uno-1:GND1",
        "uno-1:GND2",
        "uno-1:GND3",
    ]
    assert "e22" in net_gnd["anchors"]

    net_d13 = nets_by_anchor["uno-1:D13"]
    assert net_d13["label"] == "D13"
    assert net_d13["board_pins"] == ["uno-1:D13"]
    assert net_d13["anchors"] == ["e14", "uno-1:D13"]
    assert resistor["pins"]["a"] == net_d13["id"]
    net_anode = nets_by_anchor["e20"]
    assert net_anode["anchors"] == ["e18", "e20"]
    assert resistor["pins"]["b"] == net_anode["id"]
    assert led["pins"]["anode"] == net_anode["id"]
    assert led["pins"]["cathode"] == net_gnd["id"]

    assert netlist["analysis"] == {
        "status": "off",
        "powered": False,
        "warnings": [],
    }
    assert build_netlist(project) == netlist


def test_bom_rows_and_csv_escaping(client: TestClient) -> None:
    parts = _blink_parts() + [
        {
            "id": "r2",
            "kind": "resistor",
            "name": 'R2, "sense"',
            "value": 1000,
            "pins": {"a": "e24", "b": "e26"},
        },
        {
            "id": "sw1",
            "kind": "button",
            "name": "SW1",
            "pressed": False,
            "pins": {"a": "e30", "b": "f30"},
        },
    ]
    project = _create_blink(client, parts=parts)

    rows = build_bom_rows(project)
    assert rows == [
        {
            "Reference": "uno-1",
            "Kind": "Board",
            "Value": "Arduino Uno R3",
            "Notes": "template arduino-uno-r3",
        },
        {
            "Reference": "R1",
            "Kind": "Resistor",
            "Value": "220 ohm",
            "Notes": "part r1; e14 to e18",
        },
        {
            "Reference": "D1",
            "Kind": "LED",
            "Value": "Red",
            "Notes": "part d1; anode e20, cathode e22",
        },
        {
            "Reference": 'R2, "sense"',
            "Kind": "Resistor",
            "Value": "1 k ohm",
            "Notes": "part r2; e24 to e26",
        },
        {
            "Reference": "SW1",
            "Kind": "Button",
            "Value": "Pushbutton",
            "Notes": "part sw1; released; e30 to f30",
        },
    ]

    response = client.get(f"/api/projects/{project['id']}/export/bom.csv")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == (
        f'attachment; filename="{project["id"]}-bom.csv"'
    )
    text = response.text
    assert "\r" not in text
    assert text.endswith("\n")
    assert '"R2, ""sense"""' in text

    parsed = list(csv.reader(io.StringIO(text)))
    assert parsed[0] == ["Reference", "Kind", "Value", "Notes"]
    assert parsed[1] == ["uno-1", "Board", "Arduino Uno R3", "template arduino-uno-r3"]
    assert parsed[4][0] == 'R2, "sense"'
    assert parsed[4][2] == "1 k ohm"
    assert len(parsed) == 1 + len(rows)
    assert render_bom_csv(project) == text


def test_build_sheet_includes_parts_warnings_and_signoff(
    client: TestClient,
) -> None:
    wires = _blink_wires() + [
        {"id": "w4", "from": "uno-1:5V", "to": "uno-1:GND1", "color": "red"}
    ]
    project = _create_blink(client, wires=wires, power=True)
    netlist = build_netlist(project)
    assert netlist["analysis"]["status"] == "error"
    assert any(
        warning["code"] == "short_5v_gnd" and warning["severity"] == "error"
        for warning in netlist["analysis"]["warnings"]
    )

    response = client.get(
        f"/api/projects/{project['id']}/export/build-sheet.md"
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/markdown")
    assert response.headers["content-disposition"] == (
        f'attachment; filename="{project["id"]}-build-sheet.md"'
    )
    sheet = response.text
    assert sheet == render_build_sheet(project)
    assert "\u2014" not in sheet
    assert "# Build sheet" in sheet
    assert f"Project: Blink Test ({project['id']})" in sheet
    assert "Revision: 2" in sheet
    assert "- uno-1: Arduino Uno R3" in sheet
    assert "Power is on." in sheet
    assert "- D13: high" in sheet
    assert "| R1 | Resistor | 220 ohm |" in sheet
    assert "| D1 | LED | Red |" in sheet
    assert "Status: error" in sheet
    assert "[error] short_5v_gnd: The 5V pin is shorted to ground." in sheet
    assert "- n" in sheet
    assert "Padstack did not run electrical sign-off." in sheet
    assert sheet.endswith("\n")


def test_exports_are_stable_and_stored_project_is_used(
    client: TestClient,
) -> None:
    project = _create_blink(client)
    project_id = project["id"]
    paths = [
        "export/netlist.json",
        "export/bom.csv",
        "export/build-sheet.md",
    ]
    first = [client.get(f"/api/projects/{project_id}/{path}") for path in paths]
    second = [client.get(f"/api/projects/{project_id}/{path}") for path in paths]
    for a, b in zip(first, second):
        assert a.status_code == 200
        assert a.content == b.content
    assert first[0].json() == build_netlist(project)
    # Stored project data wins over anything in the request.
    assert "Blink Test" in first[2].text


def test_export_missing_and_odd_project_ids(client: TestClient) -> None:
    urls = [
        "/api/projects/missing-id/export/netlist.json",
        "/api/projects/missing-id/export/bom.csv",
        "/api/projects/missing-id/export/build-sheet.md",
        "/api/projects/..%2F..%2Fetc%2Fpasswd/export/netlist.json",
        "/api/projects/..%5Csecret/export/bom.csv",
        "/api/projects/Bad_ID/export/build-sheet.md",
    ]
    for url in urls:
        response = client.get(url)
        assert response.status_code == 404, (url, response.text)
        body = response.json()
        assert body["error"] == "not_found"
        assert isinstance(body["message"], str) and body["message"]
        assert "Traceback" not in body["message"]


def test_unsafe_components_are_skipped_like_the_solver(
    client: TestClient,
) -> None:
    parts = _blink_parts() + [
        {
            "id": "r9",
            "kind": "resistor",
            "name": "R9",
            "value": 0,
            "pins": {"a": "e24", "b": "e26"},
        }
    ]
    wires = _blink_wires() + [
        {"id": "w9", "from": "uno-1:D12", "to": "zzz", "color": "amber"}
    ]
    project = _create_blink(client, parts=parts, wires=wires)
    netlist = build_netlist(project)
    assert [component["ref"] for component in netlist["components"]] == ["R1", "D1"]
    codes = {warning["code"] for warning in netlist["analysis"]["warnings"]}
    assert {"invalid_part", "unknown_anchor"} <= codes
    rows = build_bom_rows(project)
    assert [row["Reference"] for row in rows] == ["uno-1", "R1", "D1"]
