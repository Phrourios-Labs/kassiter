from __future__ import annotations

import copy
import json
from typing import Any

from kassiter_server.pcb_checks import check_carrier


def _good_spec() -> dict[str, Any]:
    return {
        "width_mm": 64.0,
        "height_mm": 51.0,
        "thickness_mm": 1.6,
        "corner_radius_mm": 3.0,
        "mounting_holes": [
            {"id": "H1", "x_mm": -28.5, "y_mm": 22.0, "diameter_mm": 3.2},
            {"id": "H2", "x_mm": 28.5, "y_mm": 22.0, "diameter_mm": 3.2},
            {"id": "H3", "x_mm": -28.5, "y_mm": -22.0, "diameter_mm": 3.2},
            {"id": "H4", "x_mm": 28.5, "y_mm": -22.0, "diameter_mm": 3.2},
        ],
        "module": {
            "name": "ESP32 DevKit V1",
            "width_mm": 51.45,
            "height_mm": 28.33,
            "x_mm": 0.0,
            "y_mm": 8.335,
            "rotation_deg": 0,
        },
        "headers": [
            {
                "id": "M1",
                "pin_count": 15,
                "x_mm": 0.0,
                "y_mm": 21.035,
                "rotation_deg": 180,
            },
            {
                "id": "M2",
                "pin_count": 15,
                "x_mm": 0.0,
                "y_mm": -4.365,
                "rotation_deg": 180,
            },
        ],
        "parts": [
            {
                "id": "p1",
                "ref": "R1",
                "kind": "resistor",
                "x_mm": -20.0,
                "y_mm": -12.0,
                "rotation_deg": 0,
            },
            {
                "id": "p2",
                "ref": "D1",
                "kind": "led",
                "x_mm": -10.0,
                "y_mm": -12.0,
                "rotation_deg": 0,
            },
            {
                "id": "p3",
                "ref": "SW1",
                "kind": "button",
                "x_mm": 0.0,
                "y_mm": -12.0,
                "rotation_deg": 0,
            },
        ],
    }


def _codes(spec: dict[str, Any]) -> list[str]:
    return [issue["code"] for issue in check_carrier(spec)]


def test_good_board_returns_empty_list_and_is_deterministic() -> None:
    spec = _good_spec()
    assert check_carrier(spec) == []
    assert check_carrier(spec) == check_carrier(copy.deepcopy(spec))


def test_part_outside_board() -> None:
    spec = _good_spec()
    spec["parts"][0]["x_mm"] = 30.0
    issues = check_carrier(spec)
    assert issues == [
        {
            "code": "part_outside_board",
            "severity": "error",
            "message": "R1 extends past the board edge.",
            "part_id": "p1",
        }
    ]


def test_part_rotation_swaps_courtyard_extents() -> None:
    spec = _good_spec()
    resistor = spec["parts"][0]
    resistor["x_mm"] = 29.0
    resistor["y_mm"] = -12.0
    resistor["rotation_deg"] = 0
    assert _codes(spec) == ["part_outside_board"]

    resistor["rotation_deg"] = 90
    assert check_carrier(spec) == []
    resistor["rotation_deg"] = 270
    assert check_carrier(spec) == []


def test_module_outside_board_and_module_rotation() -> None:
    spec = _good_spec()
    spec["module"]["y_mm"] = 15.0
    issues = check_carrier(spec)
    assert [issue["code"] for issue in issues] == ["module_outside_board"]
    assert issues[0]["severity"] == "error"
    assert issues[0]["message"] == "The ESP32 module extends past the board edge."
    assert "part_id" not in issues[0]

    rotated = _good_spec()
    rotated["parts"] = []
    rotated["module"]["y_mm"] = 0.0
    rotated["module"]["rotation_deg"] = 90
    assert _codes(rotated) == ["module_outside_board"]


def test_hole_outside_board() -> None:
    spec = _good_spec()
    spec["mounting_holes"][0]["x_mm"] = -30.5
    issues = check_carrier(spec)
    assert issues == [
        {
            "code": "hole_outside_board",
            "severity": "error",
            "message": "H1 is too close to the board edge.",
        }
    ]


def test_hole_overlap() -> None:
    spec = _good_spec()
    spec["mounting_holes"][3]["x_mm"] = -26.5
    issues = check_carrier(spec)
    assert issues == [
        {
            "code": "hole_overlap",
            "severity": "error",
            "message": "H3 and H4 overlap.",
        }
    ]


def test_part_overlap_and_gap_boundary() -> None:
    spec = _good_spec()
    spec["parts"][1]["x_mm"] = -18.0
    issues = check_carrier(spec)
    assert [issue["code"] for issue in issues] == ["part_overlap"]
    assert issues[0]["part_id"] == "p1"
    assert issues[0]["message"] == "R1 and D1 overlap."

    boundary = _good_spec()
    boundary["parts"][1]["x_mm"] = -13.3
    assert check_carrier(boundary) == []
    too_close = _good_spec()
    too_close["parts"][1]["x_mm"] = -13.4
    assert _codes(too_close) == ["part_overlap"]


