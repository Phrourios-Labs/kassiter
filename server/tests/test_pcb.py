from __future__ import annotations

import copy
import io
import json
import os
import stat
import time
import zipfile
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from padstack_server.config import Settings
from padstack_server.main import create_app
from padstack_server.pcb import build_board_spec
from padstack_server.pcb_tscircuit import (
    EXPORT_FORMATS,
    PcbToolchainUnavailable,
    resolve_tsci,
)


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


def _create_project(
    client: TestClient,
    *,
    template: str = "blink-uno",
    name: str = "Blink Test",
    parts: list[Any] | None = None,
    wires: list[Any] | None = None,
) -> dict[str, Any]:
    created = client.post(
        "/api/projects", json={"name": name, "template": template}
    )
    assert created.status_code == 201, created.text
    project = created.json()
    if template == "blank":
        default_parts: list[Any] = []
        default_wires: list[Any] = []
    else:
        default_parts = _blink_parts()
        default_wires = _blink_wires()
    next_parts = default_parts if parts is None else parts
    next_wires = default_wires if wires is None else wires
    if not next_parts and not next_wires:
        return project
    changed = copy.deepcopy(project)
    changed["parts"] = next_parts
    changed["wires"] = next_wires
    saved = client.put(
        f"/api/projects/{project['id']}",
        json={"project": changed, "expected_revision": project["revision"]},
    )
    assert saved.status_code == 200, saved.text
    return saved.json()


def _write_executable(path: Path, body: str) -> Path:
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def _fake_tsci(
    path: Path,
    log_path: Path,
    mode: str = "ok",
) -> Path:
    script = f"""#!/usr/bin/env python3
import pathlib
import sys
import time

args = sys.argv[1:]
pathlib.Path({str(log_path)!r}).write_text(
    repr((str(pathlib.Path.cwd()), args)), encoding="utf-8"
)
mode = {mode!r}
if mode == "fail":
    sys.stderr.write("tsci fake failure: " + "x" * 5000)
    raise SystemExit(2)
if mode == "timeout":
    time.sleep(10)
    raise SystemExit(0)
if mode == "no-output":
    raise SystemExit(0)
if "-o" not in args or "-f" not in args:
    sys.stderr.write("missing arguments")
    raise SystemExit(3)
output_path = args[args.index("-o") + 1]
fmt = args[args.index("-f") + 1]
pathlib.Path(output_path).write_bytes(("fake-tsci:" + fmt).encode("utf-8"))
"""
    return _write_executable(path, script)


def _blink_raw_project() -> dict[str, Any]:
    return {
        "version": 1,
        "id": "blink-test",
        "name": "Blink Test",
        "mode": "learn",
        "lesson": "blink-uno",
        "boards": [
            {
                "id": "uno-1",
                "template": "arduino-uno-r3",
                "position": [-7.2, 0, 1.8],
                "rotation": [0, 0.28, 0],
            }
        ],
        "parts": _blink_parts(),
        "wires": _blink_wires(),
        "bench": {"power": False, "outputs": {"D13": "high"}},
        "attachments": [],
        "notes": [],
    }


