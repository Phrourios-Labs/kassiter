from __future__ import annotations

import copy
from typing import Any

import pytest

from kassiter_server.boards import pin_anchors
from kassiter_server.circuit import analyze_project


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
        "id": "diag-test",
        "name": "Diagnostics Test",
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


def warning_codes(result: dict[str, Any]) -> list[str]:
    return [warning["code"] for warning in result["warnings"]]


def test_blink_reference_current_nets_and_probes() -> None:
    result = analyze_project(blink_project(True))
    assert result["status"] == "ok"
    assert result["powered"] is True
    assert result["short"] is False
    assert result["warnings"] == []

    led = result["leds"][0]
    assert led["name"] == "D1"
    assert led["on"] is True
    assert led["vf"] == 1.8
    assert led["current_ma"] == pytest.approx(12.955, abs=0.002)
    assert led["voltage_drop_v"] == pytest.approx(1.826, abs=0.002)

    resistor = result["resistors"][0]
    assert resistor["current_ma"] == pytest.approx(12.955, abs=0.002)
    assert resistor["voltage_drop_v"] == pytest.approx(2.850, abs=0.002)
    assert result["supply"]["current_ma"] == pytest.approx(12.955, abs=0.002)
    assert result["supply"]["d13_current_ma"] == pytest.approx(12.955, abs=0.002)

    nets_by_id = {net["id"]: net for net in result["nets"]}
    nets_by_anchor = {
        anchor: net for net in result["nets"] for anchor in net["anchors"]
    }
    net_of = result["net_of"]

    d13_net = nets_by_anchor["uno-1:D13"]
    assert d13_net["label"] == "D13"
    assert d13_net["kind"] == "signal"
    assert d13_net["id"] == net_of["e14"]
    assert d13_net["anchors"] == ["e14", "uno-1:D13"]

    mid_net = nets_by_anchor["e20"]
    assert mid_net["label"] == "R1 pin b / D1 anode"
    assert mid_net["kind"] == "net"
    assert mid_net["anchors"] == ["e18", "e20"]

    gnd_net = nets_by_anchor["uno-1:GND1"]
    assert gnd_net["label"] == "GND"
    assert gnd_net["kind"] == "ground"
    assert gnd_net["anchors"] == ["e22", "uno-1:GND1", "uno-1:GND2", "uno-1:GND3"]

    assert nets_by_anchor["uno-1:5V"]["label"] == "5V"
    assert nets_by_anchor["uno-1:5V"]["kind"] == "supply"
    assert nets_by_anchor["uno-1:3V3"]["label"] == "3V3"
    assert nets_by_anchor["uno-1:3V3"]["kind"] == "supply"

    assert set(result["net_voltages"]) == set(nets_by_id)
    assert result["net_voltages"][gnd_net["id"]] == pytest.approx(0.0, abs=1e-9)
    assert result["net_voltages"][nets_by_anchor["uno-1:5V"]["id"]] == pytest.approx(5.0)
    assert result["net_voltages"][nets_by_anchor["uno-1:3V3"]["id"]] == pytest.approx(3.3)
    assert result["net_voltages"][d13_net["id"]] == pytest.approx(4.676, abs=0.002)
    assert result["net_voltages"][mid_net["id"]] == pytest.approx(1.826, abs=0.002)

    assert {probe["anchor"] for probe in result["probes"]} == set(net_of)
    for probe in result["probes"]:
        assert set(probe) == {
            "anchor",
            "net_id",
            "net_label",
            "kind",
            "voltage",
            "source",
        }
        net = nets_by_id[net_of[probe["anchor"]]]
        assert probe["net_id"] == net["id"]
        assert probe["net_label"] == net["label"]
        assert probe["kind"] == net["kind"]
        assert probe["voltage"] == pytest.approx(result["net_voltages"][net["id"]], abs=1e-9)
        assert isinstance(probe["source"], str) and probe["source"]

    probes = {probe["anchor"]: probe for probe in result["probes"]}
    assert probes["e14"]["net_label"] == "D13"
    assert probes["e14"]["kind"] == "signal"
    assert probes["e14"]["source"] == "D13 high"
    assert probes["e14"]["voltage"] == pytest.approx(4.676, abs=0.002)
    assert probes["e22"]["net_label"] == "GND"
    assert probes["e22"]["kind"] == "ground"
    assert probes["e22"]["source"] == "GND"
    assert probes["e22"]["voltage"] == 0.0
    assert probes["e20"]["net_label"] == "R1 pin b / D1 anode"
    assert "R1 pin b" in probes["e20"]["source"]
    assert "D1 anode" in probes["e20"]["source"]
    assert probes["uno-1:5V"]["source"] == "5V supply"
    assert probes["uno-1:3V3"]["source"] == "3V3 supply"

    assert result["lesson"]["complete"] is True


