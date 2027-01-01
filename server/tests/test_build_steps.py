from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from kassiter_server.build_steps import build_steps, build_steps_markdown
from kassiter_server.circuit import analyze_project
from kassiter_server.config import Settings
from kassiter_server.main import create_app


def _uno_board() -> list[dict[str, Any]]:
    return [{"id": "uno-1", "template": "arduino-uno-r3"}]


def _esp32_project() -> dict[str, Any]:
    return {
        "id": "demo-1a2b",
        "name": "Blink",
        "revision": 3,
        "boards": [{"id": "esp32-v1-1", "template": "esp32-devkit-v1"}],
        "parts": [
            {
                "id": "r1",
                "kind": "resistor",
                "name": "R1",
                "value": 220,
                "pins": {"a": "e18", "b": "e22"},
            }
        ],
        "wires": [
            {
                "id": "w1",
                "from": "esp32-v1-1:D23",
                "to": "e18",
                "color": "red",
            }
        ],
        "bench": {"power": False, "outputs": {}},
    }


def _blink_project() -> dict[str, Any]:
    return {
        "id": "blink-1a2b",
        "name": "Blink",
        "revision": 2,
        "boards": _uno_board(),
        "parts": [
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
        ],
        "wires": [
            {"id": "w1", "from": "uno-1:D13", "to": "e14", "color": "amber"},
            {"id": "w2", "from": "e18", "to": "e20", "color": "amber"},
            {"id": "w3", "from": "e22", "to": "uno-1:GND1", "color": "black"},
        ],
        "bench": {"power": False, "outputs": {"D13": "high"}},
    }


def test_build_steps_contract_example_shape_and_steps() -> None:
    project = _esp32_project()
    result = build_steps(project)
    assert list(result) == [
        "project_id",
        "project_name",
        "revision",
        "board",
        "counts",
        "checks",
        "steps",
        "markdown_filename",
    ]
    assert result["project_id"] == "demo-1a2b"
    assert result["project_name"] == "Blink"
    assert result["revision"] == 3
    assert result["board"] == {
        "template": "esp32-devkit-v1",
        "name": "ESP32 DevKit V1",
        "instance": "esp32-v1-1",
    }
    assert result["counts"] == {"parts": 1, "wires": 1, "steps": 2}
    assert result["markdown_filename"] == "build-steps.md"

    analysis = analyze_project(project)
    assert result["checks"]["status"] == analysis["status"]
    expected_warnings = [
        {
            "code": warning["code"],
            "severity": warning["severity"],
            "title": warning["title"],
            "message": warning["message"],
        }
        for warning in analysis["warnings"]
    ]
    assert result["checks"]["warnings"] == expected_warnings
    for warning in result["checks"]["warnings"]:
        assert set(warning) == {"code", "severity", "title", "message"}

    assert result["steps"][0] == {
        "number": 1,
        "kind": "part",
        "part_id": "r1",
        "ref": "R1",
        "title": "Place R1 (220 \u03a9)",
        "detail": "Breadboard holes e18 and e22.",
        "anchors": ["e18", "e22"],
    }
    assert result["steps"][1] == {
        "number": 2,
        "kind": "wire",
        "wire_id": "w1",
        "color": "red",
        "title": (
            "Wire ESP32 DevKit V1 pin D23 to breadboard hole e18 (red wire)"
        ),
        "detail": "From ESP32 DevKit V1 pin D23 to breadboard hole e18.",
        "from": {
            "anchor": "esp32-v1-1:D23",
            "label": "ESP32 DevKit V1 pin D23",
        },
        "to": {"anchor": "e18", "label": "breadboard hole e18"},
    }