def test_board_spec_for_blink_project(client: TestClient) -> None:
    project = _create_project(client)
    response = client.get(f"/api/projects/{project['id']}/pcb")
    assert response.status_code == 200, response.text
    spec = response.json()

    assert spec["version"] == 1
    assert spec["project"] == {"id": project["id"], "name": "Blink Test"}
    assert spec["template"] == "uno-r3-shield"
    assert spec["board_id"] == "uno-1"
    assert spec["width_mm"] == 68.58
    assert spec["height_mm"] == 53.34
    assert spec["thickness_mm"] == 1.6
    assert spec["units"] == "mm"

    holes = spec["mounting_holes"]
    assert len(holes) == 4
    assert {
        (hole["id"], hole["x_mm"], hole["y_mm"], hole["diameter_mm"])
        for hole in holes
    } == {
        ("H1", -19.05, 24.13, 3.2),
        ("H2", 31.75, 8.89, 3.2),
        ("H3", -20.32, -24.13, 3.2),
        ("H4", 31.75, -19.05, 3.2),
    }

    headers = spec["headers"]
    assert [h["id"] for h in headers] == ["J1", "J2", "J3", "J4"]
    assert [h["pin_count"] for h in headers] == [8, 10, 8, 6]
    assert [len(h["pins"]) for h in headers] == [8, 10, 8, 6]
    centers = {h["id"]: (h["x_mm"], h["y_mm"]) for h in headers}
    assert centers == {
        "J1": (20.32, 24.13),
        "J2": (-4.06, 24.13),
        "J3": (2.54, -24.13),
        "J4": (22.86, -24.13),
    }
    for header in headers:
        assert header["pitch_mm"] == 2.54
        assert header["rotation_deg"] == (180 if header["id"] in ("J1", "J2") else 0)
    pins = {
        pin["name"]: (pin["anchor"], pin["x_mm"], pin["y_mm"])
        for header in headers
        for pin in header["pins"]
    }
    assert pins["D0"] == ("uno-1:D0", 29.21, 24.13)
    assert pins["D13"] == ("uno-1:D13", -5.33, 24.13)
    assert pins["GND3"] == ("uno-1:GND3", -7.87, 24.13)
    assert pins["GND1"] == ("uno-1:GND1", 6.35, -24.13)
    assert pins["A0"] == ("uno-1:A0", 16.51, -24.13)
    assert pins["A5"] == ("uno-1:A5", 29.21, -24.13)
    assert len(pins) == 32

    parts = spec["parts"]
    assert [(p["id"], p["ref"], p["kind"]) for p in parts] == [
        ("r1", "R1", "resistor"),
        ("d1", "D1", "led"),
    ]
    resistor, led = parts
    assert resistor["value"] == 220
    assert resistor["color"] is None
    assert resistor["name"] == "R1"
    assert resistor["footprint"] == "axial_p2.54mm_id0.7mm_od1.4mm"
    assert resistor["height_mm"] == 2.5
    assert resistor["pins"] == {
        "a": spec["anchor_to_net"]["e14"],
        "b": spec["anchor_to_net"]["e18"],
    }
    assert resistor["pin_anchors"] == {"a": "e14", "b": "e18"}
    assert resistor["pcb_pins"] == {"a": "pin1", "b": "pin2"}
    assert led["value"] == "red"
    assert led["color"] == "red"
    assert led["name"] == "D1"
    assert led["footprint"].startswith("led_")
    assert led["footprint"].endswith("_tht")
    assert led["height_mm"] > 0
    assert led["pins"] == {
        "anode": spec["anchor_to_net"]["e20"],
        "cathode": spec["anchor_to_net"]["e22"],
    }
    for part in parts:
        assert 0 < part["height_mm"] <= 10
        assert abs(part["x_mm"]) < 68.58 / 2
        assert abs(part["y_mm"]) < 53.34 / 2
        assert part["rotation_deg"] == 0
    assert (resistor["x_mm"], resistor["y_mm"]) != (led["x_mm"], led["y_mm"])
    assert max(
        abs(resistor["x_mm"] - led["x_mm"]),
        abs(resistor["y_mm"] - led["y_mm"]),
    ) >= 8.0

    nets_by_anchor: dict[str, dict[str, Any]] = {}
    for net in spec["nets"]:
        for anchor in net["anchors"]:
            nets_by_anchor[anchor] = net
        if net["nodes"]:
            assert net["traceable"] == (len(net["nodes"]) >= 2)
    d13 = nets_by_anchor["uno-1:D13"]
    assert d13["label"] == "D13"
    assert d13["board_pins"] == ["uno-1:D13"]
    assert d13["board_pin_labels"] == ["D13"]
    assert d13["anchors"] == ["e14", "uno-1:D13"]
    assert d13["traceable"] is True
    assert [(n["kind"], n["ref"], n.get("pin"), n.get("pcb_pin")) for n in d13["nodes"]] == [
        ("part", "R1", "a", "pin1"),
        ("header", "J2", "D13", None),
    ]
    assert resistor["pins"]["a"] == d13["id"]
    assert spec["anchor_to_net"]["uno-1:D13"] == d13["id"]

    gnd = nets_by_anchor["uno-1:GND1"]
    assert gnd["label"] == "GND"
    assert gnd["board_pins"] == [
        "uno-1:GND1",
        "uno-1:GND2",
        "uno-1:GND3",
    ]
    assert gnd["board_pin_labels"] == ["GND1", "GND2", "GND3"]
    assert gnd["anchors"] == [
        "e22",
        "uno-1:GND1",
        "uno-1:GND2",
        "uno-1:GND3",
    ]
    assert len(gnd["nodes"]) == 4
    assert led["pins"]["cathode"] == gnd["id"]

    mid = nets_by_anchor["e18"]
    assert mid["anchors"] == ["e18", "e20"]
    assert mid["board_pins"] == []
    assert mid["board_pin_labels"] == []
    assert mid["label"] is None
    assert {n["ref"] for n in mid["nodes"]} == {"R1", "D1"}
    assert resistor["pins"]["b"] == mid["id"]
    assert led["pins"]["anode"] == mid["id"]

    assert spec["board_pin_labels"]["uno-1:D13"] == "D13"
    assert spec["board_pin_labels"]["uno-1:5V"] == "5V"
    assert len(spec["board_pin_labels"]) == 32

    connectors = spec["connectors"]
    assert [c["id"] for c in connectors] == ["J_USB", "J_DC"]
    assert all(c["side"] == "left" and c["modeled"] is True for c in connectors)
    assert all(c["x_mm"] == -34.29 for c in connectors)
    assert connectors[0]["name"] == "USB-B"
    assert connectors[1]["name"] == "DC barrel jack"

    assert [w["code"] for w in spec["warnings"]] == [
        "modeled_connector_position"
    ]
    assert spec["warnings"][0]["severity"] == "info"

    again = client.get(f"/api/projects/{project['id']}/pcb")
    assert again.status_code == 200
    assert again.json() == spec
    assert build_board_spec(project) == spec


