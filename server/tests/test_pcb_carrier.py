from __future__ import annotations

import copy
import io
import json
import math
import os
import stat
import zipfile
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from kassiter_server.config import Settings
from kassiter_server.main import create_app
from kassiter_server.pcb import build_board_spec
from kassiter_server.pcb_design import (
    PcbDesignValidationError,
    default_design,
    resolve_design,
    validate_pcb_design,
)
from kassiter_server.pcb_tscircuit import (
    PcbToolchainUnavailable,
    export_pcb_with_tsci,
    generate_tsx,
    resolve_tsci,
)


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    settings = Settings(data_dir=tmp_path / "data", web_dist=tmp_path / "missing-web")
    return TestClient(create_app(settings))


def _parts_v1() -> list[dict[str, Any]]:
    return [
        {
            "id": "r1",
            "kind": "resistor",
            "name": "R1",
            "value": 220,
            "pins": {"a": "esp32-v1-1:D23", "b": "e18"},
        },
        {
            "id": "d1",
            "kind": "led",
            "name": "D1",
            "color": "red",
            "pins": {"anode": "e18", "cathode": "esp32-v1-1:GND2"},
        },
    ]


def _parts_v4() -> list[dict[str, Any]]:
    return [
        {
            "id": "r1",
            "kind": "resistor",
            "name": "R1",
            "value": 1000,
            "pins": {"a": "esp32-1:IO23", "b": "e18"},
        },
        {
            "id": "d1",
            "kind": "led",
            "name": "D1",
            "color": "green",
            "pins": {"anode": "e18", "cathode": "esp32-1:GND2"},
        },
    ]


def _project_dict(
    *,
    board: str = "esp32-devkit-v1",
    parts: list[dict[str, Any]] | None = None,
    pcb: dict[str, Any] | None = None,
) -> dict[str, Any]:
    project: dict[str, Any] = {
        "version": 1,
        "id": "raw",
        "name": "Blink Test",
        "mode": "lab",
        "lesson": None,
        "boards": [
            {
                "id": "esp32-v1-1" if board == "esp32-devkit-v1" else "esp32-1",
                "template": board,
                "position": [0, 0, 0],
                "rotation": [0, 0, 0],
            }
        ],
        "parts": _parts_v1() if parts is None and board == "esp32-devkit-v1" else (parts or _parts_v4()),
        "wires": [],
        "bench": {"power": False, "outputs": {}},
        "attachments": [],
        "notes": [],
    }
    if pcb is not None:
        project["pcb"] = pcb
    return project


def _create_project(
    client: TestClient,
    *,
    board: str = "esp32-devkit-v1",
    parts: list[dict[str, Any]] | None = None,
    pcb: dict[str, Any] | None = None,
    name: str = "ESP32 carrier",
) -> dict[str, Any]:
    created = client.post(
        "/api/projects",
        json={"name": name, "template": "blank", "board": board},
    )
    assert created.status_code == 201, created.text
    project = created.json()
    changed = copy.deepcopy(project)
    if parts is not None:
        changed["parts"] = parts
    if pcb is not None:
        changed["pcb"] = pcb
    saved = client.put(
        f"/api/projects/{project['id']}",
        json={"project": changed, "expected_revision": project["revision"]},
    )
    assert saved.status_code == 200, saved.text
    return saved.json()


def _valid_design(**overrides: Any) -> dict[str, Any]:
    design: dict[str, Any] = {
        "version": 1,
        "width_mm": 90.0,
        "height_mm": 70.0,
        "thickness_mm": 2.0,
        "corner_radius_mm": 5.0,
        "mounting_holes": [
            {"id": "MNT1", "x_mm": -40.0, "y_mm": -30.0, "diameter_mm": 4.0}
        ],
        "module": {"x_mm": 5.0, "y_mm": 0.0, "rotation_deg": 90},
        "parts": {
            "r1": {"x_mm": -25.0, "y_mm": -25.0, "rotation_deg": 90},
            "d1": {"x_mm": 25.0, "y_mm": -25.0, "rotation_deg": 180},
        },
    }
    design.update(overrides)
    return design


