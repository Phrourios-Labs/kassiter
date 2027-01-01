from __future__ import annotations

import copy
import io
import json
import zipfile
from typing import Any

import pytest

from kassiter_server import fabrication
from kassiter_server.circuit import analyze_project
from kassiter_server.pcb import build_board_spec
from kassiter_server.pcb_checks import PART_COURTYARD_MM, check_carrier
from kassiter_server.pcb_design import (
    DIODE_PAD_OFFSETS_MM,
    PART_COURTYARD_MM as DESIGN_COURTYARD_MM,
    PART_PAD_OFFSETS_MM,
    default_design,
)
from kassiter_server.pcb_exports import bom_csv, placement_csv
from kassiter_server.pcb_tscircuit import (
    PcbToolchainUnavailable,
    export_pcb_with_tsci,
    generate_tsx,
    resolve_tsci,
)


def _project(
    parts: list[Any] | None = None,
    wires: list[Any] | None = None,
    *,
    power: bool = False,
    board: str = "arduino-uno-r3",
    board_id: str = "uno-1",
) -> dict[str, Any]:
    return {
        "version": 1,
        "id": "new-parts",
        "name": "New parts",
        "mode": "lab",
        "lesson": None,
        "boards": [
            {
                "id": board_id,
                "template": board,
                "position": [0, 0, 0],
                "rotation": [0, 0, 0],
            }
        ],
        "parts": copy.deepcopy(parts or []),
        "wires": copy.deepcopy(wires or []),
        "bench": {"power": power, "outputs": {}},
        "attachments": [],
        "notes": [],
    }


def _part(kind: str, part_id: str, name: str, pins: dict[str, str], **fields: Any) -> dict[str, Any]:
    part = {"id": part_id, "kind": kind, "name": name, "pins": pins}
    part.update(fields)
    return part


def _four_parts() -> list[dict[str, Any]]:
    return [
        _part("capacitor", "c1", "C1", {"a": "e18", "b": "e20"}, capacitance_nf=100),
        _part(
            "electrolytic",
            "c2",
            "C2",
            {"plus": "e22", "minus": "e24"},
            capacitance_uf=10,
            voltage=25,
        ),
        _part("diode", "d1", "D1", {"anode": "e26", "cathode": "e30"}, model="1N4007"),
        _part("buzzer", "ls1", "LS1", {"plus": "e32", "minus": "e35"}, rated_v=5),
    ]


def _uno_wires() -> list[dict[str, str]]:
    return [
        {"id": "w1", "from": "uno-1:5V", "to": "e18", "color": "red"},
        {"id": "w2", "from": "uno-1:GND1", "to": "e20", "color": "black"},
        {"id": "w3", "from": "uno-1:5V", "to": "e22", "color": "red"},
        {"id": "w4", "from": "uno-1:GND1", "to": "e24", "color": "black"},
        {"id": "w5", "from": "uno-1:D13", "to": "e26", "color": "amber"},
        {"id": "w6", "from": "uno-1:GND1", "to": "e30", "color": "black"},
        {"id": "w7", "from": "uno-1:5V", "to": "e32", "color": "red"},
        {"id": "w8", "from": "uno-1:GND1", "to": "e35", "color": "black"},
    ]


def _uno_all_parts(power: bool = True) -> dict[str, Any]:
    return _project(_four_parts(), _uno_wires(), power=power)


def _carrier_all_parts() -> dict[str, Any]:
    parts = [
        _part(
            "capacitor",
            "c1",
            "C1",
            {"a": "esp32-v1-1:D23", "b": "esp32-v1-1:D22"},
            capacitance_nf=100,
        ),
        _part(
            "electrolytic",
            "c2",
            "C2",
            {"plus": "esp32-v1-1:D21", "minus": "esp32-v1-1:D19"},
            capacitance_uf=10,
            voltage=25,
        ),
        _part(
            "diode",
            "d1",
            "D1",
            {"anode": "esp32-v1-1:D18", "cathode": "esp32-v1-1:D5"},
            model="1N4007",
        ),
        _part(
            "buzzer",
            "ls1",
            "LS1",
            {"plus": "esp32-v1-1:D4", "minus": "esp32-v1-1:D2"},
            rated_v=5,
        ),
    ]
    return _project(parts, [], board="esp32-devkit-v1", board_id="esp32-v1-1")