def test_board_spec_blank_and_minimal_projects(client: TestClient) -> None:
    blank = _create_project(client, template="blank", name="Empty bench")
    response = client.get(f"/api/projects/{blank['id']}/pcb")
    assert response.status_code == 200, response.text
    spec = response.json()
    assert spec["template"] == "uno-r3-shield"
    assert spec["parts"] == []
    assert [h["pin_count"] for h in spec["headers"]] == [8, 10, 8, 6]
    assert len(spec["mounting_holes"]) == 4
    assert all(n["anchor"].startswith("uno-1:") for h in spec["headers"] for n in h["pins"])
    assert [w["code"] for w in spec["warnings"]] == ["modeled_connector_position"]
    gnd_net = next(
        net for net in spec["nets"] if "uno-1:GND1" in net["anchors"]
    )
    assert gnd_net["label"] == "GND"
    assert len(gnd_net["nodes"]) == 3
    assert gnd_net["traceable"] is True
    assert len(spec["board_pin_labels"]) == 32

    tsx_response = client.get(
        f"/api/projects/{blank['id']}/pcb/tscircuit.tsx"
    )
    assert tsx_response.status_code == 200, tsx_response.text
    tsx = tsx_response.text
    assert tsx.count("<pinheader ") == 4
    assert tsx.count("<hole ") == 4
    assert "<resistor " not in tsx
    assert "<led " not in tsx
    assert "<pushbutton " not in tsx
    assert 'from=".J3 > .GND1" to=".J3 > .GND2"' in tsx

    minimal = build_board_spec({"id": "raw", "name": "Raw project"})
    assert minimal["board_id"] == "uno-1"
    assert minimal["parts"] == []
    assert minimal["nets"] == []
    assert [h["pin_count"] for h in minimal["headers"]] == [8, 10, 8, 6]
    codes = [w["code"] for w in minimal["warnings"]]
    assert "board_missing" in codes
    assert "modeled_connector_position" in codes
    assert json.loads(json.dumps(minimal)) == minimal
    assert build_board_spec({})["template"] == "uno-r3-shield"