def test_power_off_zero_voltages_and_lesson_steps() -> None:
    result = analyze_project(blink_project(False))
    assert result["status"] == "off"
    assert result["warnings"] == []
    assert all(value == 0.0 for value in result["net_voltages"].values())
    assert all(probe["voltage"] == 0.0 for probe in result["probes"])
    assert result["leds"][0]["on"] is False
    assert result["leds"][0]["voltage_drop_v"] == 0.0
    assert result["resistors"][0]["voltage_drop_v"] == 0.0


def test_rail_net_label_and_kind() -> None:
    result = analyze_project(
        make_project(
            wires=[{"id": "w1", "from": "TR5", "to": "e1", "color": "red"}],
            power=False,
        )
    )
    net = next(net for net in result["nets"] if "e1" in net["anchors"])
    assert net["label"] == "TR rail"
    assert net["kind"] == "net"
    assert "TR5" in net["anchors"]
    assert any(warning["code"] == "orphan_wire" for warning in result["warnings"])


def test_short_3v3_to_ground() -> None:
    for power in (False, True):
        project = make_project(
            wires=[
                {"id": "w1", "from": "uno-1:3V3", "to": "uno-1:GND1", "color": "red"}
            ],
            power=power,
        )
        result = analyze_project(project)
        assert result["short"] is True
        assert result["status"] == "error"
        warnings = [w for w in result["warnings"] if w["code"] == "short_3v3_gnd"]
        assert len(warnings) == 1
        warning = warnings[0]
        assert warning["severity"] == "error"
        assert warning["title"] == "3V3 shorted to ground"
        assert warning["message"] == "The 3V3 pin is shorted to ground."
        assert warning["suggestion"]
        assert warning["part_id"] is None
        assert warning["wire_ids"] == ["w1"]
        assert warning["net_id"] == result["net_of"]["uno-1:3V3"]
        assert "uno-1:3V3" in warning["anchors"]
        assert "uno-1:GND1" in warning["anchors"]


def test_supply_collision_5v_and_3v3() -> None:
    project = make_project(
        wires=[
            {"id": "w1", "from": "uno-1:5V", "to": "uno-1:3V3", "color": "red"}
        ],
        power=True,
    )
    result = analyze_project(project)
    assert result["status"] == "error"
    warnings = [w for w in result["warnings"] if w["code"] == "supply_collision"]
    assert len(warnings) == 1
    warning = warnings[0]
    assert warning["severity"] == "error"
    assert warning["title"] == "Supply collision"
    assert "5V" in warning["message"] and "3V3" in warning["message"]
    assert warning["suggestion"]
    assert warning["net_id"] == result["net_of"]["uno-1:5V"]
    assert warning["wire_ids"] == ["w1"]
    assert set(warning["anchors"]) == {"uno-1:5V", "uno-1:3V3"}


def test_output_short_to_ground_and_supply() -> None:
    for target, phrase in (
        ("uno-1:GND1", "D13 is shorted to ground."),
        ("uno-1:5V", "D13 is shorted to the 5V supply."),
    ):
        project = make_project(
            wires=[{"id": "w1", "from": "uno-1:D13", "to": target, "color": "red"}],
            power=False,
        )
        result = analyze_project(project)
        assert result["status"] == "error"
        warnings = [w for w in result["warnings"] if w["code"] == "output_short"]
        assert len(warnings) == 1
        warning = warnings[0]
        assert warning["severity"] == "error"
        assert warning["title"] == "Output shorted"
        assert phrase in warning["message"]
        assert warning["suggestion"]
        assert warning["part_id"] is None
        assert warning["net_id"] == result["net_of"]["uno-1:D13"]
        assert warning["wire_ids"] == ["w1"]
        assert "uno-1:D13" in warning["anchors"]


