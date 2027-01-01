from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from kassiter_server import breadboards
from kassiter_server.agent import _is_valid_anchor
from kassiter_server.build_steps import build_steps, build_steps_markdown
from kassiter_server.circuit import analyze_project
from kassiter_server.config import Settings
from kassiter_server.fabrication import (
    build_bom_rows,
    build_netlist,
    render_bom_csv,
    render_build_sheet,
)
from kassiter_server.instruments import MeasureError, measure, valid_anchor_syntax
from kassiter_server.main import create_app


def make_project(
    wires: list[dict[str, Any]] | None = None,
    *,
    parts: list[dict[str, Any]] | None = None,
    modules: list[dict[str, Any]] | None = None,
    breadboard: str | None = None,
    power: bool = False,
) -> dict[str, Any]:
    project: dict[str, Any] = {
        "version": 1,
        "id": "bb-test",
        "name": "Breadboard Test",
        "mode": "lab",
        "lesson": None,
        "created_at": "2027-01-01T00:00:00Z",
        "updated_at": "2027-01-01T00:00:00Z",
        "revision": 1,
        "boards": [{"id": "uno-1", "template": "arduino-uno-r3"}],
        "parts": copy.deepcopy(parts or []),
        "wires": copy.deepcopy(wires or []),
        "modules": copy.deepcopy(modules or []),
        "bench": {"power": power, "outputs": {"D13": "high"}},
        "attachments": [],
        "notes": [],
    }
    if breadboard is not None:
        project["breadboard"] = breadboard
    return project


def wire(wire_id: str, start: str, end: str) -> dict[str, str]:
    return {"id": wire_id, "from": start, "to": end}


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    settings = Settings(
        data_dir=tmp_path / "data", web_dist=tmp_path / "missing-web"
    )
    return TestClient(create_app(settings))


def test_geometry_helpers_for_both_sizes() -> None:
    assert breadboards.GEOMETRY["600"]["cols"] == 60
    assert breadboards.GEOMETRY["600"]["rail_holes"] == 50
    assert breadboards.GEOMETRY["600"]["tie_points"] == 600
    assert breadboards.GEOMETRY["400"]["cols"] == 30
    assert breadboards.GEOMETRY["400"]["rail_holes"] == 25
    assert breadboards.GEOMETRY["400"]["tie_points"] == 400
    assert breadboards.GEOMETRY["400"]["width_mm"] == 84.0
    assert breadboards.GEOMETRY["400"]["depth_mm"] == 54.3
    assert breadboards.is_hole("e1", "400")
    assert breadboards.is_hole("e30", "400")
    assert not breadboards.is_hole("e31", "400")
    assert breadboards.is_rail("TR1", "400")
    assert breadboards.is_rail("TR25", "400")
    assert not breadboards.is_rail("TR26", "400")
    assert breadboards.is_hole("e60", "600")
    assert not breadboards.is_hole("e61", "600")
    assert breadboards.is_rail("TR50", "600")
    assert not breadboards.is_rail("TR51", "600")
    assert breadboards.size_for_project({}) == "600"
    assert breadboards.size_for_project({"breadboard": "400"}) == "400"
    assert breadboards.size_for_project({"breadboard": "800"}) == "600"
    with pytest.raises(ValueError):
        breadboards.normalize_size("800")
    assert breadboards.normalize_size(None) == "600"


def test_create_400_project_through_api(client: TestClient) -> None:
    default = client.post("/api/projects", json={"template": "blank"})
    assert default.status_code == 201
    assert default.json()["breadboard"] == "600"
    assert default.json()["modules"] == []

    created = client.post(
        "/api/projects", json={"template": "blank", "breadboard": "400"}
    )
    assert created.status_code == 201, created.text
    project = created.json()
    assert project["breadboard"] == "400"
    assert project["modules"] == []
    loaded = client.get(f"/api/projects/{project['id']}")
    assert loaded.status_code == 200
    assert loaded.json()["breadboard"] == "400"

    for value in ("800", "300", "abc", ""):
        bad = client.post(
            "/api/projects", json={"template": "blank", "breadboard": value}
        )
        assert bad.status_code == 400, value
        assert bad.json()["error"] == "validation_error"

    blink = client.post(
        "/api/projects", json={"template": "blink-uno", "breadboard": "400"}
    )
    assert blink.status_code == 400


