from __future__ import annotations

import copy
import json
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from kassiter_server.api_instruments import MAX_MEASURE_BODY_BYTES, router
from kassiter_server.instruments import (
    POWERED_REFUSAL,
    MeasureError,
    format_resistance,
    measure,
)


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def make_project(
    parts: list[dict[str, Any]] | None = None,
    wires: list[dict[str, Any]] | None = None,
    power: bool = False,
    outputs: dict[str, str] | None = None,
    lesson: str | None = None,
) -> dict[str, Any]:
    if outputs is None:
        outputs = {"D13": "high"}
    return {
        "version": 1,
        "id": "meter-test",
        "name": "Meter Test",
        "mode": "lab" if not lesson else "learn",
        "lesson": lesson,
        "created_at": "2026-12-28T22:00:00Z",
        "updated_at": "2026-12-28T22:00:00Z",
        "revision": 1,
        "boards": [
            {
                "id": "uno-1",
                "template": "arduino-uno-r3",
                "position": [-8.4, 0, -4.6],
                "rotation": [0, 0.28, 0],
            }
        ],
        "parts": copy.deepcopy(parts or []),
        "wires": copy.deepcopy(wires or []),
        "bench": {"power": power, "outputs": copy.deepcopy(outputs)},
        "attachments": [],
        "notes": [],
    }


def blink_parts() -> list[dict[str, Any]]:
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


def blink_wires() -> list[dict[str, Any]]:
    return [
        {"id": "w1", "from": "uno-1:D13", "to": "e14", "color": "amber"},
        {"id": "w2", "from": "e18", "to": "e20", "color": "amber"},
        {"id": "w3", "from": "e22", "to": "uno-1:GND1", "color": "black"},
    ]


def blink_project(power: bool = True) -> dict[str, Any]:
    return make_project(
        parts=blink_parts(), wires=blink_wires(), power=power, lesson="blink-uno"
    )


def button_project(pressed: bool) -> dict[str, Any]:
    parts = [
        {
            "id": "sw1",
            "kind": "button",
            "name": "SW1",
            "pins": {"a": "e10", "b": "e12"},
            "pressed": pressed,
        },
        {
            "id": "r1",
            "kind": "resistor",
            "name": "R1",
            "value": 220,
            "pins": {"a": "e12", "b": "e14"},
        },
        {
            "id": "d1",
            "kind": "led",
            "name": "D1",
            "color": "red",
            "pins": {"anode": "e16", "cathode": "e18"},
        },
    ]
    wires = [
        {"id": "w1", "from": "uno-1:5V", "to": "e10", "color": "red"},
        {"id": "w2", "from": "e14", "to": "e16", "color": "amber"},
        {"id": "w3", "from": "e18", "to": "uno-1:GND1", "color": "black"},
    ]
    return make_project(parts=parts, wires=wires, power=True)


def resistor_project(parts: list[dict[str, Any]]) -> dict[str, Any]:
    return make_project(parts=parts, power=False)


def test_voltage_blink_reference() -> None:
    project = blink_project(True)
    result = measure(
        project, "voltage", from_anchor="uno-1:D13", to_anchor="uno-1:GND1"
    )
    assert result["mode"] == "voltage"
    assert result["valid"] is True
    assert result["unit"] == "V"
    assert result["value"] == pytest.approx(4.676, abs=0.002)
    assert result["display"] == "4.676 V"
    assert result["from"] == {
        "anchor": "uno-1:D13",
        "label": "D13",
        "net_id": result["from"]["net_id"],
        "net_label": "D13",
        "kind": "signal",
    }
    assert result["to"]["anchor"] == "uno-1:GND1"
    assert result["to"]["net_label"] == "GND"
    assert result["to"]["kind"] == "ground"
    assert "D13" in result["detail"] and "GND1" in result["detail"]
    json.dumps(result)

    led_drop = measure(project, "voltage", from_anchor="e20", to_anchor="e22")
    assert led_drop["valid"] is True
    assert led_drop["value"] == pytest.approx(1.826, abs=0.002)
    assert led_drop["display"] == "1.826 V"
    assert led_drop["from"]["net_label"] == "R1 pin b / D1 anode"
    assert led_drop["to"]["net_label"] == "GND"

    same_net = measure(project, "voltage", from_anchor="e18", to_anchor="e20")
    assert same_net["valid"] is True
    assert same_net["value"] == 0.0
    assert same_net["display"] == "0 V"