def _real_tsci_available() -> bool:
    try:
        resolve_tsci()
    except PcbToolchainUnavailable:
        return False
    return True


# ---------------------------------------------------------------------------
# Solver readings


def test_capacitor_open_at_dc_reading() -> None:
    project = _project(
        [_part("capacitor", "c1", "C1", {"a": "e10", "b": "e12"}, capacitance_nf=100)],
        [
            {"id": "w1", "from": "uno-1:5V", "to": "e10", "color": "red"},
            {"id": "w2", "from": "uno-1:GND1", "to": "e12", "color": "black"},
        ],
        power=True,
    )
    result = analyze_project(project)
    assert result["status"] == "ok"
    assert result["warnings"] == []
    assert result["capacitors"] == [
        {
            "part_id": "c1",
            "name": "C1",
            "kind": "capacitor",
            "capacitance_nf": 100,
            "voltage_drop_v": pytest.approx(5.0, abs=0.01),
        }
    ]
    # Open at DC: the supply delivers almost no current.
    assert result["supply"]["current_ma"] == pytest.approx(0.0, abs=1e-6)


def test_electrolytic_valid_reading() -> None:
    parts = [
        _part(
            "electrolytic",
            "c2",
            "C2",
            {"plus": "e10", "minus": "e12"},
            capacitance_uf=10,
            voltage=25,
        )
    ]
    wires = [
        {"id": "w1", "from": "uno-1:5V", "to": "e10", "color": "red"},
        {"id": "w2", "from": "uno-1:GND1", "to": "e12", "color": "black"},
    ]
    result = analyze_project(_project(parts, wires, power=True))
    assert result["status"] == "ok"
    assert result["warnings"] == []
    assert result["capacitors"] == [
        {
            "part_id": "c2",
            "name": "C2",
            "kind": "electrolytic",
            "voltage_drop_v": pytest.approx(5.0, abs=0.01),
            "reverse": False,
            "overvoltage": False,
        }
    ]


def test_electrolytic_reversed_warning_only_when_powered() -> None:
    parts = [
        _part(
            "electrolytic",
            "c2",
            "C2",
            {"plus": "e10", "minus": "e12"},
            capacitance_uf=10,
            voltage=25,
        )
    ]
    wires = [
        {"id": "w1", "from": "uno-1:GND1", "to": "e10", "color": "black"},
        {"id": "w2", "from": "uno-1:5V", "to": "e12", "color": "red"},
    ]
    unpowered = analyze_project(_project(parts, wires, power=False))
    assert unpowered["warnings"] == []
    assert unpowered["capacitors"][0]["reverse"] is False
    assert unpowered["status"] == "off"

    result = analyze_project(_project(parts, wires, power=True))
    assert result["status"] == "error"
    entry = result["capacitors"][0]
    assert entry["kind"] == "electrolytic"
    assert entry["reverse"] is True
    assert entry["overvoltage"] is False
    assert entry["voltage_drop_v"] < -4.0
    warnings = [w for w in result["warnings"] if w["code"] == "electrolytic_reversed"]
    assert len(warnings) == 1
    warning = warnings[0]
    assert warning["severity"] == "error"
    assert warning["title"] == "Electrolytic capacitor reversed"
    assert warning["part_id"] == "c2"
    assert "plus" in warning["suggestion"].lower() and "minus" in warning["suggestion"].lower()
    assert warning["anchors"] == ["e10", "e12"]


def test_electrolytic_overvoltage_warning() -> None:
    parts = [
        _part(
            "electrolytic",
            "c2",
            "C2",
            {"plus": "e10", "minus": "e12"},
            capacitance_uf=10,
            voltage=3,
        )
    ]
    wires = [
        {"id": "w1", "from": "uno-1:5V", "to": "e10", "color": "red"},
        {"id": "w2", "from": "uno-1:GND1", "to": "e12", "color": "black"},
    ]
    result = analyze_project(_project(parts, wires, power=True))
    assert result["status"] == "error"
    entry = result["capacitors"][0]
    assert entry["overvoltage"] is True
    assert entry["reverse"] is False
    warnings = [w for w in result["warnings"] if w["code"] == "electrolytic_overvoltage"]
    assert len(warnings) == 1
    assert warnings[0]["severity"] == "error"
    assert warnings[0]["title"] == "Electrolytic capacitor over voltage"
    assert warnings[0]["part_id"] == "c2"
    assert "rating" in warnings[0]["suggestion"].lower()