def test_outputs_fighting_on_one_net() -> None:
    project = make_project(
        wires=[
            {"id": "w1", "from": "uno-1:D12", "to": "uno-1:D13", "color": "amber"}
        ],
        power=True,
        outputs={"D12": "low", "D13": "high"},
    )
    result = analyze_project(project)
    assert result["status"] == "error"
    warnings = [w for w in result["warnings"] if w["code"] == "output_conflict"]
    assert len(warnings) == 1
    warning = warnings[0]
    assert warning["severity"] == "error"
    assert warning["title"] == "Outputs fighting"
    assert "D12" in warning["message"] and "D13" in warning["message"]
    assert warning["suggestion"]
    assert warning["net_id"] == result["net_of"]["uno-1:D12"]
    assert set(warning["anchors"]) == {"uno-1:D12", "uno-1:D13"}

    same_level = analyze_project(
        make_project(
            wires=[
                {"id": "w1", "from": "uno-1:D12", "to": "uno-1:D13", "color": "amber"}
            ],
            power=True,
            outputs={"D12": "high", "D13": "high"},
        )
    )
    assert "output_conflict" not in warning_codes(same_level)


def test_led_reversed_detected_with_fields() -> None:
    parts = blink_parts()
    parts[1]["pins"] = {"anode": "e22", "cathode": "e20"}
    for power in (True, False):
        result = analyze_project(
            make_project(parts=parts, wires=blink_wires(), power=power)
        )
        assert result["status"] == "error"
        warnings = [w for w in result["warnings"] if w["code"] == "led_reversed"]
        assert len(warnings) == 1
        warning = warnings[0]
        assert warning["severity"] == "error"
        assert warning["title"] == "LED reversed"
        assert "reverse" in warning["message"].lower()
        assert warning["suggestion"]
        assert warning["part_id"] == "d1"
        assert warning["net_id"] == result["net_of"]["e20"]
        assert set(warning["anchors"]) == {"e20", "e22"}
        assert "w2" in warning["wire_ids"]
        assert result["leds"][0]["on"] is False
        assert result["leds"][0]["current_ma"] == pytest.approx(0.0, abs=1e-6)


def test_led_without_resistor_is_flagged_for_supply_and_output() -> None:
    parts = [
        {
            "id": "d1",
            "kind": "led",
            "name": "D1",
            "color": "red",
            "pins": {"anode": "e10", "cathode": "e12"},
        }
    ]
    cases = [
        (
            [
                {"id": "w1", "from": "uno-1:5V", "to": "e10", "color": "red"},
                {"id": "w2", "from": "e12", "to": "uno-1:GND1", "color": "black"},
            ],
            "supply",
        ),
        (
            [
                {"id": "w1", "from": "uno-1:D13", "to": "e10", "color": "amber"},
                {"id": "w2", "from": "e12", "to": "uno-1:GND1", "color": "black"},
            ],
            "output",
        ),
    ]
    for wires, _label in cases:
        result = analyze_project(
            make_project(parts=parts, wires=wires, power=True)
        )
        assert result["status"] == "error"
        warnings = [w for w in result["warnings"] if w["code"] == "led_no_resistor"]
        assert len(warnings) == 1
        warning = warnings[0]
        assert warning["severity"] == "error"
        assert warning["title"] == "LED without resistor"
        assert warning["suggestion"]
        assert warning["part_id"] == "d1"
        assert set(warning["anchors"]) == {"e10", "e12"}
        assert set(warning["wire_ids"]) == {"w1", "w2"}


def test_floating_pin_and_open_circuit() -> None:
    wires = blink_wires()[:2]
    result = analyze_project(
        make_project(parts=blink_parts(), wires=wires, power=True)
    )
    assert result["status"] == "warning"
    floating = [w for w in result["warnings"] if w["code"] == "floating_pin"]
    assert len(floating) == 1
    warning = floating[0]
    assert warning["severity"] == "warning"
    assert warning["title"] == "Floating pin"
    assert warning["part_id"] == "d1"
    assert warning["net_id"] == result["net_of"]["e22"]
    assert warning["anchors"] == ["e22"]
    assert "e22" in warning["message"]
    assert warning["suggestion"]

    opens = [w for w in result["warnings"] if w["code"] == "open_circuit"]
    assert len(opens) == 1
    open_warning = opens[0]
    assert open_warning["severity"] == "warning"
    assert open_warning["title"] == "Open circuit"
    assert open_warning["part_id"] == "d1"
    assert open_warning["anchors"] == ["e22"]
    assert open_warning["suggestion"]
    assert result["leds"][0]["on"] is False


