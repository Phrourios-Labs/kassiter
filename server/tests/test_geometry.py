"""Check the shared Uno R3 geometry against the KiCad footprint.

The numbers below are pad and hole positions copied from KiCad's
Module:Arduino_UNO_R3_WithMountingHoles (origin at the NC pad, y towards the
digital header). They are written out here on purpose, so an edit to
uno_r3.json cannot also change what it is tested against.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import pytest

from padstack_server import mechanical, pcb
from padstack_server.fit_template import render_fit_template
from padstack_server.geometry import PIN_POSITIONS_MM, UNO_R3, connector_overhang_mm
from padstack_server.pcb_tscircuit import export_pcb_with_tsci

KICAD_CENTRE = (6.35, 24.13)
KICAD_PADS = {
    "NC": (0, 0), "IOREF": (2.54, 0), "RESET": (5.08, 0), "3V3": (7.62, 0),
    "5V": (10.16, 0), "GND1": (12.7, 0), "GND2": (15.24, 0), "VIN": (17.78, 0),
    "A0": (22.86, 0), "A1": (25.4, 0), "A2": (27.94, 0), "A3": (30.48, 0),
    "A4": (33.02, 0), "A5": (35.56, 0),
    "D0": (35.56, 48.26), "D1": (33.02, 48.26), "D2": (30.48, 48.26),
    "D3": (27.94, 48.26), "D4": (25.4, 48.26), "D5": (22.86, 48.26),
    "D6": (20.32, 48.26), "D7": (17.78, 48.26), "D8": (13.72, 48.26),
    "D9": (11.18, 48.26), "D10": (8.64, 48.26), "D11": (6.1, 48.26),
    "D12": (3.56, 48.26), "D13": (1.02, 48.26), "GND3": (-1.52, 48.26),
    "AREF": (-4.06, 48.26), "SDA": (-6.6, 48.26), "SCL": (-9.14, 48.26),
}
KICAD_HOLES = {(-13.97, 0), (-12.7, 48.26), (38.1, 33.02), (38.1, 5.08)}

PROJECT: dict[str, Any] = {
    "id": "geometry",
    "name": "Geometry",
    "boards": [{"id": "uno-1", "template": "arduino-uno-r3", "position": [0, 0, 0]}],
    "parts": [],
    "wires": [],
}


def _centred(point: tuple[float, float]) -> tuple[float, float]:
    return (round(point[0] - KICAD_CENTRE[0], 3), round(point[1] - KICAD_CENTRE[1], 3))


def test_pins_match_kicad() -> None:
    assert set(PIN_POSITIONS_MM) == set(KICAD_PADS)
    for name, raw in KICAD_PADS.items():
        assert PIN_POSITIONS_MM[name] == pytest.approx(_centred(raw), abs=0.011), name


def test_holes_match_kicad_in_board_pcb_and_casing() -> None:
    expected = {_centred(raw) for raw in KICAD_HOLES}
    assert {(h["x_mm"], h["y_mm"]) for h in UNO_R3["mounting_holes"]} == expected
    spec = pcb.build_board_spec(PROJECT)
    assert {(h["x_mm"], h["y_mm"]) for h in spec["mounting_holes"]} == expected
    board = mechanical.derive_board(PROJECT)
    assert {(h["x_mm"], -h["y_mm"]) for h in board["mounting_holes"]} == expected


def test_orientation_and_the_famous_header_gap() -> None:
    pins = PIN_POSITIONS_MM
    assert pins["SCL"][0] < pins["D13"][0] < pins["D8"][0] < pins["D7"][0] < pins["D0"][0]
    assert pins["D7"][0] - pins["D8"][0] == pytest.approx(4.06)
    assert pins["D0"][1] - pins["A5"][1] == pytest.approx(48.26)
    assert pins["D0"][0] == pins["A5"][0]
    usb = UNO_R3["connectors"]["usb"]
    power = UNO_R3["connectors"]["power"]
    assert usb["y_mm"] > 0 > power["y_mm"]
    assert connector_overhang_mm("usb") == pytest.approx(6.35)


def test_parts_stay_clear_of_sockets_headers_and_holes() -> None:
    reach_x, reach_y = 3.5, 4.5
    for x, y in pcb.PART_SLOTS:
        assert x - reach_x > UNO_R3["connectors"]["power"]["x_max_mm"]
        assert abs(y) + reach_y < 24.13 - 1.2
        for hole in UNO_R3["mounting_holes"]:
            dx = max(abs(hole["x_mm"] - x) - reach_x, 0)
            dy = max(abs(hole["y_mm"] - y) - reach_y, 0)
            assert (dx * dx + dy * dy) ** 0.5 > hole["diameter_mm"] / 2 + 0.5


@pytest.mark.parametrize("view,size", [("letter", ("215.9mm", "279.4mm")), ("a4", ("210mm", "297mm"))])
def test_fit_check_prints_at_true_scale(view: str, size: tuple[str, str]) -> None:
    root = ElementTree.fromstring(render_fit_template(pcb.build_board_spec(PROJECT), view))
    assert (root.get("width"), root.get("height")) == size
    box = [float(value) for value in root.get("viewBox", "").split()]
    assert f"{box[2]:g}mm" == size[0] and f"{box[3]:g}mm" == size[1]
    ns = "{http://www.w3.org/2000/svg}"
    pads = [node for node in root.iter() if node.get("class") == "pin"]
    holes = [node for node in root.iter(f"{ns}circle") if node.get("class") == "hole"]
    assert (len(pads), len(holes)) == (32, 4)
    drawn = {(float(n.get("cx")), -float(n.get("cy"))) for n in holes}
    assert drawn == {(h["x_mm"], h["y_mm"]) for h in UNO_R3["mounting_holes"]}


def test_fit_check_route(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from padstack_server.config import Settings
    from padstack_server.main import create_app

    client = TestClient(create_app(Settings(data_dir=tmp_path)))
    created = client.post("/api/projects", json={"name": "Fit"}).json()
    project = created.get("project", created)
    base = f"/api/projects/{project['id']}/pcb/fit-check.svg"
    preview = client.get(base, params={"view": "board"})
    assert preview.status_code == 200
    assert preview.headers["content-type"].startswith("image/svg+xml")
    assert "content-disposition" not in preview.headers
    page = client.get(base)
    assert "fit-check-letter.svg" in page.headers["content-disposition"]
    assert client.get(base, params={"view": "poster"}).status_code == 400


def test_fit_check_escapes_names() -> None:
    project = {**PROJECT, "name": "<script>alert(1)</script>"}
    svg = render_fit_template(pcb.build_board_spec(project), "letter")
    assert "<script>" not in svg
    ElementTree.fromstring(svg)


def _tsci() -> str | None:
    configured = os.environ.get("PADSTACK_TSCI_BIN", "")
    return configured if configured and Path(configured).is_file() else shutil.which("tsci")


@pytest.mark.skipif(_tsci() is None, reason="tsci is not installed")
def test_exported_board_has_every_pad_and_hole_in_the_real_place() -> None:
    items = json.loads(export_pcb_with_tsci(PROJECT, "json"))
    ports = {i["source_port_id"]: i for i in items if i["type"] == "source_port"}
    pcb_ports = {
        i["pcb_port_id"]: ports[i["source_port_id"]] for i in items if i["type"] == "pcb_port"
    }
    seen: dict[str, tuple[float, float]] = {}
    for item in items:
        if item["type"] == "pcb_plated_hole" and item.get("pcb_port_id") in pcb_ports:
            port = pcb_ports[item["pcb_port_id"]]
            for hint in [port.get("name"), *port.get("port_hints", [])]:
                if hint in KICAD_PADS:
                    seen[hint] = (item["x"], item["y"])
    assert set(seen) == set(KICAD_PADS)
    for name, raw in KICAD_PADS.items():
        assert seen[name] == pytest.approx(_centred(raw), abs=0.02), name
    holes = {(round(i["x"], 2), round(i["y"], 2)) for i in items if i["type"] == "pcb_hole"}
    assert holes == {_centred(raw) for raw in KICAD_HOLES}