def test_board_spec_odd_anchors_and_unconnected_parts(client: TestClient) -> None:
    parts = [
        {
            "id": "r1",
            "kind": "resistor",
            "name": "R1",
            "value": 220,
            "pins": {"a": "e30", "b": "e32"},
        },
        {
            "id": "d1",
            "kind": "led",
            "name": "D1",
            "color": "blue",
            "pins": {"anode": "e20", "cathode": "e22"},
        },
        {
            "id": "sw1",
            "kind": "button",
            "name": "SW1",
            "pressed": False,
            "pins": {"a": "f30", "b": "f32"},
        },
        {
            "id": "r2",
            "kind": "resistor",
            "name": 'R "odd"',
            "value": 1000,
            "pins": {"a": "e50", "b": "e52"},
        },
        {
            "id": "r3",
            "kind": "resistor",
            "name": "DUP",
            "value": 1000,
            "pins": {"a": "e54", "b": "e56"},
        },
        {
            "id": "r4",
            "kind": "resistor",
            "name": "DUP",
            "value": 1000,
            "pins": {"a": "e57", "b": "e58"},
        },
        {
            "id": "u1",
            "kind": "mosfet",
            "name": "Q1",
            "pins": {},
        },
        {"id": "r1", "kind": "resistor", "name": "R1", "value": 1, "pins": {"a": "e1", "b": "e2"}},
        "not a part",
    ]
    wires = [
        {"id": "w1", "from": "e20", "to": "uno-1:D3", "color": "amber"},
        {"id": "w2", "from": "e22", "to": "uno-1:GND1", "color": "black"},
        {"id": "w3", "from": "f30", "to": "uno-1:D2", "color": "amber"},
        {"id": "w4", "from": "f32", "to": "uno-1:GND2", "color": "black"},
        {"id": "w9", "from": "uno-1:D12", "to": "zzz", "color": "amber"},
        {"id": "w10", "from": "e40", "to": "e42", "color": "red"},
        {"id": "w11", "from": 12, "to": None, "color": "red"},
    ]
    project = _create_project(
        client, name="Odd bench", parts=parts, wires=wires
    )
    response = client.get(f"/api/projects/{project['id']}/pcb")
    assert response.status_code == 200, response.text
    spec = response.json()

    refs = {part["id"]: part["ref"] for part in spec["parts"]}
    assert refs == {
        "r1": "R1",
        "d1": "D1",
        "sw1": "SW1",
        "r2": 'R "odd"',
        "r3": "DUP",
        "r4": "DUP",
    }
    names = [part["name"] for part in spec["parts"]]
    assert names == ["R1", "D1", "SW1", "R_odd", "DUP", "DUP_2"]
    assert len(set(names)) == len(names)
    assert len({(p["x_mm"], p["y_mm"]) for p in spec["parts"]}) == 6

    warning_codes = {w["code"] for w in spec["warnings"]}
    assert {
        "unknown_part",
        "invalid_part",
        "unknown_anchor",
        "unconnected_part",
        "unrouted_net",
        "component_renamed",
        "modeled_connector_position",
    } <= warning_codes
    assert any(
        w["code"] == "unknown_part" and w.get("part_id") == "u1"
        for w in spec["warnings"]
    )
    assert any(
        w["code"] == "unconnected_part" and w.get("part_id") == "r1"
        for w in spec["warnings"]
    )
    assert any(
        w["code"] == "unknown_anchor" and "zzz" in w["message"]
        for w in spec["warnings"]
    )
    assert any(
        w["code"] == "unrouted_net" and w.get("net_id")
        for w in spec["warnings"]
    )
    assert any(
        w["code"] == "component_renamed" and w.get("part_id") == "r4"
        for w in spec["warnings"]
    )

    nets_by_anchor = {
        anchor: net for net in spec["nets"] for anchor in net["anchors"]
    }
    d2 = nets_by_anchor["uno-1:D2"]
    assert any(
        n["kind"] == "part"
        and n["ref"] == "SW1"
        and n["pin"] == "a"
        and n["pcb_pin"] == "pin1"
        for n in d2["nodes"]
    )
    assert any(n["kind"] == "header" and n["ref"] == "J1" for n in d2["nodes"])
    sw1 = next(part for part in spec["parts"] if part["id"] == "sw1")
    assert sw1["pins"] == {
        "a": d2["id"],
        "b": spec["anchor_to_net"]["f32"],
    }
    assert sw1["pcb_pins"] == {"a": "pin1", "b": "pin2"}
    empty_net = nets_by_anchor["e40"]
    assert empty_net["nodes"] == []
    assert empty_net["traceable"] is False

    tsx_response = client.get(
        f"/api/projects/{project['id']}/pcb/tscircuit.tsx"
    )
    assert tsx_response.status_code == 200, tsx_response.text
    tsx = tsx_response.text
    assert "unknown_part" in tsx
    assert "unconnected_part" in tsx
    assert "unknown_anchor" in tsx
    assert '<pushbutton name="SW1"' in tsx
    assert 'name="R_odd"' in tsx
    assert 'name="DUP_2"' in tsx
    assert 'text={"R \\"odd\\""}' in tsx
    assert 'from=".SW1 > .pin1" to=".J1 > .D2"' in tsx
    assert 'from=".SW1 > .pin2"' in tsx
    assert "zzz" not in tsx.split("export default", 1)[1]
    assert "Unsupported part" not in tsx.split("export default", 1)[1]


