import copy
import json
from pathlib import Path

import pytest

from padstack_server.circuit import analyze_project
from padstack_server.lessons import LESSON_IDS
from padstack_server.store import ProjectStore, ProjectValidationError


def make_project(
    lesson,
    parts=None,
    wires=None,
    power=False,
    outputs=None,
):
    return {
        "version": 1,
        "id": "lesson-test",
        "name": "Lesson Test",
        "mode": "learn" if lesson else "lab",
        "lesson": lesson,
        "created_at": "2026-12-29T00:00:00Z",
        "updated_at": "2026-12-29T00:00:00Z",
        "revision": 1,
        "boards": [
            {
                "id": "uno-1",
                "template": "arduino-uno-r3",
                "position": [-7.2, 0, 1.8],
                "rotation": [0, 0.28, 0],
            }
        ],
        "parts": copy.deepcopy(parts or []),
        "wires": copy.deepcopy(wires or []),
        "bench": {
            "power": power,
            "outputs": copy.deepcopy(outputs or {}),
        },
        "attachments": [],
        "notes": [],
    }


def resistor(part_id, value, pin_a, pin_b, name=None):
    return {
        "id": part_id,
        "kind": "resistor",
        "name": name or part_id.upper(),
        "value": value,
        "pins": {"a": pin_a, "b": pin_b},
    }


def led(part_id, anode, cathode, color="red", name=None):
    return {
        "id": part_id,
        "kind": "led",
        "name": name or part_id.upper(),
        "color": color,
        "pins": {"anode": anode, "cathode": cathode},
    }


def wire(wire_id, start, end):
    return {"id": wire_id, "from": start, "to": end, "color": "amber"}


def steps_by_id(result):
    return {step["id"]: step for step in result["lesson"]["steps"]}


def active_hint(result):
    for step in result["lesson"]["steps"]:
        if not step["done"]:
            return step["hint"]
    return ""


# Blink reference circuit, matching the existing Phase 1 check.
def blink_parts():
    return [
        resistor("r1", 220, "e14", "e18", "R1"),
        led("d1", "e20", "e22", "red", "D1"),
    ]


def blink_wires():
    return [
        wire("w1", "uno-1:D13", "e14"),
        wire("w2", "e18", "e20"),
        wire("w3", "e22", "uno-1:GND1"),
    ]


def test_blink_lesson_output_identical():
    project = make_project(
        "blink-uno",
        parts=blink_parts(),
        wires=blink_wires(),
        power=True,
        outputs={"D13": "high"},
    )
    result = analyze_project(project)
    expected = {
        "id": "blink-uno",
        "complete": True,
        "steps": [
            {
                "id": "resistor",
                "title": "Place a resistor",
                "done": True,
                "hint": "Which part limits the current? Add a resistor between 100 and 1000 ohms.",
            },
            {
                "id": "led",
                "title": "Place an LED",
                "done": True,
                "hint": "Which part should light up? Add an LED to the breadboard.",
            },
            {
                "id": "d13_to_resistor",
                "title": "Wire D13 to the resistor",
                "done": True,
                "hint": "Where should the signal from D13 go? Connect D13 to one resistor pin.",
            },
            {
                "id": "resistor_to_led",
                "title": "Wire the resistor to the LED",
                "done": True,
                "hint": "Which LED pin must current enter? Join the other resistor pin to the LED anode.",
            },
            {
                "id": "led_to_gnd",
                "title": "Wire the LED to ground",
                "done": True,
                "hint": "Where must the current return? Connect the LED cathode to a GND pin.",
            },
            {
                "id": "power_and_current",
                "title": "Power the LED",
                "done": True,
                "hint": "Is the bench power on, and does the LED draw 5 to 25 mA? Turn power on and check.",
            },
        ],
    }
    assert result["lesson"] == expected
    assert json.dumps(result["lesson"], ensure_ascii=False) == json.dumps(
        expected, ensure_ascii=False
    )
    assert list(result["lesson"]) == ["id", "complete", "steps"]


def test_blink_power_off_keeps_blink_progress():
    project = make_project(
        "blink-uno",
        parts=blink_parts(),
        wires=blink_wires(),
        power=False,
        outputs={"D13": "high"},
    )
    result = analyze_project(project)
    assert result["lesson"]["complete"] is False
    assert [step["done"] for step in result["lesson"]["steps"]] == [
        True,
        True,
        True,
        True,
        True,
        False,
    ]


def test_blank_and_null_lesson_return_no_lesson():
    assert analyze_project({})["lesson"] is None
    assert analyze_project({"lesson": None})["lesson"] is None
    assert analyze_project(make_project(None))["lesson"] is None
    assert analyze_project(make_project("unknown-lesson"))["lesson"] is None
    assert analyze_project({"lesson": {"id": "blink-uno"}})["lesson"] is None