def _write_fake_tsci(path: Path) -> Path:
    body = """#!/bin/sh
out=""
fmt=""
prev=""
for a in "$@"; do
  if [ "$prev" = "-o" ]; then out="$a"; fi
  if [ "$prev" = "-f" ]; then fmt="$a"; fi
  prev="$a"
done
if [ -z "$out" ]; then exit 2; fi
printf 'fake-tsci:%s' "$fmt" > "$out"
"""
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def test_pcb_design_validation_accepts_and_rejects() -> None:
    design = _valid_design()
    validate_pcb_design(design)

    bad_cases: list[tuple[str, dict[str, Any]]] = [
        ("not a dict", {"version": 1}),
        ("missing key", {k: v for k, v in design.items() if k != "module"}),
        ("extra key", {**design, "spare": True}),
        ("bad version", {**design, "version": 2}),
        ("bool width", {**design, "width_mm": True}),
        ("width low", {**design, "width_mm": 5}),
        ("height high", {**design, "height_mm": 400}),
        ("thickness high", {**design, "thickness_mm": 9}),
        ("corner too big", {**design, "corner_radius_mm": 40}),
        ("nan", {**design, "width_mm": float("nan")}),
        (
            "duplicate hole id",
            {
                **design,
                "mounting_holes": [
                    {"id": "H1", "x_mm": 0, "y_mm": 0, "diameter_mm": 3},
                    {"id": "H1", "x_mm": 10, "y_mm": 0, "diameter_mm": 3},
                ],
            },
        ),
        (
            "bad hole id",
            {
                **design,
                "mounting_holes": [
                    {"id": "H 1", "x_mm": 0, "y_mm": 0, "diameter_mm": 3}
                ],
            },
        ),
        (
            "hole diameter",
            {
                **design,
                "mounting_holes": [
                    {"id": "H1", "x_mm": 0, "y_mm": 0, "diameter_mm": 12}
                ],
            },
        ),
        ("module rotation", {**design, "module": {"x_mm": 0, "y_mm": 0, "rotation_deg": 45}}),
        (
            "part rotation",
            {**design, "parts": {"r1": {"x_mm": 0, "y_mm": 0, "rotation_deg": 30}}},
        ),
        (
            "part extra key",
            {
                **design,
                "parts": {"r1": {"x_mm": 0, "y_mm": 0, "rotation_deg": 0, "z": 1}},
            },
        ),
        ("holes not list", {**design, "mounting_holes": {}}),
        ("parts not object", {**design, "parts": []}),
    ]
    for label, bad in bad_cases:
        with pytest.raises(PcbDesignValidationError):
            validate_pcb_design(bad)
            raise AssertionError(f"accepted {label}")