def test_tsx_contents_and_download(client: TestClient) -> None:
    project = _create_project(client)
    project_dir = (
        Path(client.app.state.settings.data_dir)
        / "projects"
        / project["id"]
    )
    before = sorted(p.name for p in project_dir.iterdir())
    before_bytes = (project_dir / "project.json").read_bytes()

    response = client.get(f"/api/projects/{project['id']}/pcb/tscircuit.tsx")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/plain")
    assert response.headers["content-disposition"] == (
        f'attachment; filename="{project["id"]}-tscircuit.tsx"'
    )
    tsx = response.text
    assert tsx.startswith("// Generated by Padstack")
    assert 'width="68.58mm"' in tsx
    assert 'height="53.34mm"' in tsx
    assert 'thickness="1.6mm"' in tsx
    assert 'title="Blink Test shield"' in tsx
    assert tsx.count("<hole ") == 4
    assert '<hole name="H1" pcbX="-19.05mm" pcbY="24.13mm" diameter="3.2mm" />' in tsx
    assert '<hole name="H4" pcbX="31.75mm" pcbY="-19.05mm" diameter="3.2mm" />' in tsx
    assert '<pinheader name="J1" pinCount={8} pitch="2.54mm"' in tsx
    assert (
        'pinLabels={["D8", "D9", "D10", "D11", "D12", "D13", "GND3", '
        '"AREF", "SDA", "SCL"]}'
    ) in tsx
    assert '<pinheader name="J2" pinCount={10} pitch="2.54mm"' in tsx
    assert '<pinheader name="J3" pinCount={8} pitch="2.54mm"' in tsx
    assert '<pinheader name="J4" pinCount={6} pitch="2.54mm"' in tsx
    assert '<resistor name="R1" resistance={220}' in tsx
    assert 'footprint="axial_p2.54mm_id0.7mm_od1.4mm"' in tsx
    assert '<led name="D1" color="red" cadModel={null}' in tsx
    assert 'footprint="led_p2.54mm_pw1.5mm_ph1.5mm_cyw4mm_cyh4mm_tht"' in tsx
    assert '<trace name="n1_1" from=".R1 > .pin1" to=".J2 > .D13" />' in tsx
    assert '<trace name="n2_1" from=".R1 > .pin2" to=".D1 > .anode" />' in tsx
    assert '<trace name="n3_1" from=".D1 > .cathode" to=".J3 > .GND1" />' in tsx
    assert '<trace name="n3_2" from=".J3 > .GND1" to=".J3 > .GND2" />' in tsx
    assert '<trace name="n3_3" from=".J3 > .GND2" to=".J2 > .GND3" />' in tsx
    assert '<silkscreentext text="R1"' in tsx
    assert '<silkscreentext text="D1"' in tsx
    assert '<silkscreentext text="Blink Test shield"' in tsx
    assert '<silkscreentext text="USB-B"' in tsx
    assert '<silkscreentext text="DC"' in tsx
    assert "modeled_connector_position" in tsx
    assert "import " not in tsx
    assert "http://" not in tsx and "https://" not in tsx
    assert "@tsci/" not in tsx
    assert "\u2014" not in tsx

    again = client.get(f"/api/projects/{project['id']}/pcb/tscircuit.tsx")
    assert again.status_code == 200
    assert again.text == tsx

    after = sorted(p.name for p in project_dir.iterdir())
    assert after == before
    assert (project_dir / "project.json").read_bytes() == before_bytes


