import copy
import json

import pytest

from padstack_server.boards import ARDUINO_UNO_R3, pin_anchors
from padstack_server.circuit import analyze_project


def make_project(parts=None, wires=None, power=False, outputs=None, lesson="blink-uno"):
    if outputs is None:
        outputs = {"D13": "high"}
    return {
        "version": 1,
        "id": "blink-test",
        "name": "Blink Test",
        "mode": "learn" if lesson else "lab",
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


def blink_parts():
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


def blink_wires():
    return [
        {"id": "w1", "from": "uno-1:D13", "to": "e14", "color": "amber"},
        {"id": "w2", "from": "e18", "to": "e20", "color": "amber"},
        {"id": "w3", "from": "e22", "to": "uno-1:GND1", "color": "black"},
    ]


def blink_project(power=True):
    return make_project(parts=blink_parts(), wires=blink_wires(), power=power)


def test_board_template_pin_order():
    assert len(ARDUINO_UNO_R3["top_pins"]) == 18
    assert ARDUINO_UNO_R3["top_pins"] == (
        "D0",
        "D1",
        "D2",
        "D3",
        "D4",
        "D5",
        "D6",
        "D7",
        "D8",
        "D9",
        "D10",
        "D11",
        "D12",
        "D13",
        "GND3",
        "AREF",
        "SDA",
        "SCL",
    )
    assert len(ARDUINO_UNO_R3["bottom_pins"]) == 14
    assert ARDUINO_UNO_R3["bottom_pins"] == (
        "NC",
        "IOREF",
        "RESET",
        "3V3",
        "5V",
        "GND1",
        "GND2",
        "VIN",
        "A0",
        "A1",
        "A2",
        "A3",
        "A4",
        "A5",
    )
    assert len(ARDUINO_UNO_R3["pins"]) == 32
    assert ARDUINO_UNO_R3["gnd_pins"] == {"GND1", "GND2", "GND3"}
    assert set(ARDUINO_UNO_R3["supply_pins"]) == {"5V", "3V3"}
    assert pin_anchors("uno-1", "arduino-uno-r3")[0] == "uno-1:D0"
    assert pin_anchors("uno-1", "arduino-uno-r3")[-1] == "uno-1:A5"


def test_blink_powered_ok():
    result = analyze_project(blink_project(power=True))
    assert result["status"] == "ok"
    assert result["powered"] is True
    assert result["short"] is False
    assert result["warnings"] == []

    assert len(result["leds"]) == 1
    led = result["leds"][0]
    assert led["part_id"] == "d1"
    assert led["name"] == "D1"
    assert led["on"] is True
    assert led["vf"] == 1.8
    assert 10.0 <= led["current_ma"] <= 16.0

    assert len(result["resistors"]) == 1
    assert result["resistors"][0]["current_ma"] == pytest.approx(
        led["current_ma"], abs=0.01
    )
    assert result["supply"]["current_ma"] == pytest.approx(
        led["current_ma"], abs=0.01
    )
    assert result["supply"]["d13_current_ma"] == pytest.approx(
        led["current_ma"], abs=0.01
    )

    net_of = result["net_of"]
    assert net_of["uno-1:D13"] == net_of["e14"]
    assert net_of["e18"] == net_of["e20"]
    assert net_of["e22"] == net_of["uno-1:GND1"]
    assert net_of["e22"] == net_of["uno-1:GND2"] == net_of["uno-1:GND3"]
    assert net_of["e14"] != net_of["e18"]
    for anchor in pin_anchors("uno-1", "arduino-uno-r3"):
        assert anchor in net_of
    for net in result["nets"]:
        for anchor in net["anchors"]:
            assert net_of[anchor] == net["id"]

    lesson = result["lesson"]
    assert lesson["id"] == "blink-uno"
    assert lesson["complete"] is True
    assert [step["id"] for step in lesson["steps"]] == [
        "resistor",
        "led",
        "d13_to_resistor",
        "resistor_to_led",
        "led_to_gnd",
        "power_and_current",
    ]
    assert all(step["done"] for step in lesson["steps"])
    for step in lesson["steps"]:
        assert step["title"]
        assert "?" in step["hint"]


def test_lesson_progress():
    empty = analyze_project(make_project())
    assert empty["status"] == "off"
    assert empty["lesson"]["complete"] is False
    assert all(step["done"] is False for step in empty["lesson"]["steps"])

    placed = analyze_project(make_project(parts=blink_parts(), power=False))
    steps = placed["lesson"]["steps"]
    assert steps[0]["done"] is True
    assert steps[1]["done"] is True
    assert all(step["done"] is False for step in steps[2:])
    assert placed["lesson"]["complete"] is False

    wired = analyze_project(blink_project(power=False))
    steps = wired["lesson"]["steps"]
    assert all(step["done"] for step in steps[:5])
    assert steps[5]["done"] is False
    assert wired["lesson"]["complete"] is False

    full = analyze_project(blink_project(power=True))
    assert full["lesson"]["complete"] is True
    assert all(step["done"] for step in full["lesson"]["steps"])

    lab = analyze_project(make_project(lesson=None))
    assert lab["lesson"] is None


def test_power_off_zero_currents():
    result = analyze_project(blink_project(power=False))
    assert result["status"] == "off"
    assert result["powered"] is False
    assert result["short"] is False
    assert result["warnings"] == []
    assert result["leds"][0]["on"] is False
    assert result["leds"][0]["current_ma"] == pytest.approx(0.0, abs=1e-9)
    assert result["resistors"][0]["current_ma"] == pytest.approx(0.0, abs=1e-9)
    assert result["supply"]["current_ma"] == pytest.approx(0.0, abs=1e-9)
    assert result["supply"]["d13_current_ma"] == pytest.approx(0.0, abs=1e-9)
    steps = result["lesson"]["steps"]
    assert all(step["done"] for step in steps[:5])
    assert steps[5]["done"] is False
    assert result["lesson"]["complete"] is False


def test_short_5v_gnd_even_power_off():
    for power in (False, True):
        project = make_project(
            wires=[
                {"id": "w1", "from": "uno-1:5V", "to": "uno-1:GND1", "color": "red"}
            ],
            power=power,
        )
        result = analyze_project(project)
        assert result["short"] is True
        assert result["status"] == "error"
        assert result["powered"] is power
        shorts = [w for w in result["warnings"] if w["code"] == "short_5v_gnd"]
        assert len(shorts) == 1
        assert shorts[0]["severity"] == "error"
        assert shorts[0]["part_id"] is None


def test_led_without_resistor_overcurrent():
    parts = [
        {
            "id": "d1",
            "kind": "led",
            "name": "D1",
            "color": "red",
            "pins": {"anode": "e10", "cathode": "e12"},
        }
    ]
    wires = [
        {"id": "w1", "from": "uno-1:5V", "to": "e10", "color": "red"},
        {"id": "w2", "from": "e12", "to": "uno-1:GND1", "color": "black"},
    ]
    result = analyze_project(make_project(parts=parts, wires=wires, power=True))
    assert result["status"] == "error"
    led = result["leds"][0]
    assert led["on"] is True
    assert led["current_ma"] > 30.0
    assert result["supply"]["current_ma"] > 500.0
    assert any(
        w["code"] == "led_overcurrent" and w["part_id"] == "d1"
        for w in result["warnings"]
    )
    assert any(w["code"] == "supply_overcurrent" for w in result["warnings"])
    assert all(w["severity"] == "error" for w in result["warnings"])


def test_led_backwards_is_off():
    parts = blink_parts()
    parts[1]["pins"] = {"anode": "e22", "cathode": "e20"}
    result = analyze_project(
        make_project(parts=parts, wires=blink_wires(), power=True)
    )
    assert result["leds"][0]["on"] is False
    assert result["leds"][0]["current_ma"] == pytest.approx(0.0, abs=1e-6)
    reversed_warnings = [w for w in result["warnings"] if w["code"] == "led_reversed"]
    assert len(reversed_warnings) == 1
    assert reversed_warnings[0]["severity"] == "error"
    assert reversed_warnings[0]["part_id"] == "d1"
    assert reversed_warnings[0]["title"]
    assert reversed_warnings[0]["suggestion"]
    assert result["status"] == "error"
    steps = {step["id"]: step for step in result["lesson"]["steps"]}
    assert steps["resistor_to_led"]["done"] is False
    assert steps["power_and_current"]["done"] is False
    assert result["lesson"]["complete"] is False


def _button_project(pressed):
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


def test_button_open_and_pressed():
    open_result = analyze_project(_button_project(False))
    assert open_result["buttons"] == [
        {"part_id": "sw1", "name": "SW1", "pressed": False}
    ]
    assert open_result["leds"][0]["on"] is False
    assert open_result["leds"][0]["current_ma"] == pytest.approx(0.0, abs=1e-4)
    assert open_result["resistors"][0]["current_ma"] == pytest.approx(0.0, abs=1e-4)
    assert open_result["supply"]["current_ma"] == pytest.approx(0.0, abs=1e-4)
    assert open_result["status"] == "ok"
    assert open_result["warnings"] == []

    closed_result = analyze_project(_button_project(True))
    assert closed_result["buttons"][0]["pressed"] is True
    led = closed_result["leds"][0]
    assert led["on"] is True
    assert 10.0 <= led["current_ma"] <= 18.0
    assert closed_result["resistors"][0]["current_ma"] == pytest.approx(
        led["current_ma"], abs=0.01
    )
    assert closed_result["supply"]["current_ma"] == pytest.approx(
        led["current_ma"], abs=0.01
    )
    assert closed_result["status"] == "ok"


def test_open_led_circuit_zero_current():
    wires = blink_wires()[:2]
    result = analyze_project(
        make_project(parts=blink_parts(), wires=wires, power=True)
    )
    assert result["leds"][0]["on"] is False
    assert result["leds"][0]["current_ma"] == pytest.approx(0.0, abs=1e-6)
    assert result["resistors"][0]["current_ma"] == pytest.approx(0.0, abs=1e-4)
    assert result["supply"]["current_ma"] == pytest.approx(0.0, abs=1e-4)
    codes = {w["code"] for w in result["warnings"]}
    assert {"floating_pin", "open_circuit"} <= codes
    assert all(w["severity"] == "warning" for w in result["warnings"])
    assert result["status"] == "warning"
    steps = {step["id"]: step for step in result["lesson"]["steps"]}
    assert steps["led_to_gnd"]["done"] is False
    assert steps["power_and_current"]["done"] is False


def test_unknown_and_invalid_references_warn_without_crash():
    project = make_project(
        parts=[
            {
                "id": "r1",
                "kind": "resistor",
                "name": "R1",
                "value": 220,
                "pins": {"a": "e14", "b": "z99"},
            },
            {
                "id": "d1",
                "kind": "led",
                "name": "D1",
                "color": "red",
                "pins": {"anode": "uno-1:NOPE", "cathode": "e22"},
            },
            {
                "id": "x1",
                "kind": "transistor",
                "name": "X1",
                "pins": {"a": "e1", "b": "e2"},
            },
            {
                "id": "r2",
                "kind": "resistor",
                "name": "R2",
                "value": 0,
                "pins": {"a": "e1", "b": "e2"},
            },
            "not-a-dict",
        ],
        wires=[
            {"id": "w1", "from": "uno-1:D13", "to": "zzz", "color": "amber"},
            {"id": "w2", "from": "TR51", "to": "e14", "color": "red"},
            {"id": "w3", "from": "uno-1:D13", "to": "e14", "color": "amber"},
        ],
        power=False,
    )
    result = analyze_project(project)
    codes = [w["code"] for w in result["warnings"]]
    assert "unknown_anchor" in codes
    assert "unknown_part" in codes
    assert "invalid_part" in codes
    assert all(w["severity"] == "warning" for w in result["warnings"])
    assert result["status"] == "warning"
    assert "zzz" not in result["net_of"]
    assert "uno-1:NOPE" not in result["net_of"]
    assert "z99" not in result["net_of"]
    assert result["net_of"]["uno-1:D13"] == result["net_of"]["e14"]
    assert result["leds"] == []
    assert result["resistors"] == []
    assert result["buttons"] == []
    assert result["lesson"]["complete"] is False

    minimal = analyze_project({})
    assert minimal["status"] == "off"
    json.dumps(result)


def test_rails_and_terminal_strip_groups():
    wires = [
        {"id": "w1", "from": "TR5", "to": "e1", "color": "red"},
        {"id": "w2", "from": "TR40", "to": "e2", "color": "red"},
        {"id": "w3", "from": "TB5", "to": "e3", "color": "blue"},
        {"id": "w4", "from": "uno-1:D12", "to": "BR7", "color": "red"},
        {"id": "w5", "from": "uno-1:D11", "to": "BR8", "color": "red"},
        {"id": "w6", "from": "uno-1:D10", "to": "BN7", "color": "blue"},
        {"id": "w7", "from": "uno-1:D9", "to": "BN8", "color": "blue"},
        {"id": "w8", "from": "uno-1:D13", "to": "a10", "color": "amber"},
        {"id": "w9", "from": "e10", "to": "uno-1:AREF", "color": "amber"},
        {"id": "w10", "from": "uno-1:A0", "to": "f10", "color": "amber"},
        {"id": "w11", "from": "uno-1:5V", "to": "f20", "color": "red"},
        {"id": "w12", "from": "j20", "to": "uno-1:VIN", "color": "red"},
    ]
    result = analyze_project(make_project(wires=wires, power=False))
    net_of = result["net_of"]

    assert net_of["TR5"] == net_of["TR40"] == net_of["e1"] == net_of["e2"]
    assert net_of["TB5"] == net_of["e3"]
    assert net_of["TB5"] != net_of["TR5"]

    assert net_of["BR7"] == net_of["BR8"]
    assert net_of["uno-1:D12"] == net_of["uno-1:D11"]
    assert net_of["BN7"] == net_of["BN8"]
    assert net_of["uno-1:D10"] == net_of["uno-1:D9"]
    assert net_of["BR7"] != net_of["BN7"]
    assert net_of["BR7"] != net_of["TR5"]

    assert net_of["a10"] == net_of["e10"]
    assert net_of["uno-1:D13"] == net_of["uno-1:AREF"]
    assert net_of["f20"] == net_of["j20"]
    assert net_of["uno-1:5V"] == net_of["uno-1:VIN"]
    assert net_of["a10"] != net_of["f10"]
    assert net_of["f10"] == net_of["uno-1:A0"]


def test_3v3_source_and_lab_lesson_null():
    parts = [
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
            "pins": {"anode": "e14", "cathode": "e16"},
        },
    ]
    wires = [
        {"id": "w1", "from": "uno-1:3V3", "to": "e10", "color": "red"},
        {"id": "w2", "from": "e12", "to": "e14", "color": "amber"},
        {"id": "w3", "from": "e16", "to": "uno-1:GND1", "color": "black"},
    ]
    result = analyze_project(
        make_project(parts=parts, wires=wires, power=True, lesson=None)
    )
    assert result["lesson"] is None
    assert result["status"] == "ok"
    led = result["leds"][0]
    assert led["on"] is True
    assert 5.0 <= led["current_ma"] <= 9.0
    assert result["supply"]["current_ma"] == pytest.approx(
        led["current_ma"], abs=0.01
    )
    assert result["supply"]["d13_current_ma"] == pytest.approx(0.0, abs=1e-9)
    assert result["warnings"] == []


def test_input_project_is_not_mutated():
    project = blink_project(power=True)
    snapshot = copy.deepcopy(project)
    result = analyze_project(project)
    assert project == snapshot
    assert result["lesson"]["complete"] is True

    bad = make_project(
        parts=[
            {
                "id": "r1",
                "kind": "resistor",
                "name": "R1",
                "value": 220,
                "pins": {"a": "e14", "b": "e18"},
            }
        ],
        wires=[{"id": "w1", "from": "nope", "to": "e14", "color": "amber"}],
        power=True,
    )
    bad_snapshot = copy.deepcopy(bad)
    analyze_project(bad)
    assert bad == bad_snapshot