def test_store_rejects_invalid_breadboard_on_save(client: TestClient) -> None:
    project = client.post("/api/projects", json={"template": "blank"}).json()
    changed = copy.deepcopy(project)
    changed["breadboard"] = "800"
    bad = client.put(
        f"/api/projects/{project['id']}",
        json={"project": changed, "expected_revision": project["revision"]},
    )
    assert bad.status_code == 400
    assert bad.json()["error"] == "validation_error"

    changed["breadboard"] = "400"
    good = client.put(
        f"/api/projects/{project['id']}",
        json={"project": changed, "expected_revision": project["revision"]},
    )
    assert good.status_code == 200
    assert good.json()["breadboard"] == "400"


def test_400_circuit_accepts_e30_and_tr25_and_rejects_e31_and_tr26() -> None:
    project = make_project(
        breadboard="400",
        wires=[
            wire("w1", "uno-1:D13", "e30"),
            wire("w2", "e30", "e31"),
            wire("w3", "uno-1:GND1", "TR25"),
            wire("w4", "TR25", "TR26"),
        ],
    )
    result = analyze_project(project)
    unknown = [w for w in result["warnings"] if w["code"] == "unknown_anchor"]
    assert len(unknown) == 2
    messages = " ".join(w["message"] for w in unknown)
    assert "e31" in messages
    assert "TR26" in messages
    assert "e30" in result["net_of"]
    assert "TR25" in result["net_of"]
    assert "e31" not in result["net_of"]
    assert "TR26" not in result["net_of"]
    probe_anchors = {probe["anchor"] for probe in result["probes"]}
    assert "e30" in probe_anchors
    assert "TR25" in probe_anchors
    assert "e31" not in probe_anchors
    assert result["status"] == "warning"


def test_600_circuit_and_old_project_accept_e60_and_tr50() -> None:
    explicit = make_project(
        breadboard="600",
        wires=[
            wire("w1", "uno-1:D13", "e60"),
            wire("w2", "e60", "e61"),
            wire("w3", "uno-1:GND1", "TR50"),
            wire("w4", "TR50", "TR51"),
        ],
    )
    result = analyze_project(explicit)
    unknown = [w for w in result["warnings"] if w["code"] == "unknown_anchor"]
    assert len(unknown) == 2
    messages = " ".join(w["message"] for w in unknown)
    assert "e61" in messages
    assert "TR51" in messages
    assert "e60" in result["net_of"]
    assert "TR50" in result["net_of"]
    assert result["net_of"].get("e31") is None

    old = make_project(
        wires=[
            wire("w1", "uno-1:D13", "e60"),
            wire("w2", "uno-1:GND1", "TR50"),
        ]
    )
    assert "breadboard" not in old
    old_result = analyze_project(old)
    assert "e60" in old_result["net_of"]
    assert "TR50" in old_result["net_of"]
    assert not [
        w for w in old_result["warnings"] if w["code"] == "unknown_anchor"
    ]


def test_400_out_of_range_part_anchor_is_skipped_like_unknown_anchor() -> None:
    bad_part = {
        "id": "r1",
        "kind": "resistor",
        "name": "R1",
        "value": 220,
        "pins": {"a": "e30", "b": "e31"},
    }
    project = make_project(breadboard="400", parts=[bad_part])
    result = analyze_project(project)
    assert result["resistors"] == []
    assert any(
        w["code"] == "unknown_anchor" and "e31" in w["message"]
        for w in result["warnings"]
    )
    steps = build_steps(project)["steps"]
    part_steps = [step for step in steps if step["kind"] == "part"]
    assert len(part_steps) == 1
    assert part_steps[0]["anchors"] == ["e30"]

    both_bad = {**bad_part, "pins": {"a": "e31", "b": "e32"}}
    assert build_steps(make_project(breadboard="400", parts=[both_bad]))[
        "steps"
    ] == []

    good_part = {**bad_part, "pins": {"a": "e25", "b": "e30"}}
    good = make_project(breadboard="400", parts=[good_part])
    good_steps = build_steps(good)["steps"]
    assert len(good_steps) == 1
    assert good_steps[0]["detail"] == "Breadboard holes e25 and e30."