def test_voltage_rails_and_unknown_anchor() -> None:
    project = blink_project(True)
    supply = measure(project, "voltage", from_anchor="uno-1:5V", to_anchor="uno-1:GND1")
    assert supply["valid"] is True
    assert supply["value"] == pytest.approx(5.0, abs=0.01)
    assert supply["display"].endswith(" V")

    rail_project = make_project(
        wires=[{"id": "w1", "from": "TR5", "to": "e1", "color": "red"}],
        power=False,
    )
    rail = measure(
        rail_project, "voltage", from_anchor="TR5", to_anchor="e1"
    )
    assert rail["valid"] is True
    assert rail["value"] == 0.0

    unknown = measure(project, "voltage", from_anchor="e59", to_anchor="e22")
    assert unknown["valid"] is False
    assert unknown["value"] is None
    assert unknown["unit"] == "V"
    assert unknown["display"] == "No reading"
    assert "e59" in unknown["reason"]

    bad_pin = measure(project, "voltage", from_anchor="uno-1:NOPE", to_anchor="e22")
    assert bad_pin["valid"] is False
    assert "uno-1:NOPE" in bad_pin["reason"]


def test_blank_project_measurements() -> None:
    blank = {}
    voltage = measure(blank, "voltage", from_anchor="uno-1:D13", to_anchor="uno-1:GND1")
    assert voltage["valid"] is False
    assert voltage["reason"]

    resistance = measure(blank, "resistance", from_anchor="e1", to_anchor="e2")
    assert resistance["valid"] is False
    assert resistance["reason"]

    supply = measure(blank, "current", part_id="supply")
    assert supply["valid"] is True
    assert supply["value"] == 0.0
    assert supply["display"] == "0 mA"

    no_parts = make_project()
    off_voltage = measure(
        no_parts, "voltage", from_anchor="uno-1:D13", to_anchor="uno-1:GND1"
    )
    assert off_voltage["valid"] is True
    assert off_voltage["value"] == 0.0
    same = measure(
        no_parts, "resistance", from_anchor="uno-1:D13", to_anchor="uno-1:D13"
    )
    assert same["valid"] is True
    assert same["value"] == 0.0
    assert same["display"] == "0 Ω"
    across = measure(
        no_parts, "resistance", from_anchor="uno-1:D13", to_anchor="uno-1:GND1"
    )
    assert across["valid"] is True
    assert across["value"] is None
    assert across["display"] == "O.L."


def test_current_led_resistor_and_supply() -> None:
    project = blink_project(True)
    led = measure(project, "current", part_id="d1")
    assert led["valid"] is True
    assert led["mode"] == "current"
    assert led["unit"] == "mA"
    assert led["value"] == pytest.approx(12.955, abs=0.002)
    assert led["display"] == "12.955 mA"
    assert led["part"] == {"id": "d1", "name": "D1", "kind": "led"}
    assert led["power_mw"] == pytest.approx(23.656, abs=0.05)
    assert "D1" in led["detail"] and "mW" in led["detail"]

    resistor = measure(project, "current", part_id="r1")
    assert resistor["valid"] is True
    assert resistor["value"] == pytest.approx(12.955, abs=0.002)
    assert resistor["part"] == {"id": "r1", "name": "R1", "kind": "resistor"}
    assert resistor["power_mw"] == pytest.approx(36.92, abs=0.05)

    supply = measure(project, "current", part_id="supply")
    assert supply["valid"] is True
    assert supply["value"] == pytest.approx(12.955, abs=0.002)
    assert supply["part"] == {"id": "supply", "name": "Supply", "kind": "supply"}
    assert supply["power_mw"] == pytest.approx(64.775, abs=0.02)
    assert "5 V" in supply["detail"]

    unknown = measure(project, "current", part_id="r9")
    assert unknown["valid"] is False
    assert unknown["value"] is None
    assert "r9" in unknown["reason"]
    json.dumps(unknown)


def test_current_button_open_and_pressed() -> None:
    open_result = measure(button_project(False), "current", part_id="sw1")
    assert open_result["valid"] is True
    assert open_result["value"] == 0.0
    assert open_result["display"] == "0 mA"
    assert open_result["part"]["kind"] == "button"
    assert "open" in open_result["detail"]

    pressed = measure(button_project(True), "current", part_id="sw1")
    assert pressed["valid"] is True
    assert pressed["value"] == pytest.approx(14.408, abs=0.002)
    assert pressed["part"] == {"id": "sw1", "name": "SW1", "kind": "button"}
    assert "closed" in pressed["detail"]