def test_carrier_default_design_v1(client: TestClient) -> None:
    project = _project_dict()
    spec = build_board_spec(project)
    assert spec["version"] == 1
    assert spec["template"] == "esp32-carrier"
    assert spec["editable"] is True
    assert spec["board_id"] == "esp32-v1-1"
    assert spec["width_mm"] == 64.0
    assert spec["height_mm"] == 51.0
    assert spec["thickness_mm"] == 1.6
    assert spec["corner_radius_mm"] == 3.0
    assert spec["units"] == "mm"
    assert spec["connectors"] == []
    assert spec["module"] == {
        "board_id": "esp32-v1-1",
        "template": "esp32-devkit-v1",
        "name": "ESP32 DevKit V1",
        "width_mm": 51.45,
        "height_mm": 28.33,
        "x_mm": 0.0,
        "y_mm": 8.335,
        "rotation_deg": 0,
        "headers": ["M1", "M2"],
    }
    assert spec["mounting_holes"] == [
        {"id": "H1", "x_mm": -28.5, "y_mm": 22.0, "diameter_mm": 3.2},
        {"id": "H2", "x_mm": 28.5, "y_mm": 22.0, "diameter_mm": 3.2},
        {"id": "H3", "x_mm": -28.5, "y_mm": -22.0, "diameter_mm": 3.2},
        {"id": "H4", "x_mm": 28.5, "y_mm": -22.0, "diameter_mm": 3.2},
    ]
    m1, m2 = spec["headers"]
    assert m1["id"] == "M1" and m1["name"] == "M1" and m1["role"] == "module"
    assert m1["gender"] == "female" and m1["side"] == "top"
    assert m1["pin_count"] == 15 and m1["pitch_mm"] == 2.54
    assert m1["x_mm"] == 0.0 and m1["y_mm"] == 21.035
    assert m1["rotation_deg"] == 180
    assert [pin["name"] for pin in m1["pins"]][:2] == ["EN", "VP"]
    assert m1["pins"][0] == {
        "pin": 1,
        "name": "EN",
        "x_mm": 17.78,
        "y_mm": 21.035,
        "anchor": "esp32-v1-1:EN",
    }
    assert m1["pins"][-1]["name"] == "VIN"
    assert m1["pins"][-1]["x_mm"] == -17.78
    assert m2["id"] == "M2" and m2["side"] == "bottom"
    assert m2["y_mm"] == -4.365 and m2["rotation_deg"] == 180
    assert m2["pins"][0]["name"] == "D23"
    assert m2["pins"][-1]["name"] == "3V3"
    assert m2["pins"][-1]["x_mm"] == -17.78

    assert len(spec["board_pin_labels"]) == 30
    assert spec["board_pin_labels"]["esp32-v1-1:EN"] == "EN"
    assert spec["board_pin_labels"]["esp32-v1-1:D23"] == "D23"

    by_ref = {part["ref"]: part for part in spec["parts"]}
    assert set(by_ref) == {"R1", "D1"}
    r1, d1 = by_ref["R1"], by_ref["D1"]
    assert r1["name"] == "R1" and r1["kind"] == "resistor"
    assert r1["x_mm"] == -27.0 and r1["y_mm"] == -9.0
    assert r1["pads"]["a"] == {"x_mm": -28.27, "y_mm": -9.0}
    assert r1["pads"]["b"] == {"x_mm": -25.73, "y_mm": -9.0}
    assert d1["x_mm"] == -20.0 and d1["y_mm"] == -10.0
    assert d1["pads"]["anode"] == {"x_mm": -21.27, "y_mm": -10.0}
    assert d1["pads"]["cathode"] == {"x_mm": -18.73, "y_mm": -10.0}

    assert spec["checks"] == []
    assert [w for w in spec["warnings"] if w["severity"] == "error"] == []
    d23 = next(net for net in spec["nets"] if net["label"] == "D23")
    assert d23["traceable"] is True
    knots = {(node["ref"], node["pin"]) for node in d23["nodes"]}
    assert knots == {("M2", "D23"), ("R1", "a")}

    design = spec["design"]
    assert design["width_mm"] == 64.0
    assert design["module"] == {"x_mm": 0.0, "y_mm": 8.335, "rotation_deg": 0}
    assert set(design["parts"]) == {"r1", "d1"}
    assert design["parts"]["r1"] == {"x_mm": -27.0, "y_mm": -9.0, "rotation_deg": 0}
    assert json.loads(json.dumps(spec)) == spec


def test_carrier_default_design_v4(client: TestClient) -> None:
    project = _project_dict(board="esp32-devkitc-v4")
    spec = build_board_spec(project)
    assert spec["template"] == "esp32-carrier"
    assert spec["board_id"] == "esp32-1"
    assert spec["width_mm"] == 60.0
    assert spec["height_mm"] == 50.0
    assert spec["module"]["template"] == "esp32-devkitc-v4"
    assert spec["module"]["name"] == "ESP32-DevKitC V4"
    assert spec["module"]["width_mm"] == 47.42
    assert spec["module"]["height_mm"] == 27.9
    assert spec["module"]["y_mm"] == 8.05
    assert spec["mounting_holes"] == [
        {"id": "H1", "x_mm": -26.5, "y_mm": 21.5, "diameter_mm": 3.2},
        {"id": "H2", "x_mm": 26.5, "y_mm": 21.5, "diameter_mm": 3.2},
        {"id": "H3", "x_mm": -26.5, "y_mm": -21.5, "diameter_mm": 3.2},
        {"id": "H4", "x_mm": 26.5, "y_mm": -21.5, "diameter_mm": 3.2},
    ]
    m1, m2 = spec["headers"]
    assert m1["pin_count"] == 19 and m2["pin_count"] == 19
    assert m1["pins"][0]["name"] == "3V3"
    assert m1["pins"][0]["x_mm"] == 22.86
    assert m1["pins"][0]["y_mm"] == 20.75
    assert m1["pins"][-1]["name"] == "5V"
    assert m1["pins"][-1]["x_mm"] == -22.86
    assert m2["pins"][0]["name"] == "GND2"
    assert m2["pins"][0]["anchor"] == "esp32-1:GND2"
    assert len(spec["board_pin_labels"]) == 38
    assert spec["checks"] == []