def test_diode_forward_reading_and_reverse_off() -> None:
    parts = [
        _part("resistor", "r1", "R1", {"a": "e10", "b": "e12"}, value=220),
        _part("diode", "d1", "D1", {"anode": "e12", "cathode": "e14"}, model="1N4007"),
    ]
    wires = [
        {"id": "w1", "from": "uno-1:5V", "to": "e10", "color": "red"},
        {"id": "w2", "from": "e14", "to": "uno-1:GND1", "color": "black"},
    ]
    result = analyze_project(_project(parts, wires, power=True))
    assert result["status"] == "ok"
    assert result["warnings"] == []
    diode = result["diodes"][0]
    assert diode["part_id"] == "d1"
    assert diode["name"] == "D1"
    assert diode["model"] == "1N4007"
    assert diode["forward"] is True
    assert 18.0 <= diode["current_ma"] <= 21.0
    assert 0.7 <= diode["voltage_drop_v"] <= 0.75

    reverse_parts = [
        _part("resistor", "r1", "R1", {"a": "e10", "b": "e12"}, value=220),
        _part("diode", "d1", "D1", {"anode": "e14", "cathode": "e12"}, model="1N4007"),
    ]
    reverse_wires = [
        {"id": "w1", "from": "uno-1:5V", "to": "e10", "color": "red"},
        {"id": "w2", "from": "e14", "to": "uno-1:GND1", "color": "black"},
    ]
    reverse = analyze_project(_project(reverse_parts, reverse_wires, power=True))
    diode = reverse["diodes"][0]
    assert diode["forward"] is False
    assert diode["current_ma"] == pytest.approx(0.0, abs=1e-6)
    assert diode["voltage_drop_v"] < -4.0
    assert reverse["status"] == "ok"


def test_diode_overcurrent_model_limits() -> None:
    wires = [
        {"id": "w1", "from": "uno-1:5V", "to": "e10", "color": "red"},
        {"id": "w2", "from": "e12", "to": "uno-1:GND1", "color": "black"},
    ]
    parts_4148 = [
        _part("resistor", "r1", "R1", {"a": "e10", "b": "e14"}, value=15),
        _part("diode", "d1", "D1", {"anode": "e14", "cathode": "e12"}, model="1N4148"),
    ]
    result = analyze_project(_project(parts_4148, wires, power=True))
    assert result["diodes"][0]["model"] == "1N4148"
    assert result["diodes"][0]["current_ma"] > 200.0
    warnings = [w for w in result["warnings"] if w["code"] == "diode_overcurrent"]
    assert len(warnings) == 1
    assert warnings[0]["severity"] == "error"
    assert warnings[0]["title"] == "Diode overcurrent"
    assert warnings[0]["part_id"] == "d1"
    assert result["status"] == "error"

    parts_4007 = copy.deepcopy(parts_4148)
    parts_4007[1]["model"] = "1N4007"
    result_4007 = analyze_project(_project(parts_4007, wires, power=True))
    assert result_4007["diodes"][0]["forward"] is True
    assert result_4007["diodes"][0]["current_ma"] > 200.0
    assert not [w for w in result_4007["warnings"] if w["code"] == "diode_overcurrent"]
    assert result_4007["status"] == "ok"


