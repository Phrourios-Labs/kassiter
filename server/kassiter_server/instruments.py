"""Virtual multimeter and probe calculator built on the DC solver."""

from __future__ import annotations

import math
import re
from typing import Any

from . import breadboards
from .circuit import BUTTON_CLOSED_OHMS, analyze_project, build_nets

MODES = ("voltage", "current", "resistance", "continuity", "power")
MODE_UNITS = {
    "voltage": "V",
    "current": "mA",
    "resistance": "Ω",
    "continuity": "bool",
    "power": "mW",
}
CONTINUITY_OHMS = 20.0
POWERED_REFUSAL = "Turn bench power off to measure resistance or continuity."
SUPPLY_VOLTAGE_ESTIMATE = 5.0
MAX_PARTS = 500
MAX_WIRES = 2000
MAX_BOARDS = 16

_PIN_ANCHOR_RE = re.compile(r"^[a-z0-9-]+:[A-Za-z0-9_+-]+$")
_PART_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


class MeasureError(ValueError):
    """A measurement request is malformed."""


def valid_anchor_syntax(
    anchor: Any, size: str = breadboards.DEFAULT_BREADBOARD
) -> bool:
    if not isinstance(anchor, str):
        return False
    return bool(
        breadboards.hole_match(anchor, size)
        or breadboards.rail_match(anchor, size)
        or _PIN_ANCHOR_RE.fullmatch(anchor)
    )


def validate_request(
    project: Any,
    mode: Any,
    *,
    from_anchor: Any = None,
    to_anchor: Any = None,
    part_id: Any = None,
) -> None:
    if not isinstance(project, dict):
        raise MeasureError("project must be an object.")
    if mode not in MODES:
        raise MeasureError(
            "Unknown mode. Use voltage, current, resistance, continuity or power."
        )
    for key, limit in (("parts", MAX_PARTS), ("wires", MAX_WIRES), ("boards", MAX_BOARDS)):
        value = project.get(key)
        if isinstance(value, list) and len(value) > limit:
            raise MeasureError(f"Project {key} exceeds the limit of {limit}.")
    if mode in ("voltage", "resistance", "continuity"):
        if from_anchor is None or to_anchor is None:
            raise MeasureError(f"Both 'from' and 'to' anchors are required for {mode}.")
        size = breadboards.size_for_project(project)
        if not valid_anchor_syntax(from_anchor, size):
            raise MeasureError(f"Invalid anchor syntax: {from_anchor!r}.")
        if not valid_anchor_syntax(to_anchor, size):
            raise MeasureError(f"Invalid anchor syntax: {to_anchor!r}.")
    else:
        if not isinstance(part_id, str) or not part_id:
            raise MeasureError(f"part_id is required for {mode}.")
        if len(part_id) > 64 or _PART_ID_RE.fullmatch(part_id) is None:
            raise MeasureError(f"Invalid part_id: {part_id!r}.")


def _anchor_label(anchor: str) -> str:
    return anchor.split(":", 1)[1] if ":" in anchor else anchor


def _clean_number(value: float, digits: int = 6) -> float:
    rounded = round(float(value), digits)
    return 0.0 if rounded == 0 else rounded


def _trim(value: float, digits: int = 3) -> str:
    text = f"{value:.{digits}f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def format_voltage(value: float) -> str:
    if not math.isfinite(value) or abs(value) < 0.0005:
        return "0 V"
    if abs(value) < 10:
        return f"{value:.3f} V"
    return f"{value:.2f} V"


def format_ma(ma: float) -> str:
    if not math.isfinite(ma) or abs(ma) < 0.0005:
        return "0 mA"
    return f"{_trim(ma, 3)} mA"


def format_mw(mw: float) -> str:
    if not math.isfinite(mw) or abs(mw) < 0.0005:
        return "0 mW"
    return f"{_trim(mw, 3)} mW"