def test_carrier_saved_design_and_rotation(client: TestClient) -> None:
    design = _valid_design()
    project = _project_dict(pcb=design)
    spec = build_board_spec(project)
    assert spec["width_mm"] == 90.0
    assert spec["height_mm"] == 70.0
    assert spec["thickness_mm"] == 2.0
    assert spec["corner_radius_mm"] == 5.0
    assert spec["mounting_holes"] == design["mounting_holes"]
    assert spec["module"]["x_mm"] == 5.0
    assert spec["module"]["y_mm"] == 0.0
    assert spec["module"]["rotation_deg"] == 90

    m1, m2 = spec["headers"]
    assert m1["rotation_deg"] == 270
    assert m2["rotation_deg"] == 270
    pin_map = {pin["name"]: (pin["x_mm"], pin["y_mm"]) for header in spec["headers"] for pin in header["pins"]}
    # row local (17.78, 12.7) rotated 90 is (-12.7, 17.78), then + (5, 0).
    assert pin_map["EN"] == (-7.7, 17.78)
    # row local (-17.78, 12.7) rotated 90 is (-12.7, -17.78), then + (5, 0).
    assert pin_map["VIN"] == (-7.7, -17.78)
    # row local (17.78, -12.7) rotated 90 is (12.7, 17.78), then + (5, 0).
    assert pin_map["D23"] == (17.7, 17.78)
    assert m1["x_mm"] == -7.7 and m1["y_mm"] == 0.0
    assert m2["x_mm"] == 17.7 and m2["y_mm"] == 0.0

    by_ref = {part["ref"]: part for part in spec["parts"]}
    r1, d1 = by_ref["R1"], by_ref["D1"]
    assert (r1["x_mm"], r1["y_mm"], r1["rotation_deg"]) == (-25.0, -25.0, 90)
    # local (-1.27, 0) rotated 90 is (0, -1.27).
    assert r1["pads"]["a"] == {"x_mm": -25.0, "y_mm": -26.27}
    assert r1["pads"]["b"] == {"x_mm": -25.0, "y_mm": -23.73}
    assert (d1["x_mm"], d1["y_mm"], d1["rotation_deg"]) == (25.0, -25.0, 180)
    assert d1["pads"]["anode"] == {"x_mm": 26.27, "y_mm": -25.0}
    assert d1["pads"]["cathode"] == {"x_mm": 23.73, "y_mm": -25.0}
    assert spec["checks"] == []
    assert spec["design"] == design


def test_carrier_design_fills_missing_parts_and_drops_stale(client: TestClient) -> None:
    design = _valid_design(
        parts={
            "r1": {"x_mm": -25.0, "y_mm": -25.0, "rotation_deg": 0},
            "ghost": {"x_mm": 0.0, "y_mm": 0.0, "rotation_deg": 0},
        }
    )
    project = _project_dict(pcb=design)
    spec = build_board_spec(project)
    assert set(spec["design"]["parts"]) == {"r1", "d1"}
    assert spec["design"]["parts"]["r1"]["x_mm"] == -25.0
    placed_d1 = spec["design"]["parts"]["d1"]
    assert -45 + 1 + 2.6 <= placed_d1["x_mm"] <= 45 - 1 - 2.6
    assert -35 + 1 + 2.6 <= placed_d1["y_mm"] <= 35 - 1 - 2.6
    assert spec["checks"] == []