def test_buzzer_readings_and_warnings() -> None:
    parts = [_part("buzzer", "ls1", "LS1", {"plus": "e10", "minus": "e12"}, rated_v=5)]
    wires = [
        {"id": "w1", "from": "uno-1:5V", "to": "e10", "color": "red"},
        {"id": "w2", "from": "uno-1:GND1", "to": "e12", "color": "black"},
    ]
    result = analyze_project(_project(parts, wires, power=True))
    assert result["status"] == "ok"
    assert result["warnings"] == []
    buzzer = result["buzzers"][0]
    assert buzzer["part_id"] == "ls1"
    assert buzzer["name"] == "LS1"
    assert buzzer["rated_v"] == 5
    assert buzzer["sounding"] is True
    assert buzzer["voltage_v"] == pytest.approx(4.997, abs=0.01)
    assert 33.0 <= buzzer["current_ma"] <= 33.5

    # A 12 V buzzer on 3V3 is not loud enough to sound.
    low_parts = [_part("buzzer", "ls1", "LS1", {"plus": "e10", "minus": "e12"}, rated_v=12)]
    low_wires = [
        {"id": "w1", "from": "uno-1:3V3", "to": "e10", "color": "red"},
        {"id": "w2", "from": "uno-1:GND1", "to": "e12", "color": "black"},
    ]
    low = analyze_project(_project(low_parts, low_wires, power=True))
    assert low["buzzers"][0]["sounding"] is False
    assert low["buzzers"][0]["voltage_v"] == pytest.approx(3.296, abs=0.01)
    assert low["status"] == "ok"

    # Reversed buzzer.
    rev_parts = [_part("buzzer", "ls1", "LS1", {"plus": "e12", "minus": "e10"}, rated_v=5)]
    rev = analyze_project(_project(rev_parts, wires, power=True))
    assert rev["status"] == "error"
    assert rev["buzzers"][0]["sounding"] is False
    assert rev["buzzers"][0]["voltage_v"] < -4.0
    rev_warnings = [w for w in rev["warnings"] if w["code"] == "buzzer_reversed"]
    assert len(rev_warnings) == 1
    assert rev_warnings[0]["severity"] == "error"
    assert rev_warnings[0]["title"] == "Buzzer reversed"

    # Over voltage.
    over_parts = [_part("buzzer", "ls1", "LS1", {"plus": "e10", "minus": "e12"}, rated_v=3.3)]
    over = analyze_project(_project(over_parts, wires, power=True))
    assert over["status"] == "error"
    over_warnings = [w for w in over["warnings"] if w["code"] == "buzzer_overvoltage"]
    assert len(over_warnings) == 1
    assert over_warnings[0]["severity"] == "error"
    assert over_warnings[0]["title"] == "Buzzer over voltage"


def test_unpowered_new_parts_give_zero_readings_and_no_warnings() -> None:
    result = analyze_project(_uno_all_parts(power=False))
    assert result["status"] == "off"
    assert result["warnings"] == []
    assert [c["kind"] for c in result["capacitors"]] == ["capacitor", "electrolytic"]
    for capacitor in result["capacitors"]:
        assert capacitor["voltage_drop_v"] == 0.0
    assert result["capacitors"][1]["reverse"] is False
    assert result["capacitors"][1]["overvoltage"] is False
    diode = result["diodes"][0]
    assert diode["forward"] is False
    assert diode["current_ma"] == 0.0
    assert diode["voltage_drop_v"] == 0.0
    buzzer = result["buzzers"][0]
    assert buzzer["sounding"] is False
    assert buzzer["voltage_v"] == 0.0
    assert buzzer["current_ma"] == 0.0


def test_empty_project_has_new_result_arrays() -> None:
    result = analyze_project({})
    assert result["capacitors"] == []
    assert result["diodes"] == []
    assert result["buzzers"] == []
    assert result["leds"] == []
    assert result["resistors"] == []
    assert result["buttons"] == []


# ---------------------------------------------------------------------------
# Malformed parts