def test_part_under_module_is_a_warning() -> None:
    spec = _good_spec()
    spec["parts"][1]["x_mm"] = 0.0
    spec["parts"][1]["y_mm"] = 0.0
    issues = check_carrier(spec)
    assert issues == [
        {
            "code": "part_under_module",
            "severity": "warning",
            "message": "D1 sits under the ESP32 module.",
            "part_id": "p2",
        }
    ]


def test_part_over_hole_and_clearance_boundary() -> None:
    spec = _good_spec()
    spec["parts"][0]["x_mm"] = -24.0
    spec["parts"][0]["y_mm"] = -22.0
    issues = check_carrier(spec)
    assert issues == [
        {
            "code": "part_over_hole",
            "severity": "error",
            "message": "R1 is too close to H3.",
            "part_id": "p1",
        }
    ]

    clear = _good_spec()
    clear["parts"][0]["x_mm"] = -22.8
    clear["parts"][0]["y_mm"] = -22.0
    assert check_carrier(clear) == []
    close = _good_spec()
    close["parts"][0]["x_mm"] = -22.9
    close["parts"][0]["y_mm"] = -22.0
    assert _codes(close) == ["part_over_hole"]


def test_hole_under_module() -> None:
    spec = _good_spec()
    spec["mounting_holes"].append(
        {"id": "H5", "x_mm": 0.0, "y_mm": 8.0, "diameter_mm": 3.2}
    )
    issues = check_carrier(spec)
    assert issues == [
        {
            "code": "hole_under_module",
            "severity": "error",
            "message": "H5 sits under the module.",
        }
    ]


def test_board_size_errors() -> None:
    spec = _good_spec()
    spec["width_mm"] = 10.0
    spec["height_mm"] = 400.0
    spec["thickness_mm"] = 0.2
    spec["corner_radius_mm"] = 9.0
    issues = check_carrier(spec)
    size_issues = [issue for issue in issues if issue["code"] == "board_size"]
    assert issues[:4] == size_issues
    assert all(issue["severity"] == "error" for issue in size_issues)
    assert "part_id" not in size_issues[0]
    messages = [issue["message"] for issue in size_issues]
    assert messages == [
        "Board width 10 mm is outside 15 to 300 mm.",
        "Board height 400 mm is outside 15 to 300 mm.",
        "Board thickness 0.2 mm is outside 0.4 to 3.2 mm.",
        "Board corner radius 9 mm is outside 0 to 5 mm.",
    ]
    assert set(_codes(spec)) > {"board_size"}


def test_board_size_boundaries_accepted() -> None:
    smallest = {
        "width_mm": 15.0,
        "height_mm": 15.0,
        "thickness_mm": 0.4,
        "corner_radius_mm": 7.5,
        "mounting_holes": [],
        "module": {},
        "headers": [],
        "parts": [],
    }
    assert check_carrier(smallest) == []
    largest = {
        "width_mm": 300.0,
        "height_mm": 300.0,
        "thickness_mm": 3.2,
        "corner_radius_mm": 150.0,
        "mounting_holes": [],
        "module": {},
        "headers": [],
        "parts": [],
    }
    assert check_carrier(largest) == []


def test_issue_ordering_and_shape() -> None:
    spec = _good_spec()
    spec["module"]["y_mm"] = 15.0
    spec["mounting_holes"][0]["x_mm"] = -31.5
    spec["mounting_holes"][3]["x_mm"] = -26.5
    spec["mounting_holes"].append(
        {"id": "H5", "x_mm": 0.0, "y_mm": 8.0, "diameter_mm": 3.2}
    )
    spec["parts"][0]["x_mm"] = 30.0
    spec["parts"][1]["x_mm"] = -18.0
    spec["parts"][2]["x_mm"] = -17.0
    spec["parts"].append(
        {
            "id": "p4",
            "ref": "R2",
            "kind": "resistor",
            "x_mm": -24.0,
            "y_mm": -22.0,
            "rotation_deg": 0,
        }
    )
    spec["parts"].append(
        {
            "id": "p6",
            "ref": "D2",
            "kind": "led",
            "x_mm": 0.0,
            "y_mm": 20.0,
            "rotation_deg": 0,
        }
    )
    issues = check_carrier(spec)
    assert [issue["code"] for issue in issues] == [
        "module_outside_board",
        "hole_outside_board",
        "hole_overlap",
        "part_outside_board",
        "part_overlap",
        "part_over_hole",
        "part_over_hole",
        "hole_under_module",
        "part_under_module",
    ]
    assert [issue["severity"] for issue in issues] == [
        "error",
        "error",
        "error",
        "error",
        "error",
        "error",
        "error",
        "error",
        "warning",
    ]
    for issue in issues:
        assert set(issue) <= {"code", "severity", "message", "part_id", "net_id"}
        assert isinstance(issue["code"], str)
        assert isinstance(issue["message"], str)
    json.dumps(issues)
    overlap = next(issue for issue in issues if issue["code"] == "part_overlap")
    assert overlap["part_id"] == "p2"
    assert overlap["message"] == "D1 and SW1 overlap."
    outside = next(issue for issue in issues if issue["code"] == "part_outside_board")
    assert outside["part_id"] == "p1"
    hole_issues = [
        issue
        for issue in issues
        if issue["code"]
        in {"hole_outside_board", "hole_overlap", "hole_under_module"}
    ]
    assert all("part_id" not in issue for issue in hole_issues)
