"""Board templates: pins, supplies and logic levels.

The Uno keeps its pin names here and its positions in ``uno_r3.json``. Every
other board is one JSON file that the web bench reads too.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, TypedDict


class SupplyPin(TypedDict):
    voltage: float
    resistance: float


class BoardTemplate(TypedDict):
    id: str
    name: str
    top_pins: tuple[str, ...]
    bottom_pins: tuple[str, ...]
    pins: tuple[str, ...]
    gnd_pins: frozenset[str]
    supply_pins: dict[str, SupplyPin]
    # Pins a sketch can drive, in header order.
    output_pins: tuple[str, ...]
    # Pins that read a signal but cannot drive one.
    input_pins: frozenset[str]
    # Pins the board needs for itself, such as the ESP32 flash bus.
    reserved_pins: frozenset[str]
    default_output: str
    logic_v: float
    drive_ohms: float


ARDUINO_UNO_R3_TOP_PINS: tuple[str, ...] = (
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

ARDUINO_UNO_R3_BOTTOM_PINS: tuple[str, ...] = (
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

ARDUINO_UNO_R3_PINS: tuple[str, ...] = (
    ARDUINO_UNO_R3_TOP_PINS + ARDUINO_UNO_R3_BOTTOM_PINS
)

ARDUINO_UNO_R3_GND_PINS: frozenset[str] = frozenset({"GND1", "GND2", "GND3"})

ARDUINO_UNO_R3_SUPPLY_PINS: dict[str, SupplyPin] = {
    "5V": {"voltage": 5.0, "resistance": 0.1},
    "3V3": {"voltage": 3.3, "resistance": 0.2},
}

ARDUINO_UNO_R3: BoardTemplate = {
    "id": "arduino-uno-r3",
    "name": "Arduino Uno R3",
    "top_pins": ARDUINO_UNO_R3_TOP_PINS,
    "bottom_pins": ARDUINO_UNO_R3_BOTTOM_PINS,
    "pins": ARDUINO_UNO_R3_PINS,
    "gnd_pins": ARDUINO_UNO_R3_GND_PINS,
    "supply_pins": ARDUINO_UNO_R3_SUPPLY_PINS,
    "output_pins": tuple(f"D{n}" for n in range(2, 14)),
    "input_pins": frozenset(),
    "reserved_pins": frozenset(),
    "default_output": "D13",
    "logic_v": 5.0,
    "drive_ohms": 25.0,
}


def _load_board(filename: str) -> tuple[BoardTemplate, str]:
    """Read one board file and return its template and bench instance id."""
    data: dict[str, Any] = json.loads(
        (Path(__file__).parent / filename).read_text(encoding="utf-8")
    )
    rows = {row["side"]: row["pins"] for row in data["rows"]}
    pins = [*rows["top"], *rows["bottom"]]

    def names(use: str) -> list[str]:
        return [pin["name"] for pin in pins if pin["use"] == use]

    template: BoardTemplate = {
        "id": data["id"],
        "name": data["name"],
        "top_pins": tuple(pin["name"] for pin in rows["top"]),
        "bottom_pins": tuple(pin["name"] for pin in rows["bottom"]),
        "pins": tuple(pin["name"] for pin in pins),
        "gnd_pins": frozenset(names("gnd")),
        "supply_pins": {
            pin["name"]: {"voltage": pin["voltage"], "resistance": pin["resistance"]}
            for pin in pins
            if pin["use"] == "supply"
        },
        "output_pins": tuple(names("gpio")),
        "input_pins": frozenset(names("input")),
        "reserved_pins": frozenset(names("reserved")),
        "default_output": data["default_output"],
        "logic_v": float(data["logic_v"]),
        "drive_ohms": float(data["drive_ohms"]),
    }
    return template, data["instance"]


RASPBERRY_PI_PICO, _PICO_INSTANCE = _load_board("raspberry_pi_pico.json")
ESP32_DEVKITC_V4, _ESP32_INSTANCE = _load_board("esp32_devkitc_v4.json")
ESP32_DEVKIT_V1, _ESP32_V1_INSTANCE = _load_board("esp32_devkit_v1.json")
ARDUINO_NANO, _NANO_INSTANCE = _load_board("arduino_nano.json")
XIAO_ESP32S3, _XIAO_INSTANCE = _load_board("xiao_esp32s3.json")
LILYGO_T_DISPLAY_S3_AMOLED, _TDISPLAY_INSTANCE = _load_board("lilygo_t_display_s3_amoled.json")
ESP32_S3_N16R8, _S3_INSTANCE = _load_board("esp32_s3_n16r8.json")

BOARD_TEMPLATES: dict[str, BoardTemplate] = {
    ARDUINO_UNO_R3["id"]: ARDUINO_UNO_R3,
    RASPBERRY_PI_PICO["id"]: RASPBERRY_PI_PICO,
    ESP32_DEVKITC_V4["id"]: ESP32_DEVKITC_V4,
    ESP32_DEVKIT_V1["id"]: ESP32_DEVKIT_V1,
    ARDUINO_NANO["id"]: ARDUINO_NANO,
    XIAO_ESP32S3["id"]: XIAO_ESP32S3,
    LILYGO_T_DISPLAY_S3_AMOLED["id"]: LILYGO_T_DISPLAY_S3_AMOLED,
    ESP32_S3_N16R8["id"]: ESP32_S3_N16R8,
}

# The bench id of each board. The web bench uses the same ids.
BOARD_INSTANCES: dict[str, str] = {
    ARDUINO_UNO_R3["id"]: "uno-1",
    RASPBERRY_PI_PICO["id"]: _PICO_INSTANCE,
    ESP32_DEVKITC_V4["id"]: _ESP32_INSTANCE,
    ESP32_DEVKIT_V1["id"]: _ESP32_V1_INSTANCE,
    ARDUINO_NANO["id"]: _NANO_INSTANCE,
    XIAO_ESP32S3["id"]: _XIAO_INSTANCE,
    LILYGO_T_DISPLAY_S3_AMOLED["id"]: _TDISPLAY_INSTANCE,
    ESP32_S3_N16R8["id"]: _S3_INSTANCE,
}


class BoardNotSupported(Exception):
    """A tool that only knows the Uno was asked to work on another board."""


def project_board(project: Any) -> BoardTemplate | None:
    """Return the template of the first known board in a project."""
    boards = project.get("boards") if isinstance(project, dict) else None
    for entry in boards if isinstance(boards, list) else []:
        template_id = entry.get("template") if isinstance(entry, dict) else None
        if isinstance(template_id, str) and template_id in BOARD_TEMPLATES:
            return BOARD_TEMPLATES[template_id]
    return None


def require_uno(project: Any, tool: str) -> None:
    """Stop before an Uno file is made for a different board."""
    board = project_board(project)
    if board is not None and board["id"] != ARDUINO_UNO_R3["id"]:
        raise BoardNotSupported(
            f"{tool} works with the Arduino Uno R3 only so far. "
            f"This project uses the {board['name']}."
        )


def pin_anchor(board_id: str, pin: str) -> str:
    """Return the anchor string for one board pin."""
    return f"{board_id}:{pin}"


def pin_anchors(board_id: str, template_id: str) -> tuple[str, ...]:
    """Return every pin anchor for a board of the given template."""
    template = BOARD_TEMPLATES.get(template_id)
    if template is None:
        return ()
    return tuple(pin_anchor(board_id, pin) for pin in template["pins"])