def test_malformed_new_parts_warn_and_skip() -> None:
    valid = _part(
        "capacitor", "c5", "C5", {"a": "e10", "b": "e12"}, capacitance_nf=1000
    )
    parts: list[Any] = [
        _part("capacitor", "c1", "C1", {"a": "e1", "b": "e2"}, capacitance_nf=0.05),
        _part("capacitor", "c2", "C2", {"a": "e1", "b": "e2"}, capacitance_nf=True),
        _part("capacitor", "c3", "C3", {"a": "e1", "b": "e2"}, capacitance_nf=float("nan")),
        _part("capacitor", "c4", "C4", {"a": "e1"}, capacitance_nf=100),
        _part(
            "electrolytic",
            "e1",
            "E1",
            {"plus": "e1", "minus": "e2"},
            capacitance_uf=10,
            voltage=0,
        ),
        _part(
            "electrolytic",
            "e2",
            "E2",
            {"plus": "e1", "minus": "e2"},
            capacitance_uf=10,
            voltage=101,
        ),
        _part(
            "electrolytic",
            "e3",
            "E3",
            {"plus": "e1", "minus": "e2"},
            capacitance_uf="10",
            voltage=25,
        ),
        _part("diode", "d1", "D1", {"anode": "e1", "cathode": "e2"}, model="1N5819"),
        _part("diode", "d2", "D2", {"anode": "e1", "cathode": "e2"}, model=4007),
        _part("buzzer", "b1", "B1", {"plus": "e1", "minus": "e2"}, rated_v=9),
        _part("buzzer", "b2", "B2", {"plus": "e1", "minus": "e2"}, rated_v="5"),
        _part("transistor", "q1", "Q1", {"a": "e1", "b": "e2"}),
        valid,
        "not-a-dict",
    ]
    project = _project(parts, [], power=False)
    result = analyze_project(project)
    assert result["status"] == "warning"
    assert all(w["severity"] == "warning" for w in result["warnings"])
    assert [c["part_id"] for c in result["capacitors"]] == ["c5"]
    assert result["capacitors"][0]["capacitance_nf"] == 1000
    assert result["diodes"] == []
    assert result["buzzers"] == []
    codes = [w["code"] for w in result["warnings"]]
    assert codes.count("invalid_part") >= 12
    assert "unknown_part" in codes
    unknown = next(w for w in result["warnings"] if w["code"] == "unknown_part")
    for word in ("resistor", "capacitor", "electrolytic capacitor", "diode", "buzzer", "LED", "pushbutton"):
        assert word in unknown["suggestion"]
    json.dumps(result)

    # PCB, exports and fabrication survive malformed new parts.
    spec = build_board_spec(project)
    assert [part["id"] for part in spec["parts"]] == ["c5"]
    bom_csv(spec)
    placement_csv(spec)
    netlist = fabrication.build_netlist(project)
    assert [component["id"] for component in netlist["components"]] == ["c5"]
    rows = fabrication.build_bom_rows(project)
    assert [row["Reference"] for row in rows] == ["uno-1", "C5"]
    assert rows[1]["Kind"] == "Capacitor"
    assert rows[1]["Value"] == "1 µF"
    assert fabrication.render_bom_csv(project).startswith("Reference,Kind,Value,Notes\n")
    fabrication.render_build_sheet(project)


# ---------------------------------------------------------------------------
# PCB spec, footprints, carriers, TSX