def format_resistance(ohms: float | None) -> str:
    if ohms is None or not math.isfinite(ohms):
        return "O.L."
    abs_value = abs(ohms)
    if abs_value < 0.0005:
        return "0 Ω"
    if abs_value < 1000:
        return f"{_trim(ohms, 3)} Ω"
    if abs_value < 1_000_000:
        return f"{_trim(ohms / 1000, 3)} kΩ"
    return f"{_trim(ohms / 1_000_000, 3)} MΩ"


def _probe_map(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {probe["anchor"]: probe for probe in result.get("probes", [])}


def _anchor_detail(
    anchor: str, probes: dict[str, dict[str, Any]]
) -> dict[str, Any] | None:
    probe = probes.get(anchor)
    if probe is None:
        return None
    return {
        "anchor": anchor,
        "label": _anchor_label(anchor),
        "net_id": probe["net_id"],
        "net_label": probe["net_label"],
        "kind": probe["kind"],
    }


def _unknown_anchor_reason(anchors: list[str]) -> str:
    if len(anchors) == 1:
        return f"Anchor {anchors[0]} is not in the circuit."
    return f"Anchors {', '.join(anchors)} are not in the circuit."


def _invalid(
    mode: str,
    reason: str,
    *,
    from_detail: dict[str, Any] | None = None,
    to_detail: dict[str, Any] | None = None,
    part: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "mode": mode,
        "valid": False,
        "value": None,
        "unit": MODE_UNITS[mode],
        "display": "No reading",
        "reason": reason,
    }
    if from_detail is not None:
        payload["from"] = from_detail
    if to_detail is not None:
        payload["to"] = to_detail
    if part is not None:
        payload["part"] = part
    return payload


def _measure_voltage(
    project: dict[str, Any], from_anchor: str, to_anchor: str
) -> dict[str, Any]:
    result = analyze_project(project)
    probes = _probe_map(result)
    from_detail = _anchor_detail(from_anchor, probes)
    to_detail = _anchor_detail(to_anchor, probes)
    missing = [anchor for anchor, detail in ((from_anchor, from_detail), (to_anchor, to_detail)) if detail is None]
    if missing:
        return _invalid(
            "voltage",
            _unknown_anchor_reason(missing),
            from_detail=from_detail,
            to_detail=to_detail,
        )
    assert from_detail is not None and to_detail is not None
    from_probe = probes[from_anchor]
    to_probe = probes[to_anchor]
    v_from = float(from_probe["voltage"])
    v_to = float(to_probe["voltage"])
    value = _clean_number(v_from - v_to)
    detail = (
        f"{from_detail['label']} is {format_voltage(v_from)}; "
        f"{to_detail['label']} is {format_voltage(v_to)}."
    )
    if not result.get("powered"):
        detail = f"Bench power is off. {detail}"
    return {
        "mode": "voltage",
        "valid": True,
        "value": value,
        "unit": "V",
        "display": format_voltage(value),
        "detail": detail,
        "from": from_detail,
        "to": to_detail,
    }


def _button_part(project: dict[str, Any], part_id: str) -> dict[str, Any] | None:
    raw_parts = project.get("parts")
    if not isinstance(raw_parts, list):
        return None
    for part in raw_parts:
        if isinstance(part, dict) and part.get("id") == part_id:
            return part
    return None


def _measure_part(project: dict[str, Any], part_id: str, mode: str) -> dict[str, Any]:
    result = analyze_project(project)
    name: str | None = None
    kind: str | None = None
    ma = 0.0
    volts = 0.0
    note = ""

    if part_id == "supply":
        name = "Supply"
        kind = "supply"
        ma = float(result["supply"]["current_ma"])
        volts = SUPPLY_VOLTAGE_ESTIMATE
        note = "Uses 5 V as the supply voltage estimate."
    else:
        resistor = next(
            (item for item in result["resistors"] if item["part_id"] == part_id),
            None,
        )
        led = next((item for item in result["leds"] if item["part_id"] == part_id), None)
        button = next(
            (item for item in result["buttons"] if item["part_id"] == part_id),
            None,
        )
        capacitor = next(
            (
                item
                for item in result.get("capacitors", [])
                if item["part_id"] == part_id
            ),
            None,
        )
        diode = next(
            (item for item in result.get("diodes", []) if item["part_id"] == part_id),
            None,
        )
        buzzer = next(
            (item for item in result.get("buzzers", []) if item["part_id"] == part_id),
            None,
        )
        if resistor is not None:
            name = resistor["name"]
            kind = "resistor"
            ma = float(resistor["current_ma"])
            volts = float(resistor["voltage_drop_v"])
        elif led is not None:
            name = led["name"]
            kind = "led"
            ma = float(led["current_ma"])
            volts = float(led["voltage_drop_v"])
        elif button is not None:
            name = button["name"]
            kind = "button"
            ma = float(result.get("button_currents_ma", {}).get(part_id, 0.0))
            raw = _button_part(project, part_id)
            pins = raw.get("pins") if isinstance(raw, dict) else None
            net_of = result.get("net_of", {})
            if (
                isinstance(pins, dict)
                and pins.get("a") in net_of
                and pins.get("b") in net_of
            ):
                net_a = net_of[pins["a"]]
                net_b = net_of[pins["b"]]
                voltages = result.get("net_voltages", {})
                volts = abs(
                    float(voltages.get(net_a, 0.0))
                    - float(voltages.get(net_b, 0.0))
                )
            if not button["pressed"]:
                note = "The button is open."
            else:
                note = "The button is closed."
        elif capacitor is not None:
            name = capacitor["name"]
            kind = str(capacitor.get("kind", "capacitor"))
            ma = 0.0
            volts = float(capacitor.get("voltage_drop_v", 0.0))
            note = "A capacitor is open at DC, so its current is zero."
            if capacitor.get("reverse"):
                note += " It is reversed."
            if capacitor.get("overvoltage"):
                note += " It is over its voltage rating."
        elif diode is not None:
            name = diode["name"]
            kind = "diode"
            ma = float(diode.get("current_ma", 0.0))
            volts = float(diode.get("voltage_drop_v", 0.0))
            note = "The diode conducts." if diode.get("forward") else "The diode blocks."
        elif buzzer is not None:
            name = buzzer["name"]
            kind = "buzzer"
            ma = float(buzzer.get("current_ma", 0.0))
            volts = float(buzzer.get("voltage_v", 0.0))
            note = "The buzzer is sounding." if buzzer.get("sounding") else "The buzzer is silent."
        else:
            return _invalid(mode, f"Part {part_id} is not in the circuit.")

    assert name is not None and kind is not None
    part_detail = {"id": part_id, "name": name, "kind": kind}
    ma = _clean_number(ma, 3)
    volts = _clean_number(volts, 6)
    power_mw = _clean_number(volts * ma, 3)
    detail_bits: list[str] = []
    if mode == "current":
        if part_id == "supply":
            detail_bits.append(f"Supply current {format_ma(ma)}.")
        else:
            detail_bits.append(f"{name} carries {format_ma(ma)} at {format_voltage(volts)}.")
        if note:
            detail_bits.append(note)
        detail_bits.append(f"Power {format_mw(power_mw)}.")
        return {
            "mode": "current",
            "valid": True,
            "value": ma,
            "unit": "mA",
            "display": format_ma(ma),
            "detail": " ".join(detail_bits),
            "part": part_detail,
            "power_mw": power_mw,
        }
    if part_id == "supply":
        detail_bits.append(
            f"Supply: {format_voltage(volts)} estimate x {format_ma(ma)} = {format_mw(power_mw)}."
        )
    else:
        detail_bits.append(
            f"{name}: {format_voltage(volts)} x {format_ma(ma)} = {format_mw(power_mw)}."
        )
    if note:
        detail_bits.append(note)
    return {
        "mode": "power",
        "valid": True,
        "value": power_mw,
        "unit": "mW",
        "display": format_mw(power_mw),
        "detail": " ".join(detail_bits),
        "part": part_detail,
        "power_mw": power_mw,
    }


def _solve_linear(a: list[list[float]], b: list[float]) -> list[float]:
    n = len(b)
    if n == 0:
        return []
    matrix = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(matrix[r][col]))
        if abs(matrix[pivot][col]) < 1e-20:
            continue
        if pivot != col:
            matrix[col], matrix[pivot] = matrix[pivot], matrix[col]
        pivot_row = matrix[col]
        pivot_value = pivot_row[col]
        for row_index in range(col + 1, n):
            row = matrix[row_index]
            factor = row[col] / pivot_value
            if factor == 0.0:
                continue
            row[col] = 0.0
            for c in range(col + 1, n + 1):
                row[c] -= factor * pivot_row[c]
    solution = [0.0] * n
    for i in range(n - 1, -1, -1):
        pivot_value = matrix[i][i]
        if abs(pivot_value) < 1e-20:
            solution[i] = 0.0
            continue
        total = matrix[i][n]
        for j in range(i + 1, n):
            total -= matrix[i][j] * solution[j]
        solution[i] = total / pivot_value
    return solution