def test_power_mode_part_and_supply() -> None:
    project = blink_project(True)
    led = measure(project, "power", part_id="d1")
    assert led["valid"] is True
    assert led["mode"] == "power"
    assert led["unit"] == "mW"
    assert led["value"] == pytest.approx(23.656, abs=0.05)
    assert led["display"].endswith(" mW")
    assert led["power_mw"] == pytest.approx(led["value"])
    assert "V" in led["detail"] and "mA" in led["detail"]
    assert led["part"]["name"] == "D1"

    resistor = measure(project, "power", part_id="r1")
    assert resistor["value"] == pytest.approx(36.92, abs=0.05)
    assert resistor["part"]["kind"] == "resistor"

    supply = measure(project, "power", part_id="supply")
    assert supply["value"] == pytest.approx(64.775, abs=0.02)
    assert "5 V" in supply["detail"]

    unknown = measure(project, "power", part_id="nope")
    assert unknown["valid"] is False
    assert unknown["unit"] == "mW"


def test_resistance_series_and_parallel() -> None:
    series = resistor_project(
        [
            {
                "id": "r1",
                "kind": "resistor",
                "name": "R1",
                "value": 220,
                "pins": {"a": "e10", "b": "e12"},
            },
            {
                "id": "r2",
                "kind": "resistor",
                "name": "R2",
                "value": 220,
                "pins": {"a": "e12", "b": "e14"},
            },
        ]
    )
    series_result = measure(series, "resistance", from_anchor="e10", to_anchor="e14")
    assert series_result["valid"] is True
    assert series_result["mode"] == "resistance"
    assert series_result["unit"] == "Ω"
    assert series_result["value"] == pytest.approx(440.0)
    assert series_result["display"] == "440 Ω"
    assert "LEDs are treated as open" in series_result["detail"]
    assert series_result["from"]["anchor"] == "e10"
    assert series_result["to"]["anchor"] == "e14"
    json.dumps(series_result)

    parallel = resistor_project(
        [
            {
                "id": "r1",
                "kind": "resistor",
                "name": "R1",
                "value": 220,
                "pins": {"a": "e10", "b": "e12"},
            },
            {
                "id": "r2",
                "kind": "resistor",
                "name": "R2",
                "value": 220,
                "pins": {"a": "e10", "b": "e12"},
            },
        ]
    )
    parallel_result = measure(
        parallel, "resistance", from_anchor="e10", to_anchor="e12"
    )
    assert parallel_result["valid"] is True
    assert parallel_result["value"] == pytest.approx(110.0)
    assert parallel_result["display"] == "110 Ω"


def test_resistance_open_led_path_and_formatting() -> None:
    project = resistor_project(
        [
            {
                "id": "r1",
                "kind": "resistor",
                "name": "R1",
                "value": 220,
                "pins": {"a": "e10", "b": "e12"},
            },
            {
                "id": "d1",
                "kind": "led",
                "name": "D1",
                "color": "red",
                "pins": {"anode": "e12", "cathode": "e14"},
            },
        ]
    )
    resistance = measure(project, "resistance", from_anchor="e10", to_anchor="e14")
    assert resistance["valid"] is True
    assert resistance["value"] is None
    assert resistance["display"] == "O.L."
    assert resistance["unit"] == "Ω"
    assert "D1" in resistance["detail"]
    assert "open" in resistance["detail"].lower()

    continuity = measure(project, "continuity", from_anchor="e10", to_anchor="e14")
    assert continuity["valid"] is True
    assert continuity["value"] is False
    assert continuity["unit"] == "bool"
    assert continuity["display"] == "O.L."
    json.dumps(continuity)

    assert format_resistance(None) == "O.L."
    assert format_resistance(0) == "0 Ω"
    assert format_resistance(2200) == "2.2 kΩ"
    assert format_resistance(2_200_000) == "2.2 MΩ"