def test_carrier_design_checks_catch_problems(client: TestClient) -> None:
    design = _valid_design(
        parts={
            "r1": {"x_mm": -25.0, "y_mm": -25.0, "rotation_deg": 0},
            "d1": {"x_mm": 44.0, "y_mm": -25.0, "rotation_deg": 0},
        }
    )
    project = _project_dict(pcb=design)
    spec = build_board_spec(project)
    codes = {check["code"] for check in spec["checks"]}
    assert "part_outside_board" in codes
    by_part = {check["part_id"]: check["code"] for check in spec["checks"] if check.get("part_id")}
    assert by_part.get("d1") == "part_outside_board"

    overlapping = _valid_design(
        parts={
            "r1": {"x_mm": -25.0, "y_mm": -25.0, "rotation_deg": 0},
            "d1": {"x_mm": -25.0, "y_mm": -25.0, "rotation_deg": 0},
        }
    )
    codes = {
        check["code"]
        for check in build_board_spec(_project_dict(pcb=overlapping))["checks"]
    }
    assert "part_overlap" in codes


def test_carrier_tsx_generation(client: TestClient) -> None:
    project = _project_dict()
    tsx = generate_tsx(project)
    assert "// Template: esp32-carrier. Board: 64 x 51 mm, thickness 1.6 mm." in tsx
    assert (
        '<board width="64mm" height="51mm" thickness="1.6mm" borderRadius="3mm" '
        'title="Blink Test" placementDrcChecksDisabled>'
    ) in tsx
    assert 'name="M1" pinCount={15} gender="female" pitch="2.54mm"' in tsx
    assert (
        'pinLabels={["EN", "VP", "VN", "D34", "D35", "D32", "D33", "D25", '
        '"D26", "D27", "D14", "D12", "D13", "GND1", "VIN"]} pcbRotation={180} '
        'pcbX="0mm" pcbY="21.035mm" />'
    ) in tsx
    assert 'name="M2" pinCount={15} gender="female"' in tsx
    assert 'pcbX="0mm" pcbY="-4.365mm" />' in tsx
    assert (
        '<silkscreenrect pcbX="0mm" pcbY="8.335mm" width="51.45mm" '
        'height="28.33mm" strokeWidth="0.15mm" />'
    ) in tsx
    assert tsx.count("<hole ") == 4
    assert '<hole name="H1" pcbX="-28.5mm" pcbY="22mm" diameter="3.2mm" />' in tsx
    assert (
        '<resistor name="R1" resistance={220} '
        'footprint="axial_p2.54mm_id0.7mm_od1.4mm" pcbX="-27mm" pcbY="-9mm" />'
    ) in tsx
    assert (
        '<led name="D1" color="red" cadModel={null} '
        'footprint="led_p2.54mm_pw1.5mm_ph1.5mm_cyw4mm_cyh4mm_tht" '
        'pcbX="-20mm" pcbY="-10mm" />'
    ) in tsx
    assert 'from=".M2 > .D23" to=".R1 > .pin1"' in tsx
    assert 'from=".R1 > .pin2" to=".D1 > .anode"' in tsx
    assert 'from=".M2 > .GND2" to=".D1 > .cathode"' in tsx
    assert '<silkscreentext text="EN" pcbX="17.78mm" pcbY="22.635mm"' in tsx
    assert '<silkscreentext text="D23" pcbX="17.78mm" pcbY="-5.965mm"' in tsx
    assert '<silkscreentext text="Blink Test" pcbX="0mm" pcbY="-23.3mm" fontSize="1.2mm" />' in tsx
    assert "shield" not in tsx.splitlines()[0]
    assert tsx.rstrip().endswith(")")

    rotated = _valid_design()
    rotated_tsx = generate_tsx(_project_dict(pcb=rotated))
    assert "borderRadius=\"5mm\"" in rotated_tsx
    assert (
        '<silkscreenrect pcbX="5mm" pcbY="0mm" width="28.33mm" '
        'height="51.45mm" strokeWidth="0.15mm" />'
    ) in rotated_tsx
    assert 'pcbX="-25mm" pcbY="-25mm" pcbRotation={90}' in rotated_tsx
    assert 'pcbX="25mm" pcbY="-25mm" pcbRotation={180}' in rotated_tsx
    assert 'name="M1" pinCount={15} gender="female" pitch="2.54mm"' in rotated_tsx
    assert 'pcbRotation={270}' in rotated_tsx