def test_all_part_kinds_format_titles() -> None:
    parts = [
        {
            "id": "r1",
            "kind": "resistor",
            "name": "R1",
            "value": 220,
            "pins": {"a": "e18", "b": "e22"},
        },
        {
            "id": "r2",
            "kind": "resistor",
            "name": "R2",
            "value": 1000,
            "pins": {"a": "e24", "b": "e26"},
        },
        {
            "id": "d1",
            "kind": "led",
            "name": "D1",
            "color": "red",
            "pins": {"anode": "e28", "cathode": "e30"},
        },
        {
            "id": "sw1",
            "kind": "button",
            "name": "SW1",
            "pins": {"a": "e32", "b": "e34"},
        },
        {
            "id": "c1",
            "kind": "capacitor",
            "name": "C1",
            "capacitance_nf": 100,
            "pins": {"a": "e36", "b": "e38"},
        },
        {
            "id": "c3",
            "kind": "capacitor",
            "name": "C3",
            "capacitance_nf": 2200,
            "pins": {"a": "e40", "b": "e42"},
        },
        {
            "id": "c2",
            "kind": "electrolytic",
            "name": "C2",
            "capacitance_uf": 10,
            "voltage": 25,
            "pins": {"plus": "e44", "minus": "e46"},
        },
        {
            "id": "d2",
            "kind": "diode",
            "name": "D2",
            "model": "1N4148",
            "pins": {"anode": "e48", "cathode": "e50"},
        },
        {
            "id": "d3",
            "kind": "diode",
            "name": "D3",
            "model": "1N4007",
            "pins": {"anode": "e1", "cathode": "e3"},
        },
        {
            "id": "ls1",
            "kind": "buzzer",
            "name": "LS1",
            "rated_v": 5,
            "pins": {"plus": "e5", "minus": "e7"},
        },
        {
            "id": "ls2",
            "kind": "buzzer",
            "name": "LS2",
            "rated_v": 3.3,
            "pins": {"plus": "e9", "minus": "e11"},
        },
        {
            "id": "ls3",
            "kind": "buzzer",
            "name": "LS3",
            "rated_v": 12,
            "pins": {"plus": "e13", "minus": "e15"},
        },
    ]
    project = {
        "id": "kinds-1",
        "name": "Kinds",
        "revision": 1,
        "boards": _uno_board(),
        "parts": parts,
        "wires": [],
    }
    result = build_steps(project)
    assert [step["title"] for step in result["steps"]] == [
        "Place R1 (220 \u03a9)",
        "Place R2 (1 k\u03a9)",
        "Place D1 (red LED)",
        "Place SW1 (pushbutton)",
        "Place C1 (100 nF capacitor)",
        "Place C3 (2.2 \u00b5F capacitor)",
        "Place C2 (10 \u00b5F 25 V electrolytic capacitor)",
        "Place D2 (1N4148 diode)",
        "Place D3 (1N4007 diode)",
        "Place LS1 (5 V buzzer)",
        "Place LS2 (3.3 V buzzer)",
        "Place LS3 (12 V buzzer)",
    ]
    assert result["counts"] == {"parts": 12, "wires": 0, "steps": 12}
    for step in result["steps"]:
        assert step["detail"].startswith("Breadboard holes ")
        assert step["detail"].endswith(".")
    assert [step["number"] for step in result["steps"]] == list(range(1, 13))