def test_continuity_button_pressed_same_anchor_and_same_net() -> None:
    directory = resistor_project(
        [
            {
                "id": "r1",
                "kind": "resistor",
                "name": "R1",
                "value": 220,
                "pins": {"a": "e10", "b": "e12"},
            },
            {
                "id": "sw1",
                "kind": "button",
                "name": "SW1",
                "pins": {"a": "e10", "b": "e14"},
                "pressed": True,
            },
        ]
    )
    pressed = measure(directory, "continuity", from_anchor="e10", to_anchor="e14")
    assert pressed["valid"] is True
    assert pressed["value"] is True
    assert pressed["unit"] == "bool"
    assert pressed["display"] == "0 Ω"

    pressed_ohms = measure(directory, "resistance", from_anchor="e10", to_anchor="e14")
    assert pressed_ohms["valid"] is True
    assert pressed_ohms["value"] == pytest.approx(0.0001, abs=1e-6)

    open_button = resistor_project(
        [
            {
                "id": "sw1",
                "kind": "button",
                "name": "SW1",
                "pins": {"a": "e10", "b": "e12"},
                "pressed": False,
            }
        ]
    )
    open_cont = measure(open_button, "continuity", from_anchor="e10", to_anchor="e12")
    assert open_cont["valid"] is True
    assert open_cont["value"] is False
    assert open_cont["display"] == "O.L."

    same = measure(directory, "resistance", from_anchor="e10", to_anchor="e10")
    assert same["valid"] is True
    assert same["value"] == 0.0
    assert same["display"] == "0 Ω"
    same_cont = measure(directory, "continuity", from_anchor="e10", to_anchor="e10")
    assert same_cont["value"] is True
    assert same_cont["display"] == "0 Ω"


def test_resistance_powered_refusal_and_unknown_anchor() -> None:
    powered = blink_project(True)
    refusal = measure(powered, "resistance", from_anchor="e14", to_anchor="e22")
    assert refusal["valid"] is False
    assert refusal["value"] is None
    assert refusal["reason"] == POWERED_REFUSAL
    assert refusal["unit"] == "Ω"
    assert refusal["display"] == "No reading"

    cont = measure(powered, "continuity", from_anchor="e14", to_anchor="e22")
    assert cont["valid"] is False
    assert cont["reason"] == POWERED_REFUSAL
    assert cont["unit"] == "bool"

    off = blink_project(False)
    unknown = measure(off, "resistance", from_anchor="e59", to_anchor="e14")
    assert unknown["valid"] is False
    assert unknown["value"] is None
    assert "e59" in unknown["reason"]


def test_validation_errors_for_malformed_requests() -> None:
    project = blink_project(True)
    with pytest.raises(MeasureError):
        measure(project, "temperature")
    with pytest.raises(MeasureError):
        measure(project, "voltage", from_anchor="e14")
    with pytest.raises(MeasureError):
        measure(project, "voltage", from_anchor="zzz", to_anchor="e14")
    with pytest.raises(MeasureError):
        measure(project, "current")
    with pytest.raises(MeasureError):
        measure(project, "power", part_id="bad id!")

    huge = make_project(parts=[{} for _ in range(501)])
    with pytest.raises(MeasureError):
        measure(huge, "current", part_id="supply")