def _passive_edges(
    project: dict[str, Any], net_of: dict[str, str]
) -> tuple[list[tuple[str, str, float]], list[str], list[str]]:
    (
        _nets,
        _net_of,
        _boards,
        _board_order,
        resistors,
        leds,
        buttons,
        _warnings,
    ) = build_nets(project)
    edges: list[tuple[str, str, float]] = []
    parts_used: list[str] = []
    for resistor in resistors:
        a = net_of[resistor["pins"]["a"]]
        b = net_of[resistor["pins"]["b"]]
        edges.append((a, b, float(resistor["value"])))
        parts_used.append(f"{resistor['name']} {format_resistance(float(resistor['value']))}")
    for button in buttons:
        if not button["pressed"]:
            continue
        a = net_of[button["pins"]["a"]]
        b = net_of[button["pins"]["b"]]
        edges.append((a, b, BUTTON_CLOSED_OHMS))
        parts_used.append(f"{button['name']} closed")
    led_names = [str(led["name"]) for led in leds]
    return edges, parts_used, led_names


def _reachable(
    start: str, target: str, edges: list[tuple[str, str, float]]
) -> set[str]:
    adjacency: dict[str, list[str]] = {}
    for a, b, _ohms in edges:
        if a == b:
            continue
        adjacency.setdefault(a, []).append(b)
        adjacency.setdefault(b, []).append(a)
    seen = {start}
    stack = [start]
    while stack:
        node = stack.pop()
        for neighbor in adjacency.get(node, []):
            if neighbor not in seen:
                seen.add(neighbor)
                stack.append(neighbor)
    return seen