def test_pcb_routes_errors_and_path_validation(client: TestClient) -> None:
    project = _create_project(client)
    project_id = project["id"]
    urls_404 = [
        "/api/projects/missing-id/pcb",
        "/api/projects/missing-id/pcb/tscircuit.tsx",
        "/api/projects/missing-id/pcb/export/gerbers",
        "/api/projects/..%2F..%2Fetc%2Fpasswd/pcb",
        "/api/projects/..%2F..%2Fetc%2Fpasswd/pcb/tscircuit.tsx",
        "/api/projects/..%2F..%2Fetc%2Fpasswd/pcb/export/gerbers",
        "/api/projects/..%5Csecret/pcb",
        "/api/projects/Bad_ID/pcb",
        f"/api/projects/{project_id}%2F..%2Fetc/pcb",
    ]
    for url in urls_404:
        response = client.get(url)
        assert response.status_code == 404, (url, response.status_code, response.text)
        body = response.json()
        assert body["error"] == "not_found"
        assert isinstance(body["message"], str) and body["message"]
        assert "Traceback" not in body["message"]
        assert "not found" in body["message"].lower()

    for fmt in ("pdf", "step", "gerber", "SVG", "kicad_zip", ""):
        url = (
            f"/api/projects/{project_id}/pcb/export/{fmt}"
            if fmt
            else f"/api/projects/{project_id}/pcb/export/"
        )
        response = client.get(url)
        if fmt == "":
            assert response.status_code == 404, response.text
        else:
            assert response.status_code == 400, (fmt, response.text)
            body = response.json()
            assert body["error"] == "invalid_format"
            assert "gerbers" in body["message"]
            assert "kicad-zip" in body["message"]
            assert "Traceback" not in body["message"]

    bad_project = client.get(f"/api/projects/{project_id}/pcb/export/step")
    assert bad_project.status_code == 400