def test_malformed_and_unknown_parts_are_skipped() -> None:
    parts: list[Any] = [
        "not a part",
        {"id": "Bad_ID", "kind": "resistor", "value": 220, "pins": {"a": "e1", "b": "e2"}},
        {
            "id": "r1",
            "kind": "resistor",
            "name": "R1",
            "value": 220,
            "pins": {"a": "e18", "b": "e22"},
        },
        {
            "id": "r1",
            "kind": "resistor",
            "name": "R1 dup",
            "value": 100,
            "pins": {"a": "e24", "b": "e26"},
        },
        {
            "id": "g1",
            "kind": "gizmo",
            "name": "G1",
            "pins": {"a": "e28", "b": "e30"},
        },
        {
            "id": "r2",
            "kind": "resistor",
            "name": "R2",
            "value": 0,
            "pins": {"a": "e32", "b": "e34"},
        },
        {
            "id": "r3",
            "kind": "resistor",
            "name": "R3",
            "value": True,
            "pins": {"a": "e36", "b": "e38"},
        },
        {
            "id": "d1",
            "kind": "led",
            "name": "D1",
            "color": "mauve",
            "pins": {"anode": "e40", "cathode": "e42"},
        },
        {
            "id": "sw1",
            "kind": "button",
            "name": "SW1",
            "pressed": "yes",
            "pins": {"a": "e44", "b": "e46"},
        },
        {
            "id": "c1",
            "kind": "capacitor",
            "name": "C1",
            "capacitance_nf": 0.05,
            "pins": {"a": "e48", "b": "e50"},
        },
        {
            "id": "c2",
            "kind": "capcitor",
            "name": "C2",
            "capacitance_nf": 100,
            "pins": {"a": "e1", "b": "e3"},
        },
        {
            "id": "c3",
            "kind": "electrolytic",
            "name": "C3",
            "capacitance_uf": 10,
            "voltage": 200,
            "pins": {"plus": "e5", "minus": "e7"},
        },
        {
            "id": "d2",
            "kind": "diode",
            "name": "D2",
            "model": "1N914",
            "pins": {"anode": "e9", "cathode": "e11"},
        },
        {
            "id": "ls1",
            "kind": "buzzer",
            "name": "LS1",
            "rated_v": 9,
            "pins": {"plus": "e13", "minus": "e15"},
        },
        {
            "id": "ls2",
            "kind": "buzzer",
            "name": "LS2",
            "rated_v": 5,
            "pins": {"plus": "nowhere", "minus": "nowhere"},
        },
        {
            "id": "sw2",
            "kind": "button",
            "name": "SW2",
            "pins": {"a": "e17", "b": "e19"},
        },
    ]
    project = {
        "id": "malformed-1",
        "name": "Malformed",
        "revision": 1,
        "boards": _uno_board(),
        "parts": parts,
        "wires": [],
    }
    result = build_steps(project)
    assert [step["ref"] for step in result["steps"]] == ["R1", "SW2"]
    assert result["counts"] == {"parts": 2, "wires": 0, "steps": 2}
    assert result["steps"][1]["title"] == "Place SW2 (pushbutton)"


def test_part_with_one_valid_anchor_and_mixed_anchor_detail() -> None:
    parts = [
        {
            "id": "r1",
            "kind": "resistor",
            "name": "R1",
            "value": 220,
            "pins": {"a": "e18", "b": "zzz"},
        },
        {
            "id": "r2",
            "kind": "resistor",
            "name": "R2",
            "value": 1000,
            "pins": {"a": "e18", "b": "uno-1:D13"},
        },
        {
            "id": "r3",
            "kind": "resistor",
            "name": "R3",
            "value": 1000,
            "pins": {"a": "e18"},
        },
    ]
    project = {
        "id": "anchors-1",
        "name": "Anchors",
        "revision": 1,
        "boards": _uno_board(),
        "parts": parts,
        "wires": [],
    }
    steps = build_steps(project)["steps"]
    assert steps[0]["detail"] == "Breadboard hole e18."
    assert steps[0]["anchors"] == ["e18"]
    assert steps[1]["detail"] == (
        "Breadboard hole e18 and Arduino Uno R3 pin D13."
    )
    assert steps[1]["anchors"] == ["e18", "uno-1:D13"]
    assert steps[2]["detail"] == "Breadboard hole e18."
    assert steps[2]["anchors"] == ["e18"]