def test_orphan_wire_warning() -> None:
    result = analyze_project(
        make_project(
            wires=[{"id": "w1", "from": "e1", "to": "e2", "color": "red"}],
            power=False,
        )
    )
    assert result["status"] == "warning"
    warnings = result["warnings"]
    assert [w["code"] for w in warnings] == ["orphan_wire"]
    warning = warnings[0]
    assert warning["severity"] == "warning"
    assert warning["title"] == "Orphan wire"
    assert warning["wire_ids"] == ["w1"]
    assert warning["anchors"] == ["e1", "e2"]
    assert warning["net_id"] == result["net_of"]["e1"]
    assert warning["suggestion"]

    connected = analyze_project(
        make_project(
            wires=[{"id": "w1", "from": "uno-1:D13", "to": "e1", "color": "red"}],
            power=False,
        )
    )
    assert connected["warnings"] == []


def test_missing_power_when_powered_without_reaching_source() -> None:
    parts = [
        {
            "id": "r1",
            "kind": "resistor",
            "name": "R1",
            "value": 220,
            "pins": {"a": "e10", "b": "e12"},
        }
    ]
    wires = [
        {"id": "w1", "from": "e10", "to": "uno-1:A0", "color": "amber"},
        {"id": "w2", "from": "e12", "to": "uno-1:GND1", "color": "black"},
    ]
    result = analyze_project(make_project(parts=parts, wires=wires, power=True))
    assert result["status"] == "warning"
    assert [w["code"] for w in result["warnings"]] == ["missing_power"]
    warning = result["warnings"][0]
    assert warning["severity"] == "warning"
    assert warning["title"] == "No power to circuit"
    assert warning["suggestion"]
    assert "uno-1:5V" in warning["anchors"]
    assert "uno-1:3V3" in warning["anchors"]


def test_isolated_wired_parts_open_circuit() -> None:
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
        {"id": "w1", "from": "e12", "to": "e14", "color": "amber"},
        {"id": "w2", "from": "e16", "to": "e10", "color": "amber"},
    ]
    result = analyze_project(make_project(parts=parts, wires=wires, power=False))
    assert result["status"] == "warning"
    assert [w["code"] for w in result["warnings"]] == ["open_circuit"]
    warning = result["warnings"][0]
    assert warning["severity"] == "warning"
    assert warning["part_id"] == "r1"
    assert set(warning["anchors"]) == {"e10", "e12", "e14", "e16"}
    assert set(warning["wire_ids"]) == {"w1", "w2"}
    assert warning["suggestion"]


def test_led_overcurrent_and_dim_fields() -> None:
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
    over = analyze_project(make_project(parts=parts, wires=wires, power=True))
    over_warning = next(w for w in over["warnings"] if w["code"] == "led_overcurrent")
    assert over_warning["severity"] == "error"
    assert over_warning["title"] == "LED overcurrent"
    assert over_warning["part_id"] == "d1"
    assert over_warning["suggestion"]
    assert over_warning["anchors"] == ["e10", "e12"]
    supply_warning = next(
        w for w in over["warnings"] if w["code"] == "supply_overcurrent"
    )
    assert supply_warning["severity"] == "error"
    assert supply_warning["title"] == "Supply overcurrent"
    assert supply_warning["net_id"] == over["net_of"]["uno-1:5V"]
    assert supply_warning["suggestion"]
    assert supply_warning["anchors"]

    dim_parts = [
        {
            "id": "r1",
            "kind": "resistor",
            "name": "R1",
            "value": 100000,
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
    dim = analyze_project(
        make_project(parts=dim_parts, wires=blink_wires(), power=True)
    )
    assert dim["status"] == "warning"
    assert [w["code"] for w in dim["warnings"]] == ["led_dim"]
    dim_warning = dim["warnings"][0]
    assert dim_warning["severity"] == "warning"
    assert dim_warning["title"] == "LED is dim"
    assert dim_warning["part_id"] == "d1"
    assert dim_warning["suggestion"]
    assert dim["leds"][0]["on"] is True
    assert dim["leds"][0]["current_ma"] < 1.0


def test_warning_objects_are_structured() -> None:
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
                "id": "x1",
                "kind": "transistor",
                "name": "X1",
                "pins": {"a": "e1", "b": "e2"},
            },
            "not-a-dict",
        ],
        wires=[
            {"id": "w1", "from": "uno-1:D13", "to": "zzz", "color": "amber"},
            {"id": "w2", "from": "e1", "to": "e2", "color": "red"},
        ],
        power=False,
    )
    result = analyze_project(project)
    assert result["warnings"]
    for warning in result["warnings"]:
        assert set(warning) == {
            "code",
            "severity",
            "title",
            "message",
            "suggestion",
            "part_id",
            "wire_ids",
            "net_id",
            "anchors",
        }
        assert warning["severity"] in ("error", "warning", "info")
        assert isinstance(warning["title"], str) and warning["title"]
        assert isinstance(warning["message"], str) and warning["message"]
        assert isinstance(warning["suggestion"], str) and warning["suggestion"]
        assert isinstance(warning["wire_ids"], list)
        assert isinstance(warning["anchors"], list)
    assert "orphan_wire" in warning_codes(result)