@pytest.mark.parametrize(
    "lesson_id",
    ["blink-uno", "ohms-law", "series-resistors", "parallel-resistors", "led-current"],
)
def test_analyze_project_never_raises_with_missing_sections(lesson_id):
    result = analyze_project({"lesson": lesson_id})
    assert result["lesson"] is not None
    assert result["lesson"]["id"] == lesson_id
    assert result["lesson"]["complete"] is False
    assert all(step["done"] is False for step in result["lesson"]["steps"])

    malformed = analyze_project(
        {
            "lesson": lesson_id,
            "parts": None,
            "wires": "nope",
            "boards": [{"id": "uno-1", "template": "nope"}],
            "bench": {"power": True, "outputs": {}},
        }
    )
    assert malformed["lesson"]["id"] == lesson_id
    assert malformed["lesson"]["complete"] is False


@pytest.mark.parametrize(
    "lesson_id,title",
    [
        ("ohms-law", "Ohm's law"),
        ("series-resistors", "Series resistors"),
        ("parallel-resistors", "Parallel resistors"),
        ("led-current", "LED current"),
    ],
)
def test_dc_lessons_have_metadata_and_steps(lesson_id, title):
    result = analyze_project(make_project(lesson_id))
    lesson = result["lesson"]
    assert lesson["id"] == lesson_id
    assert lesson["title"] == title
    assert isinstance(lesson["summary"], str) and lesson["summary"]
    assert 4 <= len(lesson["steps"]) <= 6
    assert lesson["complete"] is False
    assert len({step["id"] for step in lesson["steps"]}) == len(lesson["steps"])
    for step in lesson["steps"]:
        assert set(step) == {"id", "title", "done", "hint"}
        assert step["title"]
        assert step["hint"]
        assert "?" in step["hint"]


def test_ohms_law_full_circuit_completes():
    parts = [resistor("rx", 220, "e14", "e18", "R10")]
    wires = [
        wire("w1", "uno-1:5V", "e14"),
        wire("w2", "e18", "uno-1:GND1"),
    ]
    result = analyze_project(make_project("ohms-law", parts, wires, power=True))
    assert result["status"] == "ok"
    lesson = result["lesson"]
    assert lesson["complete"] is True
    assert all(step["done"] for step in lesson["steps"])
    reading = result["resistors"][0]
    assert reading["part_id"] == "rx"
    assert reading["current_ma"] == pytest.approx(5.0 / 220 * 1000, rel=0.05)
    assert reading["voltage_drop_v"] == pytest.approx(5.0, abs=0.25)


def test_ohms_law_partial_wiring_fails_specific_step():
    parts = [resistor("rx", 220, "e14", "e18", "R10")]
    placed = analyze_project(make_project("ohms-law", parts))
    steps = steps_by_id(placed)
    assert steps["resistor"]["done"] is True
    assert steps["wire_5v"]["done"] is False
    assert placed["lesson"]["complete"] is False
    assert "5V" in steps["wire_5v"]["hint"]

    on_5v = analyze_project(
        make_project("ohms-law", parts, [wire("w1", "uno-1:5V", "e14")])
    )
    steps = steps_by_id(on_5v)
    assert steps["wire_5v"]["done"] is True
    assert steps["wire_gnd"]["done"] is False
    assert "GND" in steps["wire_gnd"]["hint"]

    wired = analyze_project(
        make_project(
            "ohms-law",
            parts,
            [
                wire("w1", "uno-1:5V", "e14"),
                wire("w2", "e18", "uno-1:GND2"),
            ],
        )
    )
    steps = steps_by_id(wired)
    assert steps["wire_5v"]["done"] is True
    assert steps["wire_gnd"]["done"] is True
    assert steps["power"]["done"] is False
    assert steps["check_current"]["done"] is False
    assert "I = V / R" in steps["check_current"]["hint"]
    assert "5V" in steps["check_current"]["hint"]
    assert "GND" in steps["check_current"]["hint"]
    assert wired["lesson"]["complete"] is False


def test_ohms_law_extreme_resistor_overcurrent_fails_check():
    parts = [resistor("rx", 1, "e14", "e18", "R10")]
    wires = [
        wire("w1", "uno-1:5V", "e14"),
        wire("w2", "e18", "uno-1:GND1"),
    ]
    result = analyze_project(make_project("ohms-law", parts, wires, power=True))
    assert result["status"] == "error"
    assert any(w["code"] == "supply_overcurrent" for w in result["warnings"])
    steps = steps_by_id(result)
    assert steps["power"]["done"] is True
    assert steps["check_current"]["done"] is False
    assert result["lesson"]["complete"] is False
    assert "I = V / R" in steps["check_current"]["hint"]


