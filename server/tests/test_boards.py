"""Boards other than the Uno: pins, 3.3 V limits and the tools that refuse them."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import kassiter_server
from kassiter_server.boards import (
    BOARD_INSTANCES,
    BOARD_TEMPLATES,
    ARDUINO_NANO,
    ESP32_DEVKITC_V4,
    ESP32_DEVKIT_V1,
    ESP32_S3_N16R8,
    LILYGO_T_DISPLAY_S3_AMOLED,
    RASPBERRY_PI_PICO,
    XIAO_ESP32S3,
    BoardNotSupported,
)
from kassiter_server.circuit import analyze_project
from kassiter_server.config import Settings
from kassiter_server.firmware_compile import BOARD_TARGETS, compile_firmware
from kassiter_server.hardware import build_expected
from kassiter_server.main import create_app
from kassiter_server.mechanical import derive_board
from kassiter_server.pcb import build_board_spec
from kassiter_server.readiness import assess_project
from kassiter_server.store import ProjectStore, ProjectValidationError

DATA = Path(kassiter_server.__file__).parent
NANO = "arduino-nano"
PICO = "raspberry-pi-pico"
ESP32 = "esp32-devkitc-v4"
ESP32_V1 = "esp32-devkit-v1"
XIAO = "xiao-esp32s3"
LILYGO = "lilygo-t-display-s3-amoled"
S3N16R8 = "esp32-s3-n16r8"
NEW_BOARDS = (PICO, ESP32, ESP32_V1, XIAO, LILYGO, S3N16R8)

# Pin 1 to 40, from the KiCad symbol MCU_Module:RaspberryPi_Pico.
PICO_PINOUT = (
    "GP0 GP1 GND GP2 GP3 GP4 GP5 GND GP6 GP7 GP8 GP9 GND GP10 GP11 GP12 GP13 GND GP14 GP15 "
    "GP16 GP17 GND GP18 GP19 GP20 GP21 GND GP22 RUN GP26 GP27 AGND GP28 ADC_VREF 3V3 3V3_EN "
    "GND VSYS VBUS"
).split()
# J2 then J3, from Espressif's ESP32-DevKitC V4 user guide.
ESP32_J2 = "3V3 EN VP VN IO34 IO35 IO32 IO33 IO25 IO26 IO27 IO14 IO12 GND IO13 D2 D3 CMD 5V".split()
ESP32_J3 = "GND IO23 IO22 TX RX IO21 GND IO19 IO18 IO5 IO17 IO16 IO4 IO0 IO2 IO15 D1 D0 CLK".split()
# Both rows from the antenna end to the USB end, from the CIRCUITSTATE and ESPboards
# DOIT ESP32 DevKit V1 pinout diagrams.
ESP32_V1_TOP = "EN VP VN D34 D35 D32 D33 D25 D26 D27 D14 D12 D13 GND VIN".split()
ESP32_V1_BOTTOM = "D23 D22 TX0 RX0 D21 D19 D18 D5 TX2 RX2 D4 D2 D15 GND 3V3".split()


def _rows(filename: str) -> dict:
    data = json.loads((DATA / filename).read_text(encoding="utf-8"))
    return {row["side"]: row for row in data["rows"]}


def _plain(pins) -> list[str]:
    return ["GND" if pin["name"].startswith("GND") else pin["name"] for pin in pins]


def _project(board: str, *, supply: str | None = None, pin: str | None = None, **extra):
    """A resistor and red LED from one board pin to ground."""
    ref = BOARD_INSTANCES[board]
    source = supply or pin or BOARD_TEMPLATES[board]["default_output"]
    return {
        "id": "p1",
        "name": "Bench",
        "revision": 1,
        "boards": [{"id": ref, "template": board}],
        "parts": [
            {"id": "r1", "kind": "resistor", "name": "R1", "value": 220, "pins": {"a": "a1", "b": "a5"}},
            {"id": "d1", "kind": "led", "name": "D1", "color": "red", "pins": {"anode": "b5", "cathode": "b8"}},
        ],
        "wires": [
            {"id": "w1", "from": f"{ref}:{source}", "to": "c1"},
            {"id": "w2", "from": "c8", "to": f"{ref}:GND1"},
        ],
        "bench": {"power": True, "outputs": {} if supply else {source: "high"}},
        **extra,
    }


def _codes(project) -> list[str]:
    return [item["code"] for item in analyze_project(project)["warnings"]]


def test_pico_pinout_follows_the_board_numbering() -> None:
    rows = _rows("raspberry_pi_pico.json")
    assert _plain(rows["bottom"]["pins"]) == PICO_PINOUT[:20]
    assert _plain(rows["top"]["pins"]) == PICO_PINOUT[20:]
    # Pins 1 and 40 sit at the USB end, 17.78 mm apart.
    first = rows["bottom"]
    last = rows["top"]
    assert last["x_mm"] + 19 * last["step_mm"] == pytest.approx(first["x_mm"])
    assert last["y_mm"] - first["y_mm"] == pytest.approx(17.78)


def test_esp32_pinout_follows_the_espressif_guide() -> None:
    rows = _rows("esp32_devkitc_v4.json")
    assert _plain(rows["top"]["pins"]) == ESP32_J2
    assert _plain(rows["bottom"]["pins"]) == ESP32_J3
    assert rows["top"]["y_mm"] - rows["bottom"]["y_mm"] == pytest.approx(25.4)


def test_esp32_devkit_v1_pinout_follows_the_doit_diagrams() -> None:
    rows = _rows("esp32_devkit_v1.json")
    assert _plain(rows["top"]["pins"]) == ESP32_V1_TOP
    assert _plain(rows["bottom"]["pins"]) == ESP32_V1_BOTTOM
    assert rows["top"]["y_mm"] - rows["bottom"]["y_mm"] == pytest.approx(25.4)
    assert rows["top"]["step_mm"] == pytest.approx(-2.54)
    # 15 pins per row, 14 gaps.
    assert rows["top"]["x_mm"] + 14 * rows["top"]["step_mm"] == pytest.approx(
        rows["bottom"]["x_mm"] + 14 * rows["bottom"]["step_mm"]
    )


@pytest.mark.parametrize("board", list(BOARD_TEMPLATES))
def test_templates_are_consistent(board: str) -> None:
    template = BOARD_TEMPLATES[board]
    pins = template["pins"]
    assert len(set(pins)) == len(pins)
    assert template["default_output"] in template["output_pins"]
    groups = [
        set(template["gnd_pins"]),
        set(template["supply_pins"]),
        set(template["output_pins"]),
        set(template["input_pins"]),
        set(template["reserved_pins"]),
    ]
    assert set().union(*groups) <= set(pins)
    assert sum(len(group) for group in groups) == len(set().union(*groups))


@pytest.mark.parametrize("board", NEW_BOARDS)
def test_output_pin_lights_an_led_at_3v3(board: str) -> None:
    result = analyze_project(_project(board))
    pin = BOARD_TEMPLATES[board]["default_output"]
    assert result["status"] == "ok"
    assert result["leds"][0]["on"]
    # (3.3 V - 2.0 V) over 220 ohm, the pin and the LED: well under the Uno's 13 mA.
    assert 4.0 < result["leds"][0]["current_ma"] < 6.5
    assert result["supply"]["output_currents_ma"][pin] == pytest.approx(
        result["leds"][0]["current_ma"], abs=0.01
    )


def test_uno_reading_did_not_change() -> None:
    result = analyze_project(_project("arduino-uno-r3"))
    assert result["leds"][0]["current_ma"] == pytest.approx(12.96, abs=0.01)
    assert result["supply"]["d13_current_ma"] == pytest.approx(12.96, abs=0.01)


@pytest.mark.parametrize(
    ("board", "rail", "pin"),
    [
        (PICO, "VBUS", "GP2"),
        (ESP32, "5V", "IO34"),
        (ESP32_V1, "VIN", "D34"),
        (XIAO, "5V", "D0"),
        (LILYGO, "VBUS1", "GPIO1"),
        (S3N16R8, "5V", "GPIO4"),
    ],
)
@pytest.mark.parametrize("power", [True, False])
def test_5v_wired_to_a_3v3_pin_is_an_error(board: str, rail: str, pin: str, power: bool) -> None:
    ref = BOARD_INSTANCES[board]
    project = _project(board)
    project["bench"]["power"] = power
    project["wires"].append({"id": "w3", "from": f"{ref}:{rail}", "to": f"{ref}:{pin}"})
    found = [w for w in analyze_project(project)["warnings"] if w["code"] == "pin_overvoltage"]
    assert len(found) == 1
    assert found[0]["severity"] == "error"
    assert pin in found[0]["message"] and "3.3 V" in found[0]["message"]


def test_5v_through_a_resistor_is_caught_but_a_divider_passes() -> None:
    project = {
        "boards": [{"id": "pico-1", "template": PICO}],
        "parts": [
            {"id": "r1", "kind": "resistor", "name": "R1", "value": 10000, "pins": {"a": "a1", "b": "a5"}}
        ],
        "wires": [
            {"id": "w1", "from": "pico-1:VBUS", "to": "b1"},
            {"id": "w2", "from": "b5", "to": "pico-1:GP2"},
        ],
        "bench": {"power": True, "outputs": {}},
    }
    assert "pin_overvoltage" in _codes(project)
    project["parts"].append(
        {"id": "r2", "kind": "resistor", "name": "R2", "value": 15000, "pins": {"a": "c5", "b": "c9"}}
    )
    project["wires"].append({"id": "w3", "from": "b9", "to": "pico-1:GND1"})
    assert "pin_overvoltage" not in _codes(project)


def test_uno_pins_accept_5v() -> None:
    project = _project("arduino-uno-r3", supply="5V")
    project["wires"].append({"id": "w3", "from": "uno-1:A0", "to": "d1"})
    assert "pin_overvoltage" not in _codes(project)


def test_flash_pins_are_refused() -> None:
    codes = _codes(_project(ESP32, pin="CMD"))
    assert "reserved_pin" in codes
    assert "reserved_pin" not in _codes(_project(ESP32))


def test_input_only_pins_cannot_drive() -> None:
    assert not analyze_project(_project(ESP32, pin="IO34"))["leds"][0]["on"]


@pytest.mark.parametrize("board", NEW_BOARDS)
def test_probe_expects_3v3_on_a_high_output(board: str) -> None:
    pin = BOARD_TEMPLATES[board]["default_output"]
    nets = build_expected(_project(board))
    match = next(item for item in nets if pin in item["aliases"])
    assert match["millivolts"] == 3300.0


@pytest.mark.parametrize("board", NEW_BOARDS)
def test_uno_only_tools_refuse_other_boards(board: str) -> None:
    project = _project(board, firmware={"entry": "main.ino", "files": []})
    with pytest.raises(BoardNotSupported, match=BOARD_TEMPLATES[board]["name"]):
        derive_board(project)
    if board in ("esp32-devkitc-v4", "esp32-devkit-v1"):
        assert build_board_spec(project)["template"] == "esp32-carrier"
    else:
        with pytest.raises(BoardNotSupported, match=BOARD_TEMPLATES[board]["name"]):
            build_board_spec(project)


def test_store_creates_each_board(tmp_path: Path) -> None:
    store = ProjectStore(tmp_path)
    for board, ref in BOARD_INSTANCES.items():
        project = store.create_project(template="blank", board=board)
        assert project["boards"][0]["id"] == ref
        assert project["boards"][0]["template"] == board
        digits = "".join(c for c in BOARD_TEMPLATES[board]["default_output"] if c.isdigit())
        assert f"LED_PIN = {digits};" in project["firmware"]["files"][0]["content"]
        report = assess_project(project, compile_fn=lambda _: {"ok": True, "bytes": 1})
        firmware = next(item for item in report["checks"] if item["id"] == "firmware")
        assert firmware["severity"] == "ok"
    with pytest.raises(ProjectValidationError):
        store.create_project(template="blank", board="arduino-mega")
    with pytest.raises(ProjectValidationError):
        store.create_project(template="blink-uno", board=PICO)


def test_api_answers_409_instead_of_an_uno_file(tmp_path: Path) -> None:
    client = TestClient(create_app(Settings(data_dir=tmp_path / "data", web_dist=tmp_path / "none")), base_url="http://127.0.0.1:8768")
    made = client.post("/api/projects", json={"template": "blank", "board": PICO})
    assert made.status_code == 201 or made.status_code == 200
    base = f"/api/projects/{made.json()['id']}"
    for path in (
        "/pcb",
        "/pcb/tscircuit.tsx",
        "/pcb/fit-check.svg",
        "/pcb/export/gerbers",
        "/mechanical",
        "/mechanical/enclosure.replicator.json",
        "/mechanical/enclosure/check",
    ):
        answer = client.get(base + path)
        assert answer.status_code == 409, path
        assert answer.json()["error"] == "board_not_supported"
    compiled = client.post(base + "/firmware/compile")
    if compiled.status_code != 200:
        assert compiled.json()["error"] != "board_not_supported"


# Both rows from the USB end, from the Arduino Nano full pinout A000005 (30/06/2021).
NANO_TOP = "D12 D11 D10 D9 D8 D7 D6 D5 D4 D3 D2 GND RESET2 D0 D1".split()
NANO_BOTTOM = "D13 3V3 AREF A0 A1 A2 A3 A4 A5 A6 A7 5V RESET1 GND VIN".split()


def test_nano_pin_rows_match_the_arduino_pinout() -> None:
    rows = _rows("arduino_nano.json")
    assert _plain(rows["top"]["pins"]) == NANO_TOP
    assert _plain(rows["bottom"]["pins"]) == NANO_BOTTOM
    template = BOARD_TEMPLATES[NANO]
    assert len(template["pins"]) == 30
    assert BOARD_INSTANCES[NANO] == "nano-1"
    assert template["default_output"] == "D13"
    assert template["logic_v"] == 5.0
    assert set(template["input_pins"]) == {"A6", "A7"}
    assert template["supply_pins"]["5V"] == {"voltage": 5.0, "resistance": 0.1}


def test_nano_runs_at_5v_and_refuses_uno_only_tools() -> None:
    project = _project(NANO)
    result = analyze_project(project)
    assert result["status"] == "ok"
    assert result["leds"][0]["on"]
    assert result["leds"][0]["current_ma"] == pytest.approx(12.96, abs=0.01)
    with pytest.raises(BoardNotSupported, match="Arduino Nano"):
        derive_board(project)
    with pytest.raises(BoardNotSupported, match="Arduino Nano"):
        build_board_spec(project)
    assert not analyze_project(_project(NANO, pin="A6"))["leds"][0]["on"]


def test_nano_compiles_with_the_nano_target() -> None:
    from kassiter_server.firmware_compile import BOARD_TARGETS

    target = BOARD_TARGETS[NANO]
    assert target.fqbn == "arduino:avr:nano"
    assert target.outputs == (".hex",)
    assert target.core == "arduino:avr"


# Rows read from the Seeed XIAO ESP32S3 front pinout image and wiki pin map.
XIAO_TOP = "D6 D5 D4 D3 D2 D1 D0".split()
XIAO_BOTTOM = "D7 D8 D9 D10 3V3 GND1 5V".split()
# Rows read from the LilyGo T-Display-S3-AMOLED pinout diagram (2 x 14 header).
LILYGO_TOP = (
    "GPIO16 VBUS1 VBUS2 GND1 GPIO15 GPIO14 GPIO13 GPIO12 GPIO11 GPIO10 "
    "GPIO3 GPIO2 GPIO1 3V3_1"
).split()
LILYGO_BOTTOM = (
    "GPIO39 3V3_2 3V3_3 GND2 GND3 GPIO40 GPIO41 GPIO42 GPIO43 GPIO44 GPIO45 "
    "GPIO46 GND4 GND5"
).split()
# Rows read from the Lonely Binary Learn ESP32-S3 Gold Edition net-list pinout, L22..L1
# and R22..R1 order from the USB end to the antenna end.
S3N16R8_TOP = (
    "GND1 5V GPIO14 GPIO13 GPIO12 GPIO11 GPIO10 GPIO9 GPIO46 GPIO3 GPIO8 "
    "GPIO18 GPIO17 GPIO16 GPIO15 GPIO7 GPIO6 GPIO5 GPIO4 RST 3V3_2 3V3_1"
).split()
S3N16R8_BOTTOM = (
    "GND2 GND3 GPIO19 GPIO20 GPIO21 GPIO47 GPIO48 GPIO45 GPIO0 GPIO35 GPIO36 "
    "GPIO37 GPIO38 GPIO39 GPIO40 GPIO41 GPIO42 GPIO2 GPIO1 GPIO44 GPIO43 GND4"
).split()


def _names(pins) -> list[str]:
    return [pin["name"] for pin in pins]


def test_s3_board_pin_rows_match_published_pinouts() -> None:
    xiao = _rows("xiao_esp32s3.json")
    assert _names(xiao["top"]["pins"]) == XIAO_TOP
    assert _names(xiao["bottom"]["pins"]) == XIAO_BOTTOM
    assert _names(_rows("lilygo_t_display_s3_amoled.json")["top"]["pins"]) == LILYGO_TOP
    assert _names(_rows("lilygo_t_display_s3_amoled.json")["bottom"]["pins"]) == LILYGO_BOTTOM
    assert _names(_rows("esp32_s3_n16r8.json")["top"]["pins"]) == S3N16R8_TOP
    assert _names(_rows("esp32_s3_n16r8.json")["bottom"]["pins"]) == S3N16R8_BOTTOM
    assert len(BOARD_TEMPLATES[XIAO]["pins"]) == 14
    assert len(BOARD_TEMPLATES[LILYGO]["pins"]) == 28
    assert len(BOARD_TEMPLATES[S3N16R8]["pins"]) == 44
    assert BOARD_INSTANCES[XIAO] == "xiao-1"
    assert BOARD_INSTANCES[LILYGO] == "tdisplay-1"
    assert BOARD_INSTANCES[S3N16R8] == "s3-1"
    assert BOARD_TEMPLATES[XIAO]["default_output"] == "D0"
    assert BOARD_TEMPLATES[LILYGO]["default_output"] == "GPIO1"
    assert BOARD_TEMPLATES[S3N16R8]["default_output"] == "GPIO4"
    assert set(BOARD_TEMPLATES[LILYGO]["supply_pins"]) == {
        "VBUS1", "VBUS2", "3V3_1", "3V3_2", "3V3_3",
    }
    assert set(BOARD_TEMPLATES[S3N16R8]["reserved_pins"]) == {
        "GPIO35", "GPIO36", "GPIO37",
    }
    assert "GPIO35" not in BOARD_TEMPLATES[S3N16R8]["output_pins"]
    assert BOARD_TEMPLATES[S3N16R8]["logic_v"] == 3.3
    assert BOARD_TEMPLATES[LILYGO]["logic_v"] == 3.3
    assert BOARD_TEMPLATES[XIAO]["logic_v"] == 3.3


def test_s3_psram_pins_are_reserved() -> None:
    codes = _codes(_project(S3N16R8, pin="GPIO35"))
    assert "reserved_pin" in codes
    assert "reserved_pin" not in _codes(_project(S3N16R8))


def test_s3_compile_targets() -> None:
    assert BOARD_TARGETS[XIAO].fqbn == "esp32:esp32:XIAO_ESP32S3"
    s3_fqbn = (
        "esp32:esp32:esp32s3:CDCOnBoot=cdc,FlashMode=qio,FlashSize=16M,"
        "PartitionScheme=app3M_fat9M_16MB,PSRAM=opi"
    )
    assert BOARD_TARGETS[LILYGO].fqbn == s3_fqbn
    assert BOARD_TARGETS[S3N16R8].fqbn == s3_fqbn
    for board in (XIAO, LILYGO, S3N16R8):
        assert BOARD_TARGETS[board].core == "esp32:esp32"
        assert BOARD_TARGETS[board].outputs == (".bin", ".bootloader.bin", ".partitions.bin")


def test_s3_board_default_sketches_are_consistent() -> None:
    store = ProjectStore(Path(__import__("tempfile").mkdtemp()))
    for board, pin in ((XIAO, 0), (LILYGO, 1), (S3N16R8, 4)):
        project = store.create_project(template="blank", board=board)
        sketch = project["firmware"]["files"][0]["content"]
        assert f"LED_PIN = {pin};" in sketch
        report = assess_project(project, compile_fn=lambda _: {"ok": True, "bytes": 1})
        firmware = next(item for item in report["checks"] if item["id"] == "firmware")
        assert firmware["severity"] == "ok"