def test_400_build_steps_probes_bom_netlist_and_sheet() -> None:
    part = {
        "id": "r1",
        "kind": "resistor",
        "name": "R1",
        "value": 220,
        "pins": {"a": "e25", "b": "e30"},
    }
    project = make_project(
        breadboard="400",
        parts=[part],
        wires=[
            wire("w1", "uno-1:D13", "e25"),
            wire("w2", "e30", "uno-1:GND1"),
        ],
        power=True,
    )
    result = analyze_project(project)
    probes = {probe["anchor"]: probe for probe in result["probes"]}
    assert "e25" in probes
    assert "e30" in probes
    assert "e31" not in probes
    assert "TR25" not in probes

    data = build_steps(project)
    assert data["counts"] == {"parts": 1, "wires": 2, "steps": 3}
    wire_steps = [step for step in data["steps"] if step["kind"] == "wire"]
    assert wire_steps[0]["to"]["label"] == "breadboard hole e25"
    assert wire_steps[1]["from"]["label"] == "breadboard hole e30"
    markdown = build_steps_markdown(project)
    assert "breadboard hole e25" in markdown

    rows = build_bom_rows(project)
    assert [row["Reference"] for row in rows] == ["uno-1", "R1"]
    assert "R1" in render_bom_csv(project)

    netlist = build_netlist(project)
    anchors = {anchor for net in netlist["nets"] for anchor in net["anchors"]}
    assert {"e25", "e30"} <= anchors
    sheet = render_build_sheet(project)
    assert "| R1 | Resistor |" in sheet


def test_instruments_use_active_breadboard_size() -> None:
    project_400 = make_project(
        breadboard="400",
        wires=[
            wire("w1", "uno-1:5V", "TR25"),
            wire("w2", "TR25", "e30"),
        ],
        power=True,
    )
    reading = measure(
        project_400, "voltage", from_anchor="e30", to_anchor="uno-1:GND1"
    )
    assert reading["valid"] is True
    assert reading["value"] == pytest.approx(5.0, abs=0.1)
    assert valid_anchor_syntax("TR25", "400")
    assert not valid_anchor_syntax("TR26", "400")
    with pytest.raises(MeasureError):
        measure(project_400, "voltage", from_anchor="e31", to_anchor="e30")
    with pytest.raises(MeasureError):
        measure(project_400, "voltage", from_anchor="TR26", to_anchor="e30")

    project_600 = make_project(
        wires=[wire("w1", "uno-1:5V", "TR50")], power=True
    )
    assert valid_anchor_syntax("e31", "600")
    assert valid_anchor_syntax("TR50", "600")
    assert not valid_anchor_syntax("TR51", "600")
    old_hole = measure(
        project_600, "voltage", from_anchor="e31", to_anchor="uno-1:GND1"
    )
    assert old_hole["valid"] is False
    assert "not in the circuit" in old_hole["reason"]
    rail_reading = measure(
        project_600, "voltage", from_anchor="TR50", to_anchor="uno-1:GND1"
    )
    assert rail_reading["valid"] is True
    assert rail_reading["value"] == pytest.approx(5.0, abs=0.1)


def test_agent_anchor_validation_uses_active_breadboard_size() -> None:
    project_400 = make_project(
        breadboard="400",
        modules=[
            {
                "id": "cc1101-1",
                "template": "cc1101",
                "position": [2.0, 0.0, 1.0],
                "rotation": 0,
            }
        ],
    )
    assert _is_valid_anchor(project_400, "e30")
    assert not _is_valid_anchor(project_400, "e31")
    assert _is_valid_anchor(project_400, "TR25")
    assert not _is_valid_anchor(project_400, "TR26")
    assert _is_valid_anchor(project_400, "cc1101-1:VCC")
    assert not _is_valid_anchor(project_400, "cc1101-1:NOPE")

    project_600 = make_project()
    assert _is_valid_anchor(project_600, "e60")
    assert _is_valid_anchor(project_600, "e31")
    assert _is_valid_anchor(project_600, "TR50")
    assert not _is_valid_anchor(project_600, "TR51")
