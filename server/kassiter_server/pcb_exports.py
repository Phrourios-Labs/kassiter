"""BOM and placement CSV exports for Uno shields and ESP32 carrier boards.

Both functions are pure and deterministic, with LF line endings, a trailing
newline and RFC 4180 field quoting.
"""

from __future__ import annotations

from typing import Any, Iterable

from .circuit import (
    format_buzzer_voltage,
    format_capacitance_nf,
    format_electrolytic_value,
)

BOM_HEADER: tuple[str, ...] = (
    "Ref",
    "Value",
    "Footprint",
    "Quantity",
    "Note",
)
PLACEMENT_HEADER: tuple[str, ...] = (
    "Ref",
    "Value",
    "Package",
    "PosX",
    "PosY",
    "Rot",
    "Side",
)
HEADER_FOOTPRINT = "2.54mm pin header"


def _is_carrier(spec: dict[str, Any]) -> bool:
    template = spec.get("template")
    if template == "esp32-carrier":
        return True
    if template is None:
        return isinstance(spec.get("module"), dict)
    return False


def _plain_number(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number.is_integer():
        return str(int(number))
    return f"{number:g}"


def _part_value(part: dict[str, Any]) -> str:
    kind = str(part.get("kind", ""))
    if kind == "resistor":
        return f"{_plain_number(part.get('value', 0))} ohm"
    if kind == "led":
        color = part.get("color")
        if color is None or color == "":
            color = part.get("value", "")
        return f"{color} LED"
    if kind == "button":
        return "pushbutton"
    if kind == "capacitor":
        raw_cap = part.get("capacitance_nf")
        if raw_cap is None and isinstance(part.get("value"), (int, float)) and not isinstance(part.get("value"), bool):
            raw_cap = part["value"]
        if raw_cap is not None:
            try:
                return format_capacitance_nf(float(raw_cap))
            except (TypeError, ValueError):
                pass
    if kind == "electrolytic":
        if (
            part.get("capacitance_uf") is not None
            and part.get("voltage") is not None
        ):
            try:
                return format_electrolytic_value(
                    float(part["capacitance_uf"]), float(part["voltage"])
                )
            except (TypeError, ValueError):
                pass
    if kind == "diode":
        model = part.get("model")
        if model is not None and model != "":
            return str(model)
    if kind == "buzzer":
        raw_rated = part.get("rated_v")
        if raw_rated is None and isinstance(part.get("value"), (int, float)) and not isinstance(part.get("value"), bool):
            raw_rated = part["value"]
        if raw_rated is not None:
            try:
                return format_buzzer_voltage(float(raw_rated))
            except (TypeError, ValueError):
                pass
    value = part.get("value")
    return "" if value is None else str(value)


def _header_value(header: dict[str, Any]) -> str:
    pin_count = _plain_number(header.get("pin_count", 0))
    return f"1x{pin_count} female header"


def _csv_field(value: Any) -> str:
    text = "" if value is None else str(value)
    if any(char in text for char in ',"\n\r'):
        return '"' + text.replace('"', '""') + '"'
    return text


def _csv_text(rows: Iterable[Iterable[Any]]) -> str:
    lines = [",".join(_csv_field(field) for field in row) for row in rows]
    return "".join(line + "\n" for line in lines)


def _position(value: Any, half_extent: float) -> str:
    try:
        number = float(value) + half_extent
    except (TypeError, ValueError):
        number = half_extent
    if abs(number) < 0.0005:
        number = 0.0
    return f"{number:.3f}"


def _rotation(value: Any) -> str:
    try:
        return str(int(round(float(value))))
    except (TypeError, ValueError):
        return "0"


def bom_csv(spec: dict[str, Any]) -> str:
    """Return the bill of materials CSV for a carrier or shield spec."""
    carrier = _is_carrier(spec)
    rows: list[list[Any]] = [list(BOM_HEADER)]
    for part in spec.get("parts", []):
        if not isinstance(part, dict):
            continue
        rows.append(
            [
                part.get("ref", ""),
                _part_value(part),
                part.get("footprint", ""),
                1,
                "through-hole",
            ]
        )
    note = "module socket" if carrier else "board header"
    for header in spec.get("headers", []):
        if not isinstance(header, dict):
            continue
        rows.append(
            [
                header.get("id", ""),
                _header_value(header),
                HEADER_FOOTPRINT,
                1,
                note,
            ]
        )
    if carrier:
        module = spec.get("module")
        module_name = module.get("name", "") if isinstance(module, dict) else ""
        rows.append(
            [
                "U1",
                module_name,
                "module socket",
                1,
                "plugs into M1 and M2",
            ]
        )
    return _csv_text(rows)


def placement_csv(spec: dict[str, Any]) -> str:
    """Return the placement CSV, with positions from the board lower-left."""
    half_w = float(spec["width_mm"]) / 2.0
    half_h = float(spec["height_mm"]) / 2.0
    rows: list[list[Any]] = [list(PLACEMENT_HEADER)]
    for part in spec.get("parts", []):
        if not isinstance(part, dict):
            continue
        rows.append(
            [
                part.get("ref", ""),
                _part_value(part),
                part.get("footprint", ""),
                _position(part.get("x_mm", 0.0), half_w),
                _position(part.get("y_mm", 0.0), half_h),
                _rotation(part.get("rotation_deg", 0)),
                "top",
            ]
        )
    for header in spec.get("headers", []):
        if not isinstance(header, dict):
            continue
        rows.append(
            [
                header.get("id", ""),
                _header_value(header),
                HEADER_FOOTPRINT,
                _position(header.get("x_mm", 0.0), half_w),
                _position(header.get("y_mm", 0.0), half_h),
                _rotation(header.get("rotation_deg", 0)),
                "top",
            ]
        )
    return _csv_text(rows)
