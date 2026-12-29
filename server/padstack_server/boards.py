"""Board template data for Padstack Phase 1."""

from __future__ import annotations

from typing import TypedDict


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
}

BOARD_TEMPLATES: dict[str, BoardTemplate] = {
    ARDUINO_UNO_R3["id"]: ARDUINO_UNO_R3,
}


def pin_anchor(board_id: str, pin: str) -> str:
    """Return the anchor string for one board pin."""
    return f"{board_id}:{pin}"


def pin_anchors(board_id: str, template_id: str) -> tuple[str, ...]:
    """Return every pin anchor for a board of the given template."""
    template = BOARD_TEMPLATES.get(template_id)
    if template is None:
        return ()
    return tuple(pin_anchor(board_id, pin) for pin in template["pins"])