def test_new_part_footprints_sizes_and_pads() -> None:
    assert DESIGN_COURTYARD_MM == PART_COURTYARD_MM
    assert PART_COURTYARD_MM["capacitor"] == (3.2, 1.7)
    assert PART_COURTYARD_MM["electrolytic"] == (3.3, 3.3)
    assert PART_COURTYARD_MM["diode"] == (6.0, 1.6)
    assert PART_COURTYARD_MM["buzzer"] == (6.2, 6.2)
    assert PART_PAD_OFFSETS_MM["capacitor"]["b"][0] - PART_PAD_OFFSETS_MM["capacitor"]["a"][0] == pytest.approx(5.08)
    assert PART_PAD_OFFSETS_MM["electrolytic"]["minus"][0] - PART_PAD_OFFSETS_MM["electrolytic"]["plus"][0] == pytest.approx(2.5)
    assert PART_PAD_OFFSETS_MM["buzzer"]["minus"][0] - PART_PAD_OFFSETS_MM["buzzer"]["plus"][0] == pytest.approx(7.62)
    assert DIODE_PAD_OFFSETS_MM["1N4007"]["cathode"][0] - DIODE_PAD_OFFSETS_MM["1N4007"]["anode"][0] == pytest.approx(10.16)
    assert DIODE_PAD_OFFSETS_MM["1N4148"]["cathode"][0] - DIODE_PAD_OFFSETS_MM["1N4148"]["anode"][0] == pytest.approx(7.62)

    spec = build_board_spec(_uno_all_parts(power=False))
    by_ref = {part["ref"]: part for part in spec["parts"]}
    assert set(by_ref) == {"C1", "C2", "D1", "LS1"}
    expected = {
        "C1": ("capacitor", "100 nF", "radial_p5.08mm_id0.7mm_od1.4mm"),
        "C2": ("electrolytic", "10 µF 25 V", "radial_p2.5mm_id0.8mm_od1.6mm_electrolytic"),
        "D1": ("diode", "1N4007", "axial_p10.16mm_id0.9mm_od1.4mm"),
        "LS1": ("buzzer", "5 V", "radial_p7.62mm_id0.9mm_od1.8mm_electrolytic"),
    }
    for ref, (kind, value, footprint) in expected.items():
        part = by_ref[ref]
        assert (part["kind"], part["value"], part["footprint"]) == (kind, value, footprint)
        assert part["height_mm"] > 0
        assert abs(part["x_mm"]) < spec["width_mm"] / 2
        assert abs(part["y_mm"]) < spec["height_mm"] / 2
        assert "pads" in part
    assert by_ref["C1"]["pcb_pins"] == {"a": "a", "b": "b"}
    assert by_ref["C2"]["pads"]["minus"]["x_mm"] - by_ref["C2"]["pads"]["plus"]["x_mm"] == pytest.approx(2.5)
    assert by_ref["LS1"]["pcb_pins"] == {"plus": "plus", "minus": "minus"}
    assert len({(part["x_mm"], part["y_mm"]) for part in spec["parts"]}) == 4

    # 1N4148 uses the shorter axial footprint and pad pitch.
    parts = [
        _part("diode", "d1", "D1", {"anode": "e26", "cathode": "e30"}, model="1N4148")
    ]
    diode_spec = build_board_spec(_project(parts, [], power=False))
    diode = diode_spec["parts"][0]
    assert diode["value"] == "1N4148"
    assert diode["footprint"] == "axial_p7.62mm_id0.7mm_od1.4mm"
    assert diode["pads"]["cathode"]["x_mm"] - diode["pads"]["anode"]["x_mm"] == pytest.approx(7.62)


def test_carrier_new_part_pads_and_checks() -> None:
    project = _carrier_all_parts()
    spec = build_board_spec(project)
    assert spec["template"] == "esp32-carrier"
    assert spec["checks"] == []
    by_ref = {part["ref"]: part for part in spec["parts"]}
    assert set(by_ref) == {"C1", "C2", "D1", "LS1"}
    assert by_ref["C1"]["pads"]["b"]["x_mm"] - by_ref["C1"]["pads"]["a"]["x_mm"] == pytest.approx(5.08)
    assert by_ref["C2"]["pads"]["minus"]["x_mm"] - by_ref["C2"]["pads"]["plus"]["x_mm"] == pytest.approx(2.5)
    assert by_ref["D1"]["pads"]["cathode"]["x_mm"] - by_ref["D1"]["pads"]["anode"]["x_mm"] == pytest.approx(10.16)
    assert by_ref["LS1"]["pads"]["minus"]["x_mm"] - by_ref["LS1"]["pads"]["plus"]["x_mm"] == pytest.approx(7.62)
    design = spec["design"]
    assert set(design["parts"]) == {"c1", "c2", "d1", "ls1"}
    assert json.loads(json.dumps(spec)) == spec

    default = default_design(
        module_width=51.45,
        module_height=28.33,
        parts_meta=[
            {"id": "c1", "kind": "capacitor"},
            {"id": "c2", "kind": "electrolytic"},
            {"id": "d1", "kind": "diode"},
            {"id": "ls1", "kind": "buzzer"},
        ],
    )
    assert set(default["parts"]) == {"c1", "c2", "d1", "ls1"}

    # pcb_checks uses the new courtyard sizes for outside and overlap checks.
    check_spec = {
        "width_mm": 64.0,
        "height_mm": 51.0,
        "thickness_mm": 1.6,
        "corner_radius_mm": 3.0,
        "mounting_holes": [],
        "module": {"width_mm": 8.0, "height_mm": 8.0, "x_mm": 20.0, "y_mm": 18.0, "rotation_deg": 0},
        "headers": [],
        "parts": [
            {
                "id": "ls1",
                "ref": "LS1",
                "kind": "buzzer",
                "x_mm": 29.0,
                "y_mm": 0.0,
                "rotation_deg": 0,
            }
        ],
    }
    assert [issue["code"] for issue in check_carrier(check_spec)] == ["part_outside_board"]

    overlap_spec = copy.deepcopy(check_spec)
    overlap_spec["parts"] = [
        {"id": "c1", "ref": "C1", "kind": "capacitor", "x_mm": -10.0, "y_mm": -10.0, "rotation_deg": 0},
        {"id": "ls1", "ref": "LS1", "kind": "buzzer", "x_mm": -10.0, "y_mm": -10.0, "rotation_deg": 0},
    ]
    codes = [issue["code"] for issue in check_carrier(overlap_spec)]
    assert "part_overlap" in codes