def series_parts():
    return [
        resistor("ra", 220, "e14", "e18", "R1"),
        resistor("rb", 1000, "e22", "e26", "R2"),
    ]


def series_wires():
    return [
        wire("w1", "uno-1:5V", "e14"),
        wire("w2", "e18", "e22"),
        wire("w3", "e26", "uno-1:GND1"),
    ]


def test_series_resistors_full_circuit_completes():
    result = analyze_project(
        make_project(
            "series-resistors", series_parts(), series_wires(), power=True
        )
    )
    assert result["status"] == "ok"
    assert result["lesson"]["complete"] is True
    assert all(step["done"] for step in result["lesson"]["steps"])
    first, second = result["resistors"]
    expected_ma = 5.0 / (220 + 1000) * 1000
    assert first["current_ma"] > 0
    assert second["current_ma"] > 0
    assert first["current_ma"] == pytest.approx(second["current_ma"], rel=0.05)
    assert first["current_ma"] == pytest.approx(expected_ma, rel=0.05)
    assert second["current_ma"] == pytest.approx(expected_ma, rel=0.05)


def test_series_resistors_partial_wiring_fails_specific_step():
    parts = series_parts()
    one = analyze_project(make_project("series-resistors", parts[:1]))
    steps = steps_by_id(one)
    assert steps["resistors"]["done"] is False
    assert "two resistors" in steps["resistors"]["hint"]

    joined = analyze_project(
        make_project(
            "series-resistors",
            parts,
            [wire("w1", "uno-1:5V", "e14"), wire("w2", "e18", "e22")],
        )
    )
    steps = steps_by_id(joined)
    assert steps["resistors"]["done"] is True
    assert steps["wire_5v"]["done"] is True
    assert steps["join"]["done"] is True
    assert steps["wire_gnd"]["done"] is False
    assert "GND" in steps["wire_gnd"]["hint"]
    assert joined["lesson"]["complete"] is False

    wired = analyze_project(
        make_project("series-resistors", parts, series_wires(), power=False)
    )
    steps = steps_by_id(wired)
    assert steps["wire_gnd"]["done"] is True
    assert steps["power"]["done"] is False
    assert steps["check_current"]["done"] is False
    assert "R total = R1 + R2" in steps["check_current"]["hint"]
    assert "5V" in steps["check_current"]["hint"]
    assert "GND" in steps["check_current"]["hint"]
    assert wired["lesson"]["complete"] is False


def test_series_resistors_extreme_values_fail_check():
    parts = [
        resistor("ra", 1, "e14", "e18", "R1"),
        resistor("rb", 1, "e22", "e26", "R2"),
    ]
    result = analyze_project(
        make_project("series-resistors", parts, series_wires(), power=True)
    )
    assert result["status"] == "error"
    assert steps_by_id(result)["check_current"]["done"] is False
    assert result["lesson"]["complete"] is False


def parallel_parts():
    return [
        resistor("ra", 220, "e14", "e18", "R1"),
        resistor("rb", 1000, "e22", "e26", "R2"),
    ]


def parallel_wires():
    return [
        wire("w1", "uno-1:5V", "e14"),
        wire("w2", "e18", "uno-1:GND1"),
        wire("w3", "uno-1:5V", "e22"),
        wire("w4", "e26", "uno-1:GND1"),
    ]


def test_parallel_resistors_full_circuit_completes():
    result = analyze_project(
        make_project(
            "parallel-resistors", parallel_parts(), parallel_wires(), power=True
        )
    )
    assert result["status"] == "ok"
    assert result["lesson"]["complete"] is True
    assert all(step["done"] for step in result["lesson"]["steps"])
    first, second = result["resistors"]
    expected_total = 5.0 * (1.0 / 220 + 1.0 / 1000) * 1000
    for reading in (first, second):
        assert reading["voltage_drop_v"] == pytest.approx(5.0, abs=0.25)
        assert reading["current_ma"] > 0
    assert (
        first["current_ma"] + second["current_ma"]
        == pytest.approx(expected_total, rel=0.05)
    )
    assert result["supply"]["current_ma"] == pytest.approx(
        first["current_ma"] + second["current_ma"], abs=0.05
    )