def test_valid_parallel_led_bench_has_no_false_positives() -> None:
    parts = [
        {
            "id": "r1",
            "kind": "resistor",
            "name": "R1",
            "value": 100,
            "pins": {"a": "e14", "b": "e18"},
        },
        {
            "id": "d1",
            "kind": "led",
            "name": "D1",
            "color": "red",
            "pins": {"anode": "e20", "cathode": "e22"},
        },
        {
            "id": "d2",
            "kind": "led",
            "name": "D2",
            "color": "red",
            "pins": {"anode": "e24", "cathode": "e26"},
        },
    ]
    wires = [
        {"id": "w1", "from": "uno-1:D13", "to": "e14", "color": "amber"},
        {"id": "w2", "from": "e18", "to": "e20", "color": "amber"},
        {"id": "w3", "from": "e20", "to": "e24", "color": "amber"},
        {"id": "w4", "from": "e22", "to": "uno-1:GND1", "color": "black"},
        {"id": "w5", "from": "e26", "to": "uno-1:GND2", "color": "black"},
    ]
    result = analyze_project(make_project(parts=parts, wires=wires, power=True))
    assert result["warnings"] == []
    assert result["status"] == "ok"
    assert len(result["leds"]) == 2
    assert all(led["on"] for led in result["leds"])
    assert all(led["current_ma"] > 1.0 for led in result["leds"])


def test_solver_voltage_divider_regression() -> None:
    parts = [
        {
            "id": "r1",
            "kind": "resistor",
            "name": "R1",
            "value": 1000,
            "pins": {"a": "e10", "b": "e12"},
        },
        {
            "id": "r2",
            "kind": "resistor",
            "name": "R2",
            "value": 1000,
            "pins": {"a": "e14", "b": "e16"},
        },
    ]
    wires = [
        {"id": "w1", "from": "uno-1:5V", "to": "e10", "color": "red"},
        {"id": "w2", "from": "e12", "to": "e14", "color": "amber"},
        {"id": "w3", "from": "e16", "to": "uno-1:GND1", "color": "black"},
    ]
    result = analyze_project(make_project(parts=parts, wires=wires, power=True))
    assert result["warnings"] == []
    assert result["status"] == "ok"
    expected_current = 5.0 / (0.1 + 2000.0)
    mid_voltage = expected_current * 1000.0
    mid_net = result["net_of"]["e12"]
    assert mid_net == result["net_of"]["e14"]
    assert result["net_voltages"][mid_net] == pytest.approx(mid_voltage, abs=1e-4)
    for resistor in result["resistors"]:
        assert resistor["current_ma"] == pytest.approx(
            expected_current * 1000.0, abs=1e-3
        )
        assert resistor["voltage_drop_v"] == pytest.approx(
            expected_current * 1000.0, abs=1e-4
        )


def test_solver_parallel_resistors_regression() -> None:
    parts = [
        {
            "id": "r1",
            "kind": "resistor",
            "name": "R1",
            "value": 1000,
            "pins": {"a": "e10", "b": "e12"},
        },
        {
            "id": "r2",
            "kind": "resistor",
            "name": "R2",
            "value": 1000,
            "pins": {"a": "e14", "b": "e16"},
        },
    ]
    wires = [
        {"id": "w1", "from": "uno-1:5V", "to": "e10", "color": "red"},
        {"id": "w2", "from": "uno-1:5V", "to": "e14", "color": "red"},
        {"id": "w3", "from": "e12", "to": "uno-1:GND1", "color": "black"},
        {"id": "w4", "from": "e16", "to": "uno-1:GND2", "color": "black"},
    ]
    result = analyze_project(make_project(parts=parts, wires=wires, power=True))
    assert result["warnings"] == []
    total_current = 5.0 / (0.1 + 500.0)
    each = total_current / 2.0
    five_volts_net = result["net_of"]["uno-1:5V"]
    assert result["net_voltages"][five_volts_net] == pytest.approx(
        5.0 - total_current * 0.1, abs=1e-4
    )
    for resistor in result["resistors"]:
        assert resistor["current_ma"] == pytest.approx(each * 1000.0, abs=1e-3)
        assert resistor["voltage_drop_v"] == pytest.approx(each * 1000.0, abs=1e-4)