def test_bom_and_placement_rows_for_new_parts() -> None:
    spec = build_board_spec(_uno_all_parts(power=False))
    bom_lines = bom_csv(spec).splitlines()
    assert bom_lines[0] == "Ref,Value,Footprint,Quantity,Note"
    assert "C1,100 nF,radial_p5.08mm_id0.7mm_od1.4mm,1,through-hole" in bom_lines
    assert "C2,10 µF 25 V,radial_p2.5mm_id0.8mm_od1.6mm_electrolytic,1,through-hole" in bom_lines
    assert "D1,1N4007,axial_p10.16mm_id0.9mm_od1.4mm,1,through-hole" in bom_lines
    assert "LS1,5 V,radial_p7.62mm_id0.9mm_od1.8mm_electrolytic,1,through-hole" in bom_lines

    placement_lines = placement_csv(spec).splitlines()
    assert placement_lines[0] == "Ref,Value,Package,PosX,PosY,Rot,Side"
    by_ref = {part["ref"]: part for part in spec["parts"]}
    for ref, value in (
        ("C1", "100 nF"),
        ("C2", "10 µF 25 V"),
        ("D1", "1N4007"),
        ("LS1", "5 V"),
    ):
        part = by_ref[ref]
        expected = (
            f"{ref},{value},{part['footprint']},"
            f"{part['x_mm'] + spec['width_mm'] / 2:.3f},"
            f"{part['y_mm'] + spec['height_mm'] / 2:.3f},0,top"
        )
        assert expected in placement_lines

    carrier_spec = build_board_spec(_carrier_all_parts())
    carrier_bom = bom_csv(carrier_spec).splitlines()
    assert "C1,100 nF,radial_p5.08mm_id0.7mm_od1.4mm,1,through-hole" in carrier_bom
    assert "LS1,5 V,radial_p7.62mm_id0.9mm_od1.8mm_electrolytic,1,through-hole" in carrier_bom
    carrier_placement = placement_csv(carrier_spec).splitlines()
    assert any(line.startswith("D1,1N4007,axial_p10.16mm_id0.9mm_od1.4mm,") for line in carrier_placement)


def test_fabrication_netlist_bom_and_build_sheet_for_new_parts() -> None:
    project = _uno_all_parts(power=False)
    netlist = fabrication.build_netlist(project)
    components = {component["ref"]: component for component in netlist["components"]}
    assert list(components) == ["C1", "C2", "D1", "LS1"]
    assert components["C1"]["kind"] == "capacitor"
    assert components["C1"]["capacitance_nf"] == 100
    assert components["C2"]["kind"] == "electrolytic"
    assert components["C2"]["capacitance_uf"] == 10
    assert components["C2"]["voltage"] == 25
    assert components["D1"]["kind"] == "diode"
    assert components["D1"]["model"] == "1N4007"
    assert components["LS1"]["kind"] == "buzzer"
    assert components["LS1"]["rated_v"] == 5
    assert set(components["C2"]["pins"]) == {"plus", "minus"}
    assert set(components["D1"]["pins"]) == {"anode", "cathode"}

    rows = {row["Reference"]: row for row in fabrication.build_bom_rows(project)}
    assert rows["C1"] == {
        "Reference": "C1",
        "Kind": "Capacitor",
        "Value": "100 nF",
        "Notes": "part c1; e18 to e20",
    }
    assert rows["C2"]["Kind"] == "Electrolytic capacitor"
    assert rows["C2"]["Value"] == "10 µF 25 V"
    assert rows["C2"]["Notes"] == "part c2; plus e22, minus e24"
    assert rows["D1"]["Kind"] == "Diode"
    assert rows["D1"]["Value"] == "1N4007"
    assert rows["D1"]["Notes"] == "part d1; anode e26, cathode e30"
    assert rows["LS1"]["Kind"] == "Buzzer"
    assert rows["LS1"]["Value"] == "5 V"
    assert rows["LS1"]["Notes"] == "part ls1; plus e32, minus e35"

    sheet = fabrication.render_build_sheet(project)
    assert "| C1 | Capacitor | 100 nF |" in sheet
    assert "| C2 | Electrolytic capacitor | 10 µF 25 V |" in sheet
    assert "| D1 | Diode | 1N4007 |" in sheet
    assert "| LS1 | Buzzer | 5 V |" in sheet


