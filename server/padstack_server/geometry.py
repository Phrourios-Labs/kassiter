"""Physical Uno R3 geometry shared by the PCB, casing and 3D bench.

``uno_r3.json`` is the only place that holds board positions. The web
bench imports the same file, so the views cannot drift apart. Coordinates are
in millimetres from the board centre, seen from above with USB on the left:
+x is right and +y is the digital header edge.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .boards import ARDUINO_UNO_R3_BOTTOM_PINS, ARDUINO_UNO_R3_TOP_PINS

UNO_R3: dict[str, Any] = json.loads(
    (Path(__file__).parent / "uno_r3.json").read_text(encoding="utf-8")
)


def _pin_positions() -> dict[str, tuple[float, float]]:
    positions: dict[str, tuple[float, float]] = {}
    for header in UNO_R3["headers"]:
        row = (
            ARDUINO_UNO_R3_TOP_PINS
            if header["y_mm"] > 0
            else ARDUINO_UNO_R3_BOTTOM_PINS
        )
        start = row.index(header["first_pin"])
        for index, name in enumerate(row[start : start + header["pin_count"]]):
            positions[name] = (
                round(header["x_mm"] + index * header["step_mm"], 3),
                float(header["y_mm"]),
            )
    return positions


PIN_POSITIONS_MM: dict[str, tuple[float, float]] = _pin_positions()


def connector_overhang_mm(purpose: str) -> float:
    """How far a connector sticks out past the left board edge."""
    connector = UNO_R3["connectors"][purpose]
    return round(-UNO_R3["width_mm"] / 2.0 - connector["x_min_mm"], 3)