def test_solver_series_leds_regression() -> None:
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
        {
            "id": "d2",
            "kind": "led",
            "name": "D2",
            "color": "green",
            "pins": {"anode": "e18", "cathode": "e20"},
        },
    ]
    wires = [
        {"id": "w1", "from": "uno-1:5V", "to": "e10", "color": "red"},
        {"id": "w2", "from": "e12", "to": "e14", "color": "amber"},
        {"id": "w3", "from": "e16", "to": "e18", "color": "amber"},
        {"id": "w4", "from": "e20", "to": "uno-1:GND1", "color": "black"},
    ]
    result = analyze_project(make_project(parts=parts, wires=wires, power=True))
    assert result["warnings"] == []
    assert result["status"] == "ok"
    expected_current = (5.0 - 1.8 - 2.2) / (0.1 + 220.0 + 2.0 + 2.0)
    assert result["leds"][0]["on"] is True
    assert result["leds"][1]["on"] is True
    assert result["leds"][0]["current_ma"] == pytest.approx(
        expected_current * 1000.0, abs=1e-3
    )
    assert result["leds"][1]["current_ma"] == pytest.approx(
        expected_current * 1000.0, abs=1e-3
    )
    assert result["leds"][0]["voltage_drop_v"] == pytest.approx(
        1.8 + expected_current * 2.0, abs=1e-3
    )
    assert result["leds"][1]["voltage_drop_v"] == pytest.approx(
        2.2 + expected_current * 2.0, abs=1e-3
    )
    assert result["resistors"][0]["voltage_drop_v"] == pytest.approx(
        expected_current * 220.0, abs=1e-3
    )


def test_unknown_anchors_still_not_in_probes_or_nets() -> None:
    result = analyze_project(
        make_project(
            parts=[
                {
                    "id": "r1",
                    "kind": "resistor",
                    "name": "R1",
                    "value": 220,
                    "pins": {"a": "e14", "b": "z99"},
                }
            ],
            wires=[{"id": "w1", "from": "uno-1:D13", "to": "e14"}],
            power=False,
        )
    )
    assert "z99" not in result["net_of"]
    probe_anchors = {probe["anchor"] for probe in result["probes"]}
    assert probe_anchors == set(result["net_of"])
    assert "uno-1:NOPE" not in probe_anchors
    for anchor in pin_anchors("uno-1", "arduino-uno-r3"):
        assert anchor in probe_anchors


def test_normal_led_with_pulldown_resistor_is_not_reversed() -> None:
    parts = [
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
        {
            "id": "r2",
            "kind": "resistor",
            "name": "R2",
            "value": 10000,
            "pins": {"a": "e24", "b": "e26"},
        },
    ]
    wires = [
        {"id": "w1", "from": "uno-1:D13", "to": "e14", "color": "amber"},
        {"id": "w2", "from": "e18", "to": "e20", "color": "amber"},
        {"id": "w3", "from": "e22", "to": "uno-1:GND1", "color": "black"},
        {"id": "w4", "from": "e14", "to": "e24", "color": "red"},
        {"id": "w5", "from": "e26", "to": "uno-1:GND2", "color": "black"},
    ]
    result = analyze_project(make_project(parts=parts, wires=wires, power=True))
    assert result["warnings"] == []
    assert result["status"] == "ok"
    assert result["leds"][0]["on"] is True


def test_series_leds_without_resistor_flagged() -> None:
    parts = [
        {
            "id": "d1",
            "kind": "led",
            "name": "D1",
            "color": "red",
            "pins": {"anode": "e10", "cathode": "e12"},
        },
        {
            "id": "d2",
            "kind": "led",
            "name": "D2",
            "color": "green",
            "pins": {"anode": "e14", "cathode": "e16"},
        },
    ]
    wires = [
        {"id": "w1", "from": "uno-1:5V", "to": "e10", "color": "red"},
        {"id": "w2", "from": "e12", "to": "e14", "color": "amber"},
        {"id": "w3", "from": "e16", "to": "uno-1:GND1", "color": "black"},
    ]
    result = analyze_project(make_project(parts=parts, wires=wires, power=False))
    no_resistor = [w for w in result["warnings"] if w["code"] == "led_no_resistor"]
    assert {w["part_id"] for w in no_resistor} == {"d1", "d2"}