def test_pcb_export_formats_with_fake_tsci(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _create_project(client)
    project_id = project["id"]
    project_dir = Path(client.app.state.settings.data_dir) / "projects" / project_id
    before_names = sorted(p.name for p in project_dir.iterdir())
    before_bytes = (project_dir / "project.json").read_bytes()

    log_path = tmp_path / "fake-tsci.log"
    fake = _fake_tsci(tmp_path / "fake-tsci", log_path, mode="ok")
    monkeypatch.setenv("PADSTACK_TSCI_BIN", str(fake))
    monkeypatch.delenv("PADSTACK_TSCI_TIMEOUT_S", raising=False)

    expected_media = {
        "gerbers": "application/zip",
        "kicad-zip": "application/zip",
        "pcb-svg": "image/svg+xml",
        "schematic-svg": "image/svg+xml",
        "json": "application/json",
        "readable-netlist": "text/plain",
    }
    for export_format, spec in EXPORT_FORMATS.items():
        response = client.get(
            f"/api/projects/{project_id}/pcb/export/{export_format}"
        )
        assert response.status_code == 200, (export_format, response.text)
        assert response.content == f"fake-tsci:{spec['tsci_format']}".encode()
        assert response.headers["content-type"].startswith(expected_media[export_format])
        assert response.headers["content-disposition"] == (
            f'attachment; filename="{project_id}-{spec["suffix"]}"'
        )
        cwd, args = eval(log_path.read_text(encoding="utf-8"))
        assert Path(cwd) != project_dir
        assert not Path(cwd).is_relative_to(project_dir)
        assert not Path(cwd).is_relative_to(project_dir.parent.parent)
        assert args[0] == "export"
        assert args[1].endswith("shield.tsx")
        assert args[args.index("-f") + 1] == spec["tsci_format"]
        assert args[args.index("-o") + 1].startswith(cwd)
        assert "--disable-parts-engine" in args

    after_names = sorted(p.name for p in project_dir.iterdir())
    assert after_names == before_names
    assert (project_dir / "project.json").read_bytes() == before_bytes


def test_pcb_export_failure_and_timeout_and_missing_cli(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _create_project(client)
    project_id = project["id"]
    log_path = tmp_path / "fake-tsci.log"

    fail = _fake_tsci(tmp_path / "fake-fail", log_path, mode="fail")
    monkeypatch.setenv("PADSTACK_TSCI_BIN", str(fail))
    monkeypatch.delenv("PADSTACK_TSCI_TIMEOUT_S", raising=False)
    response = client.get(f"/api/projects/{project_id}/pcb/export/gerbers")
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["error"] == "pcb_export_failed"
    assert body["message"] == "tsci export failed."
    assert body["stderr"].startswith("tsci fake failure:")
    assert len(body["stderr"]) < 4_200
    assert "[output truncated]" in body["stderr"]
    assert "Traceback" not in body["stderr"]

    no_output = _fake_tsci(tmp_path / "fake-empty", log_path, mode="no-output")
    monkeypatch.setenv("PADSTACK_TSCI_BIN", str(no_output))
    response = client.get(f"/api/projects/{project_id}/pcb/export/pcb-svg")
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["error"] == "pcb_export_failed"
    assert body["message"] == "tsci export produced no output."
    assert len(body["stderr"]) <= 4_200

    slow = _fake_tsci(tmp_path / "fake-slow", log_path, mode="timeout")
    monkeypatch.setenv("PADSTACK_TSCI_BIN", str(slow))
    monkeypatch.setenv("PADSTACK_TSCI_TIMEOUT_S", "0.2")
    started = time.monotonic()
    response = client.get(f"/api/projects/{project_id}/pcb/export/gerbers")
    elapsed = time.monotonic() - started
    assert response.status_code == 504, response.text
    assert response.json()["error"] == "pcb_export_timeout"
    assert "0.2" in response.json()["message"]
    assert elapsed < 5.0

    monkeypatch.delenv("PADSTACK_TSCI_TIMEOUT_S", raising=False)
    missing = tmp_path / "missing-tsci"
    monkeypatch.setenv("PADSTACK_TSCI_BIN", str(missing))
    response = client.get(f"/api/projects/{project_id}/pcb/export/gerbers")
    assert response.status_code == 503, response.text
    body = response.json()
    assert body["error"] == "pcb_toolchain_unavailable"
    assert str(missing) in body["message"]
    assert "npm install -g tscircuit" in body["message"]

    monkeypatch.delenv("PADSTACK_TSCI_BIN", raising=False)
    monkeypatch.setenv("PATH", "")
    empty_home = tmp_path / "empty-home"
    empty_home.mkdir()
    monkeypatch.setenv("HOME", str(empty_home))
    response = client.get(f"/api/projects/{project_id}/pcb/export/gerbers")
    assert response.status_code == 503, response.text
    body = response.json()
    assert body["error"] == "pcb_toolchain_unavailable"
    assert "npm install -g tscircuit" in body["message"]
    assert "PADSTACK_TSCI_BIN" in body["message"]

    # TSX download still works without the CLI.
    tsx = client.get(f"/api/projects/{project_id}/pcb/tscircuit.tsx")
    assert tsx.status_code == 200
    assert "<board" in tsx.text


def _real_tsci_available() -> bool:
    try:
        resolve_tsci()
    except PcbToolchainUnavailable:
        return False
    return True


@pytest.mark.skipif(
    not _real_tsci_available(),
    reason="tscircuit CLI (tsci) is not installed",
)
def test_real_tsci_export_blink(client: TestClient) -> None:
    project = _create_project(client)
    project_id = project["id"]

    gerbers = client.get(f"/api/projects/{project_id}/pcb/export/gerbers")
    assert gerbers.status_code == 200, gerbers.text
    assert gerbers.headers["content-type"].startswith("application/zip")
    with zipfile.ZipFile(io.BytesIO(gerbers.content)) as archive:
        names = set(archive.namelist())
        assert {"F_Cu.gbr", "B_Cu.gbr", "Edge_Cuts.gbr", "F_Mask.gbr", "F_SilkScreen.gbr"} <= names
        assert any(name.endswith(".drl") for name in names)
        assert "bom.csv" in names
        assert "pick_and_place.csv" in names
        assert archive.read("Edge_Cuts.gbr")

    pcb_svg = client.get(f"/api/projects/{project_id}/pcb/export/pcb-svg")
    assert pcb_svg.status_code == 200, pcb_svg.text
    assert pcb_svg.headers["content-type"].startswith("image/svg+xml")
    assert b"<svg" in pcb_svg.content[:1000]
    assert len(pcb_svg.content) > 5_000

    schematic_svg = client.get(
        f"/api/projects/{project_id}/pcb/export/schematic-svg"
    )
    assert schematic_svg.status_code == 200, schematic_svg.text
    assert schematic_svg.headers["content-type"].startswith("image/svg+xml")
    assert b"<svg" in schematic_svg.content[:1000]

    kicad = client.get(f"/api/projects/{project_id}/pcb/export/kicad-zip")
    assert kicad.status_code == 200, kicad.text
    assert kicad.headers["content-type"].startswith("application/zip")
    with zipfile.ZipFile(io.BytesIO(kicad.content)) as archive:
        names = set(archive.namelist())
        assert {"shield.kicad_pcb", "shield.kicad_sch", "shield.kicad_pro"} <= names

    circuit = client.get(f"/api/projects/{project_id}/pcb/export/json")
    assert circuit.status_code == 200, circuit.text
    data = circuit.json()
    assert any(item.get("type") == "pcb_board" for item in data)
    assert sum(1 for item in data if item.get("type") == "pcb_hole") == 4
    assert sum(1 for item in data if item.get("type") == "pcb_trace") >= 3
    errors = [
        item
        for item in data
        if item.get("type")
        in (
            "pcb_autorouting_error",
            "pcb_trace_missing_error",
            "pcb_port_not_connected_error",
            "source_component_misconfigured_error",
        )
    ]
    assert errors == []