def test_parallel_resistors_partial_wiring_fails_specific_step():
    parts = parallel_parts()
    one_branch = analyze_project(
        make_project(
            "parallel-resistors",
            parts,
            [wire("w1", "uno-1:5V", "e14"), wire("w2", "e18", "uno-1:GND1")],
            power=True,
        )
    )
    steps = steps_by_id(one_branch)
    assert steps["resistors"]["done"] is True
    assert steps["wire_parallel"]["done"] is False
    assert "5V" in steps["wire_parallel"]["hint"]
    assert "GND" in steps["wire_parallel"]["hint"]
    assert steps["drops"]["done"] is False
    assert steps["total"]["done"] is False
    assert one_branch["lesson"]["complete"] is False

    wired = analyze_project(
        make_project(
            "parallel-resistors", parts, parallel_wires(), power=False
        )
    )
    steps = steps_by_id(wired)
    assert steps["wire_parallel"]["done"] is True
    assert steps["power"]["done"] is False
    assert steps["drops"]["done"] is False
    assert steps["total"]["done"] is False
    assert "1 / R1 + 1 / R2" in steps["total"]["hint"]
    assert wired["lesson"]["complete"] is False


def test_parallel_resistors_extreme_values_fail_check():
    parts = [
        resistor("ra", 1, "e14", "e18", "R1"),
        resistor("rb", 1, "e22", "e26", "R2"),
    ]
    result = analyze_project(
        make_project("parallel-resistors", parts, parallel_wires(), power=True)
    )
    assert result["status"] == "error"
    assert steps_by_id(result)["total"]["done"] is False
    assert result["lesson"]["complete"] is False


def led_parts(resistor_value=220):
    return [
        resistor("ra", resistor_value, "e14", "e18", "R1"),
        led("led-a", "e22", "e26", "red", "D1"),
    ]


def led_wires():
    return [
        wire("w1", "uno-1:5V", "e14"),
        wire("w2", "e18", "e22"),
        wire("w3", "e26", "uno-1:GND1"),
    ]


def test_led_current_full_circuit_completes():
    result = analyze_project(
        make_project("led-current", led_parts(), led_wires(), power=True)
    )
    assert result["status"] == "ok"
    assert result["lesson"]["complete"] is True
    assert all(step["done"] for step in result["lesson"]["steps"])
    reading = result["leds"][0]
    assert reading["part_id"] == "led-a"
    assert reading["on"] is True
    assert 5.0 <= reading["current_ma"] <= 25.0


def test_led_current_partial_wiring_fails_specific_step():
    parts = led_parts()
    placed = analyze_project(make_project("led-current", parts))
    steps = steps_by_id(placed)
    assert steps["resistor"]["done"] is True
    assert steps["led"]["done"] is True
    assert steps["wire_5v"]["done"] is False
    assert placed["lesson"]["complete"] is False

    chain = analyze_project(
        make_project(
            "led-current",
            parts,
            [wire("w1", "uno-1:5V", "e14"), wire("w2", "e18", "e22")],
            power=False,
        )
    )
    steps = steps_by_id(chain)
    assert steps["wire_5v"]["done"] is True
    assert steps["resistor_to_led"]["done"] is True
    assert steps["led_to_gnd"]["done"] is False
    assert "cathode" in steps["led_to_gnd"]["hint"]
    assert "GND" in steps["led_to_gnd"]["hint"]
    assert chain["lesson"]["complete"] is False


def test_led_current_large_resistor_is_dim_and_fails_check():
    result = analyze_project(
        make_project("led-current", led_parts(1000), led_wires(), power=True)
    )
    steps = steps_by_id(result)
    assert all(step["done"] for step in result["lesson"]["steps"][:5])
    assert steps["power_and_current"]["done"] is False
    assert result["lesson"]["complete"] is False
    assert result["leds"][0]["on"] is True
    assert result["leds"][0]["current_ma"] < 5.0
    hint = steps["power_and_current"]["hint"]
    assert "(V - Vf) / R" in hint
    assert "5 to 25 mA" in hint
    assert "resistor" in hint


def test_led_current_small_resistor_overcurrent_fails_check():
    result = analyze_project(
        make_project("led-current", led_parts(10), led_wires(), power=True)
    )
    assert result["status"] == "error"
    assert any(w["code"] == "led_overcurrent" for w in result["warnings"])
    steps = steps_by_id(result)
    assert steps["power_and_current"]["done"] is False
    assert result["lesson"]["complete"] is False
    assert "A resistor limits the LED current" in steps["power_and_current"]["hint"]


def test_store_accepts_lesson_ids_and_rejects_unknown(tmp_path: Path):
    store = ProjectStore(tmp_path / "data")
    project = store.create_project(template="blank")
    for lesson_id in (*LESSON_IDS, None):
        project["lesson"] = lesson_id
        saved = store.save_project(project["id"], project)
        assert saved["lesson"] == lesson_id
        project = saved

    project["lesson"] = "not-a-lesson"
    with pytest.raises(ProjectValidationError):
        store.save_project(project["id"], project)
    stored = store.get_project(project["id"])
    assert stored["lesson"] is None