def test_carrier_defaults_design_helper() -> None:
    default = default_design(
        module_width=51.45,
        module_height=28.33,
        parts_meta=[{"id": "r1", "kind": "resistor"}, {"id": "d1", "kind": "led"}],
    )
    assert default["width_mm"] == 64.0
    assert default["height_mm"] == 51.0
    assert set(default["parts"]) == {"r1", "d1"}
    assert resolve_design(None, module_width=51.45, module_height=28.33, parts_meta=[]) == {
        **default,
        "parts": {},
    }
    assert math.isfinite(default["module"]["y_mm"])


def test_carrier_api_spec_tsx_and_local_exports(client: TestClient) -> None:
    project = _create_project(client, parts=_parts_v1())
    project_id = project["id"]

    spec_response = client.get(f"/api/projects/{project_id}/pcb")
    assert spec_response.status_code == 200, spec_response.text
    spec = spec_response.json()
    assert spec["template"] == "esp32-carrier"
    assert spec["checks"] == []
    assert spec == build_board_spec(project)

    tsx_response = client.get(f"/api/projects/{project_id}/pcb/tscircuit.tsx")
    assert tsx_response.status_code == 200, tsx_response.text
    assert tsx_response.headers["content-type"].startswith("text/plain")
    assert (
        f'attachment; filename="{project_id}-tscircuit.tsx"'
        == tsx_response.headers["content-disposition"]
    )
    assert tsx_response.text == generate_tsx(project)

    bom_response = client.get(f"/api/projects/{project_id}/pcb/export/bom-csv")
    assert bom_response.status_code == 200, bom_response.text
    assert bom_response.headers["content-type"].startswith("text/csv")
    assert (
        f'attachment; filename="{project_id}-bom.csv"'
        == bom_response.headers["content-disposition"]
    )
    bom_lines = bom_response.text.splitlines()
    assert bom_lines[0] == "Ref,Value,Footprint,Quantity,Note"
    assert "R1,220 ohm,axial_p2.54mm_id0.7mm_od1.4mm,1,through-hole" in bom_lines
    assert "D1,red LED,led_p2.54mm_pw1.5mm_ph1.5mm_cyw4mm_cyh4mm_tht,1,through-hole" in bom_lines
    assert "M1,1x15 female header,2.54mm pin header,1,module socket" in bom_lines
    assert "U1,ESP32 DevKit V1,module socket,1,plugs into M1 and M2" in bom_lines

    placement_response = client.get(
        f"/api/projects/{project_id}/pcb/export/placement-csv"
    )
    assert placement_response.status_code == 200, placement_response.text
    assert placement_response.headers["content-type"].startswith("text/csv")
    assert (
        f'attachment; filename="{project_id}-placement.csv"'
        == placement_response.headers["content-disposition"]
    )
    placement_lines = placement_response.text.splitlines()
    assert placement_lines[0] == "Ref,Value,Package,PosX,PosY,Rot,Side"
    # R1 sits at (-27, -9) on a 64 x 51 mm board: (5.000, 16.500).
    assert "R1,220 ohm,axial_p2.54mm_id0.7mm_od1.4mm,5.000,16.500,0,top" in placement_lines
    assert any(line.startswith("M2,1x15 female header,2.54mm pin header,") for line in placement_lines)

    bad = client.get(f"/api/projects/{project_id}/pcb/export/nope")
    assert bad.status_code == 400
    assert "bom-csv" in bad.json()["message"]