def test_anchor_labels_rails_and_unknown_anchors() -> None:
    project = {
        "id": "rails-1",
        "name": "Rails",
        "revision": 1,
        "boards": _uno_board(),
        "parts": [],
        "wires": [
            {"id": "w1", "from": "TR1", "to": "TB2", "color": "red"},
            {"id": "w2", "from": "BR3", "to": "BN4"},
            {"id": "w3", "from": "uno-1:GND1", "to": "mystery", "color": "chartreuse"},
            "bad wire",
            {"id": "w4", "from": "e1"},
            {"id": "w5", "to": "e2", "color": "red"},
            {"id": "w6", "from": "e3", "to": "e4", "color": ""},
        ],
    }
    result = build_steps(project)
    steps = result["steps"]
    assert result["counts"] == {"parts": 0, "wires": 4, "steps": 4}
    assert [step["number"] for step in steps] == [1, 2, 3, 4]

    assert steps[0]["title"] == (
        "Wire top red rail (+) hole 1 to top blue rail (\u2212) hole 2 (red wire)"
    )
    assert steps[0]["from"] == {
        "anchor": "TR1",
        "label": "top red rail (+) hole 1",
    }
    assert steps[0]["to"] == {
        "anchor": "TB2",
        "label": "top blue rail (\u2212) hole 2",
    }

    assert steps[1]["title"] == (
        "Wire bottom red rail (+) hole 3 to bottom blue rail (\u2212) hole 4 (wire)"
    )
    assert steps[1]["color"] == "wire"
    assert steps[1]["detail"] == (
        "From bottom red rail (+) hole 3 to bottom blue rail (\u2212) hole 4."
    )

    assert steps[2]["from"] == {
        "anchor": "uno-1:GND1",
        "label": "Arduino Uno R3 pin GND1",
    }
    assert steps[2]["to"] == {"anchor": "mystery", "label": "mystery"}
    assert steps[2]["title"] == (
        "Wire Arduino Uno R3 pin GND1 to mystery (chartreuse wire)"
    )
    assert steps[2]["color"] == "chartreuse"

    assert steps[3]["color"] == "wire"
    assert steps[3]["title"] == (
        "Wire breadboard hole e3 to breadboard hole e4 (wire)"
    )


def test_checks_block_uses_solver_and_does_not_mutate() -> None:
    project = _blink_project()
    project["wires"] = project["wires"] + [
        {"id": "w4", "from": "uno-1:5V", "to": "uno-1:GND1", "color": "red"}
    ]
    before = copy.deepcopy(project)
    result = build_steps(project)
    assert project == before
    assert result["checks"]["status"] == "error"
    short = [
        warning
        for warning in result["checks"]["warnings"]
        if warning["code"] == "short_5v_gnd"
    ]
    assert short == [
        {
            "code": "short_5v_gnd",
            "severity": "error",
            "title": "5V shorted to ground",
            "message": "The 5V pin is shorted to ground.",
        }
    ]


def test_board_fallback_and_empty_project() -> None:
    empty = build_steps({})
    assert empty == {
        "project_id": None,
        "project_name": None,
        "revision": None,
        "board": {"template": None, "name": None, "instance": None},
        "counts": {"parts": 0, "wires": 0, "steps": 0},
        "checks": {"status": "off", "warnings": []},
        "steps": [],
        "markdown_filename": "build-steps.md",
    }
    markdown = build_steps_markdown({})
    assert markdown.startswith("# Build steps: Untitled project\n")
    assert "Board: none" in markdown
    assert "No steps." in markdown
    assert markdown.endswith("\n")

    unknown = build_steps(
        {
            "id": "x",
            "name": "X",
            "revision": 1,
            "boards": [
                "not a board",
                {"id": "x-1", "template": "mystery-board"},
                {"id": "uno-1", "template": "arduino-uno-r3"},
            ],
        }
    )
    assert unknown["board"] == {
        "template": "mystery-board",
        "name": "mystery-board",
        "instance": "x-1",
    }

    no_template = build_steps(
        {"boards": [{"id": "y-1"}], "parts": [], "wires": []}
    )
    assert no_template["board"] == {
        "template": None,
        "name": "y-1",
        "instance": "y-1",
    }