def test_api_voltage_and_stable_shape(client: TestClient) -> None:
    response = client.post(
        "/api/circuit/measure",
        json={
            "project": blink_project(True),
            "mode": "voltage",
            "from": "uno-1:D13",
            "to": "uno-1:GND1",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "voltage"
    assert body["valid"] is True
    assert body["value"] == pytest.approx(4.676, abs=0.002)
    assert body["unit"] == "V"
    assert body["display"] == "4.676 V"
    assert body["from"]["anchor"] == "uno-1:D13"
    assert body["to"]["anchor"] == "uno-1:GND1"
    assert "detail" in body


def test_api_current_power_resistance_and_continuity(client: TestClient) -> None:
    project = blink_project(True)
    current = client.post(
        "/api/circuit/measure",
        json={"project": project, "mode": "current", "part_id": "d1"},
    )
    assert current.status_code == 200, current.text
    body = current.json()
    assert body["value"] == pytest.approx(12.955, abs=0.002)
    assert body["unit"] == "mA"
    assert body["display"] == "12.955 mA"
    assert body["part"] == {"id": "d1", "name": "D1", "kind": "led"}
    assert body["power_mw"] == pytest.approx(23.656, abs=0.05)

    power = client.post(
        "/api/circuit/measure",
        json={"project": project, "mode": "power", "part_id": "r1"},
    )
    assert power.status_code == 200, power.text
    assert power.json()["unit"] == "mW"
    assert power.json()["value"] == pytest.approx(36.92, abs=0.05)

    refusal = client.post(
        "/api/circuit/measure",
        json={
            "project": project,
            "mode": "resistance",
            "from": "e14",
            "to": "e22",
        },
    )
    assert refusal.status_code == 200
    refusal_body = refusal.json()
    assert refusal_body["valid"] is False
    assert refusal_body["reason"] == POWERED_REFUSAL

    off = blink_project(False)
    continuity = client.post(
        "/api/circuit/measure",
        json={"project": off, "mode": "continuity", "from": "uno-1:D13", "to": "uno-1:GND1"},
    )
    assert continuity.status_code == 200
    cont_body = continuity.json()
    assert cont_body["valid"] is True
    assert cont_body["value"] is False
    assert cont_body["display"] == "O.L."
    assert cont_body["unit"] == "bool"

    series = make_project(
        parts=[
            {
                "id": "r1",
                "kind": "resistor",
                "name": "R1",
                "value": 220,
                "pins": {"a": "e10", "b": "e12"},
            },
            {
                "id": "r2",
                "kind": "resistor",
                "name": "R2",
                "value": 220,
                "pins": {"a": "e12", "b": "e14"},
            },
        ],
        power=False,
    )
    resistance = client.post(
        "/api/circuit/measure",
        json={"project": series, "mode": "resistance", "from": "e10", "to": "e14"},
    )
    assert resistance.status_code == 200
    assert resistance.json()["value"] == pytest.approx(440.0)
    assert resistance.json()["display"] == "440 Ω"


def test_api_error_envelope_for_bad_input(client: TestClient) -> None:
    project = blink_project(True)

    bad_json = client.post(
        "/api/circuit/measure",
        content="not json",
        headers={"Content-Type": "application/json"},
    )
    assert bad_json.status_code == 400
    assert bad_json.json()["error"] == "invalid_json"
    assert bad_json.json()["message"]

    no_project = client.post("/api/circuit/measure", json={"mode": "voltage"})
    assert no_project.status_code == 400
    assert no_project.json()["error"] == "validation_error"
    assert no_project.json()["message"]

    bad_type = client.post(
        "/api/circuit/measure",
        json={"project": [], "mode": "voltage", "from": "e14", "to": "e22"},
    )
    assert bad_type.status_code == 400
    assert bad_type.json()["error"] == "validation_error"

    bad_mode = client.post(
        "/api/circuit/measure",
        json={"project": project, "mode": "temperature"},
    )
    assert bad_mode.status_code == 400
    assert bad_mode.json()["error"] == "validation_error"

    missing_to = client.post(
        "/api/circuit/measure",
        json={"project": project, "mode": "voltage", "from": "e14"},
    )
    assert missing_to.status_code == 400
    assert missing_to.json()["error"] == "validation_error"

    bad_anchor = client.post(
        "/api/circuit/measure",
        json={"project": project, "mode": "voltage", "from": "zzz", "to": "e22"},
    )
    assert bad_anchor.status_code == 400
    assert bad_anchor.json()["error"] == "validation_error"

    missing_part = client.post(
        "/api/circuit/measure",
        json={"project": project, "mode": "current"},
    )
    assert missing_part.status_code == 400
    assert missing_part.json()["error"] == "validation_error"

    huge = make_project(parts=[{} for _ in range(501)])
    too_many = client.post(
        "/api/circuit/measure",
        json={"project": huge, "mode": "current", "part_id": "supply"},
    )
    assert too_many.status_code == 400
    assert too_many.json()["error"] == "validation_error"

    too_large = client.post(
        "/api/circuit/measure",
        content=b"x" * (MAX_MEASURE_BODY_BYTES + 1),
        headers={"Content-Type": "application/json"},
    )
    assert too_large.status_code == 413
    assert too_large.json()["error"] == "request_too_large"
    assert too_large.json()["message"]


def test_api_unknown_anchor_and_part_return_valid_false(client: TestClient) -> None:
    project = blink_project(True)
    unknown_anchor = client.post(
        "/api/circuit/measure",
        json={
            "project": project,
            "mode": "voltage",
            "from": "uno-1:D13",
            "to": "e59",
        },
    )
    assert unknown_anchor.status_code == 200
    body = unknown_anchor.json()
    assert body["valid"] is False
    assert body["value"] is None
    assert "e59" in body["reason"]

    unknown_part = client.post(
        "/api/circuit/measure",
        json={"project": project, "mode": "current", "part_id": "r9"},
    )
    assert unknown_part.status_code == 200
    body = unknown_part.json()
    assert body["valid"] is False
    assert "r9" in body["reason"]