def test_carrier_api_fake_tsci_export_and_errors(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _create_project(client, parts=_parts_v1())
    project_id = project["id"]

    fit = client.get(f"/api/projects/{project_id}/pcb/fit-check.svg")
    assert fit.status_code == 409
    assert fit.json()["error"] == "board_not_supported"

    fake = _write_fake_tsci(tmp_path / "fake-tsci")
    monkeypatch.setenv("KASSITER_TSCI_BIN", str(fake))
    response = client.get(f"/api/projects/{project_id}/pcb/export/gerbers")
    assert response.status_code == 200, response.text
    assert response.content == b"fake-tsci:gerbers"
    assert response.headers["content-type"].startswith("application/zip")

    # Local CSV exports do not need the CLI.
    monkeypatch.delenv("KASSITER_TSCI_BIN")
    bom = client.get(f"/api/projects/{project_id}/pcb/export/bom-csv")
    assert bom.status_code == 200

    # A Pico project is refused with a helpful board name.
    pico = client.post(
        "/api/projects",
        json={"name": "Pico bench", "template": "blank", "board": "raspberry-pi-pico"},
    )
    assert pico.status_code == 201, pico.text
    pico_id = pico.json()["id"]
    refused = client.get(f"/api/projects/{pico_id}/pcb")
    assert refused.status_code == 409
    assert refused.json()["error"] == "board_not_supported"
    assert "Arduino Uno R3" in refused.json()["message"]
    assert "ESP32" in refused.json()["message"]
    assert "Raspberry Pi Pico" in refused.json()["message"]


def test_carrier_design_saved_through_project_api(client: TestClient) -> None:
    project = _create_project(client, parts=_parts_v1())
    project_id = project["id"]
    spec = client.get(f"/api/projects/{project_id}/pcb").json()
    assert spec["design"]["width_mm"] == 64.0

    bad = copy.deepcopy(project)
    bad["pcb"] = _valid_design(module={"x_mm": 0, "y_mm": 0, "rotation_deg": 45})
    rejected = client.put(
        f"/api/projects/{project_id}",
        json={"project": bad, "expected_revision": project["revision"]},
    )
    assert rejected.status_code == 400
    assert rejected.json()["error"] == "validation_error"

    edited = copy.deepcopy(project)
    edited["pcb"] = _valid_design()
    saved = client.put(
        f"/api/projects/{project_id}",
        json={"project": edited, "expected_revision": project["revision"]},
    )
    assert saved.status_code == 200, saved.text
    updated = saved.json()
    assert updated["pcb"] == _valid_design()
    new_spec = client.get(f"/api/projects/{project_id}/pcb").json()
    assert new_spec["design"] == _valid_design()
    assert new_spec["width_mm"] == 90.0
    assert new_spec["module"]["rotation_deg"] == 90
    assert new_spec["checks"] == []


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
def test_real_tsci_carrier_export(client: TestClient) -> None:
    project = _create_project(client, parts=_parts_v1())
    project = client.get(f"/api/projects/{project['id']}").json()

    data = json.loads(export_pcb_with_tsci(project, "json"))
    assert not [
        item for item in data if str(item.get("type", "")).endswith("_error")
    ]
    boards = [item for item in data if item["type"] == "pcb_board"]
    assert len(boards) == 1
    assert boards[0]["width"] == pytest.approx(64.0, abs=0.01)
    assert boards[0]["height"] == pytest.approx(51.0, abs=0.01)
    assert boards[0]["thickness"] == pytest.approx(1.6, abs=0.01)
    holes = [item for item in data if item["type"] == "pcb_hole"]
    hole_xy = {(round(item["x"], 2), round(item["y"], 2)) for item in holes}
    assert hole_xy == {
        (-28.5, 22.0),
        (28.5, 22.0),
        (-28.5, -22.0),
        (28.5, -22.0),
    }
    source_names = {
        item["source_component_id"]: item.get("name")
        for item in data
        if item["type"] == "source_component"
    }
    components = [item for item in data if item["type"] == "pcb_component"]
    names = {source_names.get(item.get("source_component_id")) for item in components}
    assert {"M1", "M2", "R1", "D1"} <= names
    traces = [item for item in data if item["type"] == "pcb_trace"]
    assert len(traces) >= 3
    assert all(
        isinstance(trace.get("route"), list) and len(trace["route"]) >= 2
        for trace in traces
    )
    # M1 pin 1 (EN) sits at the right-hand end of the top row.
    en_holes = [
        item
        for item in data
        if item["type"] == "pcb_plated_hole"
        and item.get("x") is not None
        and abs(item["x"] - 17.78) < 0.02
        and abs(item["y"] - 21.035) < 0.02
    ]
    assert en_holes, "no plated hole at the EN pin position"

    gerbers = export_pcb_with_tsci(project, "gerbers")
    with zipfile.ZipFile(io.BytesIO(gerbers)) as archive:
        names = set(archive.namelist())
        assert {"F_Cu.gbr", "B_Cu.gbr", "Edge_Cuts.gbr", "F_SilkScreen.gbr"} <= names
        assert any(name.endswith(".drl") for name in names)