def test_tsx_contains_new_part_components_and_selectors() -> None:
    tsx = generate_tsx(_uno_all_parts(power=False))
    assert (
        '<chip name="C1" pinLabels={{"pin1": "a", "pin2": "b"}} '
        'footprint="radial_p5.08mm_id0.7mm_od1.4mm"'
    ) in tsx
    assert (
        '<chip name="C2" pinLabels={{"pin1": "plus", "pin2": "minus"}} '
        'footprint="radial_p2.5mm_id0.8mm_od1.6mm_electrolytic"'
    ) in tsx
    assert '<diode name="D1" footprint="axial_p10.16mm_id0.9mm_od1.4mm"' in tsx
    assert (
        '<chip name="LS1" pinLabels={{"pin1": "plus", "pin2": "minus"}} '
        'footprint="radial_p7.62mm_id0.9mm_od1.8mm_electrolytic"'
    ) in tsx
    for selector in (
        ".C1 > .a",
        ".C1 > .b",
        ".C2 > .plus",
        ".C2 > .minus",
        ".D1 > .anode",
        ".D1 > .cathode",
        ".LS1 > .plus",
        ".LS1 > .minus",
    ):
        assert selector in tsx
    assert "Unsupported part" not in tsx.split("export default", 1)[1]

    carrier_tsx = generate_tsx(_carrier_all_parts())
    assert '<diode name="D1" footprint="axial_p10.16mm_id0.9mm_od1.4mm"' in carrier_tsx
    assert 'from=".M2 > .D23" to=".C1 > .a"' in carrier_tsx
    assert 'from=".M2 > .D4" to=".LS1 > .plus"' in carrier_tsx
    assert "Unsupported part" not in carrier_tsx.split("export default", 1)[1]


# ---------------------------------------------------------------------------
# Real tsci exports


def _assert_clean_tsci_exports(project: dict[str, Any]) -> None:
    data = json.loads(export_pcb_with_tsci(project, "json"))
    assert not [item for item in data if item.get("type") == "pcb_missing_footprint_error"]
    assert not [item for item in data if item.get("type") == "pcb_trace_missing_error"]
    names = {
        item.get("name")
        for item in data
        if item.get("type") == "source_component"
    }
    assert {"C1", "C2", "D1", "LS1"} <= names
    assert any(item.get("type") == "pcb_trace" for item in data)

    gerbers = export_pcb_with_tsci(project, "gerbers")
    with zipfile.ZipFile(io.BytesIO(gerbers)) as archive:
        names = set(archive.namelist())
        assert {"F_Cu.gbr", "B_Cu.gbr"} <= names
        assert any(name.endswith(".drl") for name in names)


@pytest.mark.skipif(
    not _real_tsci_available(),
    reason="tscircuit CLI (tsci) is not installed",
)
def test_real_tsci_export_carrier_with_new_parts() -> None:
    _assert_clean_tsci_exports(_carrier_all_parts())


@pytest.mark.skipif(
    not _real_tsci_available(),
    reason="tscircuit CLI (tsci) is not installed",
)
def test_real_tsci_export_uno_shield_with_new_parts() -> None:
    _assert_clean_tsci_exports(_uno_all_parts(power=False))