def test_markdown_content_and_determinism() -> None:
    project = _blink_project()
    markdown = build_steps_markdown(project)
    assert markdown == build_steps_markdown(project)
    assert markdown.startswith("# Build steps: Blink\n")
    assert "Project: Blink (blink-1a2b)" in markdown
    assert "Revision: 2" in markdown
    assert "Board: Arduino Uno R3, arduino-uno-r3, instance uno-1" in markdown
    assert "Counts: 2 parts, 3 wires, 5 steps" in markdown
    assert "Status: off" in markdown
    assert "No check problems." in markdown
    assert "- [ ] 1. Place R1 (220 \u03a9)" in markdown
    assert "  Breadboard holes e14 and e18." in markdown
    assert "- [ ] 2. Place D1 (red LED)" in markdown
    assert "- [ ] 3. Wire Arduino Uno R3 pin D13 to breadboard hole e14 (amber wire)" in markdown
    assert "  From Arduino Uno R3 pin D13 to breadboard hole e14." in markdown
    assert "Turn the bench power off while you build." in markdown
    assert "Kassiter did not run electrical sign-off." in markdown
    assert "\u2014" not in markdown
    assert markdown.endswith("\n")
    assert not markdown.endswith("\n\n")

    broken = copy.deepcopy(project)
    broken["wires"].append(
        {"id": "w4", "from": "uno-1:5V", "to": "uno-1:GND1", "color": "red"}
    )
    broken_md = build_steps_markdown(broken)
    assert "Status: error" in broken_md
    assert "- [error] short_5v_gnd (5V shorted to ground): The 5V pin is shorted to ground." in broken_md
    assert "No check problems." not in broken_md


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    settings = Settings(
        data_dir=tmp_path / "data", web_dist=tmp_path / "missing-web"
    )
    return TestClient(create_app(settings))


def _save_project(client: TestClient) -> dict[str, Any]:
    created = client.post("/api/projects", json={"name": "Build API"})
    assert created.status_code == 201, created.text
    project = created.json()
    changed = copy.deepcopy(project)
    changed["parts"] = _blink_project()["parts"]
    changed["wires"] = _blink_project()["wires"]
    changed["bench"] = {"power": False, "outputs": {"D13": "high"}}
    saved = client.put(
        f"/api/projects/{project['id']}",
        json={"project": changed, "expected_revision": project["revision"]},
    )
    assert saved.status_code == 200, saved.text
    return saved.json()


def test_build_steps_routes(client: TestClient) -> None:
    project = _save_project(client)
    project_id = project["id"]

    response = client.get(f"/api/projects/{project_id}/build-steps")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == build_steps(project)

    markdown_response = client.get(
        f"/api/projects/{project_id}/export/build-steps.md"
    )
    assert markdown_response.status_code == 200, markdown_response.text
    assert (
        markdown_response.headers["content-type"]
        == "text/markdown; charset=utf-8"
    )
    assert (
        markdown_response.headers["content-disposition"]
        == 'attachment; filename="build-steps.md"'
    )
    assert markdown_response.text == build_steps_markdown(project)
    assert markdown_response.text.endswith("\n")


def test_build_steps_routes_missing_and_odd_ids(client: TestClient) -> None:
    urls = [
        "/api/projects/missing-id/build-steps",
        "/api/projects/..%2F..%2Fetc%2Fpasswd/build-steps",
        "/api/projects/Bad_ID/build-steps",
        "/api/projects/missing-id/export/build-steps.md",
        "/api/projects/..%5Csecret/export/build-steps.md",
        "/api/projects/Bad_ID/export/build-steps.md",
    ]
    for url in urls:
        response = client.get(url)
        assert response.status_code == 404, (url, response.text)
        body = response.json()
        assert body["error"] == "not_found"
        assert isinstance(body["message"], str) and body["message"]
        assert "Traceback" not in body["message"]