def _equivalent_ohms(
    net_from: str,
    net_to: str,
    edges: list[tuple[str, str, float]],
) -> float | None:
    if net_from == net_to:
        return 0.0
    reached = _reachable(net_from, net_to, edges)
    if net_to not in reached:
        return None
    component = sorted(reached)
    unknowns = [node for node in component if node != net_to]
    index = {node: i for i, node in enumerate(unknowns)}
    size = len(unknowns)
    matrix = [[0.0] * size for _ in range(size)]
    rhs = [0.0] * size

    for a, b, ohms in edges:
        if a not in reached or b not in reached or a == b:
            continue
        conductance = 1.0 / ohms
        ia = index.get(a)
        ib = index.get(b)
        if ia is not None:
            matrix[ia][ia] += conductance
            if ib is not None:
                matrix[ia][ib] -= conductance
        if ib is not None:
            matrix[ib][ib] += conductance
            if ia is not None:
                matrix[ib][ia] -= conductance

    if net_from not in index:
        return 0.0
    rhs[index[net_from]] += 1.0
    solution = _solve_linear(matrix, rhs)
    result = solution[index[net_from]]
    if not math.isfinite(result):
        return None
    return max(0.0, result)


def _measure_resistance(
    project: dict[str, Any],
    from_anchor: str,
    to_anchor: str,
    *,
    continuity: bool,
) -> dict[str, Any]:
    mode = "continuity" if continuity else "resistance"
    bench = project.get("bench")
    if isinstance(bench, dict) and bool(bench.get("power")):
        return _invalid(mode, POWERED_REFUSAL)

    result = analyze_project(project)
    probes = _probe_map(result)
    from_detail = _anchor_detail(from_anchor, probes)
    to_detail = _anchor_detail(to_anchor, probes)
    missing = [
        anchor
        for anchor, detail in ((from_anchor, from_detail), (to_anchor, to_detail))
        if detail is None
    ]
    if missing:
        return _invalid(
            mode,
            _unknown_anchor_reason(missing),
            from_detail=from_detail,
            to_detail=to_detail,
        )
    assert from_detail is not None and to_detail is not None
    net_of = result["net_of"]
    net_from = probes[from_anchor]["net_id"]
    net_to = probes[to_anchor]["net_id"]
    edges, parts_used, led_names = _passive_edges(project, net_of)
    led_note = "LEDs are treated as open."
    if led_names:
        led_note = f"LEDs are treated as open ({', '.join(led_names)})."

    if net_from == net_to:
        ohms: float | None = 0.0
        detail = f"Both probes are on net {from_detail['net_label']}. {led_note}"
    else:
        ohms = _equivalent_ohms(net_from, net_to, edges)
        if ohms is None:
            detail = (
                f"No resistor or closed button path between {from_detail['label']} "
                f"and {to_detail['label']}. {led_note}"
            )
        else:
            path_note = (
                f"Passive network: {', '.join(parts_used)}. " if parts_used else ""
            )
            detail = (
                f"{from_detail['label']} to {to_detail['label']}. "
                f"{path_note}1 A test current. {led_note}"
            )

    display = format_resistance(ohms)
    if continuity:
        closed = ohms is not None and ohms <= CONTINUITY_OHMS
        if ohms is None:
            cont_detail = detail
        elif closed:
            cont_detail = f"Closed circuit, {display}. {detail}"
        else:
            cont_detail = f"Open circuit: {display} is above {CONTINUITY_OHMS:g} Ω. {detail}"
        return {
            "mode": "continuity",
            "valid": True,
            "value": closed,
            "unit": "bool",
            "display": display,
            "detail": cont_detail,
            "from": from_detail,
            "to": to_detail,
        }

    payload: dict[str, Any] = {
        "mode": "resistance",
        "valid": True,
        "value": None if ohms is None else _clean_number(ohms),
        "unit": "Ω",
        "display": display,
        "detail": detail,
        "from": from_detail,
        "to": to_detail,
    }
    return payload


def measure(
    project: dict[str, Any],
    mode: str,
    *,
    from_anchor: str | None = None,
    to_anchor: str | None = None,
    part_id: str | None = None,
) -> dict[str, Any]:
    validate_request(
        project,
        mode,
        from_anchor=from_anchor,
        to_anchor=to_anchor,
        part_id=part_id,
    )
    if mode == "voltage":
        assert from_anchor is not None and to_anchor is not None
        return _measure_voltage(project, from_anchor, to_anchor)
    if mode in ("current", "power"):
        assert part_id is not None
        return _measure_part(project, part_id, mode)
    assert from_anchor is not None and to_anchor is not None
    return _measure_resistance(
        project,
        from_anchor,
        to_anchor,
        continuity=mode == "continuity",
    )
