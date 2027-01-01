"""Pure-Python Phase 1 circuit analysis for Kassiter."""

from __future__ import annotations

import math
import re
from typing import Any

from . import breadboards, lessons
from .boards import BOARD_TEMPLATES, BoardTemplate, pin_anchor
from .modules import MODULES, pin_label

LED_VF: dict[str, float] = {
    "red": 1.8,
    "yellow": 2.0,
    "green": 2.2,
    "blue": 3.0,
    "white": 3.1,
}

LED_SERIES_OHMS = 2.0
DIODE_VF = 0.7
DIODE_SERIES_OHMS = 0.5
DIODE_MODELS: dict[str, dict[str, float]] = {
    "1N4148": {"vf": DIODE_VF, "max_forward_a": 0.2},
    "1N4007": {"vf": DIODE_VF, "max_forward_a": 1.0},
}
BUZZER_OHMS = 150.0
BUZZER_SOUND_RATIO = 0.6
OFF_LED_OHMS = 1e9
BUTTON_CLOSED_OHMS = 1e-4
GMIN = 1e-12
# A pin may sit this far above its logic voltage before the check flags it.
OVERVOLTAGE_MARGIN_V = 0.3
LED_OVERCURRENT_A = 0.030
LED_DIM_A = 0.001
SUPPLY_OVERCURRENT_A = 0.5
ELECTROLYTIC_REVERSE_MARGIN_V = 0.3
ELECTROLYTIC_OVERVOLTAGE_MARGIN_V = 0.01
BUZZER_REVERSE_MARGIN_V = 0.3
BUZZER_OVERVOLTAGE_MARGIN_V = 0.25
MODULE_REVERSE_MARGIN_V = 0.3
MODULE_SUPPLY_MARGIN_V = 0.25
MODULE_LOGIC_MARGIN_V = 0.3

PART_KINDS: tuple[str, ...] = (
    "resistor",
    "led",
    "button",
    "capacitor",
    "electrolytic",
    "diode",
    "buzzer",
)

_PART_ID_RE = re.compile(r"^[a-z0-9-]+$")

_REQUIRED_PINS = {
    "resistor": ("a", "b"),
    "led": ("anode", "cathode"),
    "button": ("a", "b"),
    "capacitor": ("a", "b"),
    "electrolytic": ("plus", "minus"),
    "diode": ("anode", "cathode"),
    "buzzer": ("plus", "minus"),
}

_WARNING_TITLES: dict[str, str] = {
    "unknown_anchor": "Unknown anchor",
    "unknown_part": "Unknown part",
    "invalid_part": "Invalid part",
    "short_5v_gnd": "5V shorted to ground",
    "short_3v3_gnd": "3V3 shorted to ground",
    "supply_short": "Supply shorted to ground",
    "supply_collision": "Supply collision",
    "output_short": "Output shorted",
    "pin_overvoltage": "Too much voltage on a pin",
    "reserved_pin": "Pin used by the board",
    "output_conflict": "Outputs fighting",
    "led_overcurrent": "LED overcurrent",
    "led_dim": "LED is dim",
    "led_reversed": "LED reversed",
    "led_no_resistor": "LED without resistor",
    "supply_overcurrent": "Supply overcurrent",
    "electrolytic_reversed": "Electrolytic capacitor reversed",
    "electrolytic_overvoltage": "Electrolytic capacitor over voltage",
    "diode_overcurrent": "Diode overcurrent",
    "buzzer_reversed": "Buzzer reversed",
    "buzzer_overvoltage": "Buzzer over voltage",
    "module_unpowered": "Module has no power",
    "module_reversed": "Module supply reversed",
    "module_overvoltage": "Module over voltage",
    "module_undervoltage": "Module under voltage",
    "module_logic_overvoltage": "Module logic over voltage",
    "floating_pin": "Floating pin",
    "orphan_wire": "Orphan wire",
    "open_circuit": "Open circuit",
    "missing_power": "No power to circuit",
}

_WARNING_SUGGESTIONS: dict[str, str] = {
    "unknown_anchor": "Use a board pin or breadboard hole that exists, then draw the wire again.",
    "unknown_part": "Use resistors, capacitors, electrolytic capacitors, diodes, buzzers, LEDs or pushbuttons.",
    "invalid_part": "Check the part id, pins and value, then place it again.",
    "short_5v_gnd": "Remove the connection between 5V and ground.",
    "short_3v3_gnd": "Remove the connection between 3V3 and ground.",
    "supply_short": "Remove the connection between the supply pin and ground.",
    "supply_collision": "Separate the 5V and 3V3 rails. Never tie them together.",
    "output_short": "Drive a load through a resistor instead of connecting the output to a rail.",
    "output_conflict": "Set only one output on a net, or give each output its own load.",
    "led_overcurrent": "Add or increase the series resistor, or lower the supply voltage.",
    "led_dim": "Use a smaller series resistor or a higher supply voltage.",
    "led_reversed": "Swap the LED pins or wire its anode toward the driver and cathode toward ground.",
    "led_no_resistor": "Add a series resistor, for example 150 to 330 ohms on 5V.",
    "supply_overcurrent": "Check for a short or too many loads on the supply.",
    "electrolytic_reversed": "Swap the plus and minus pins, or turn the capacitor around on the breadboard.",
    "electrolytic_overvoltage": "Use a capacitor with a higher voltage rating or lower the supply voltage.",
    "diode_overcurrent": "Add or increase the series resistor to limit the diode current.",
    "buzzer_reversed": "Swap the plus and minus pins, or turn the buzzer around on the breadboard.",
    "buzzer_overvoltage": "Use a buzzer with a higher voltage rating or lower the supply voltage.",
    "module_unpowered": "Wire VCC to a board supply or rail and GND to GND.",
    "module_reversed": "Swap the supply leads so VCC goes to the supply and GND goes to ground.",
    "module_overvoltage": "Use a 3.3 V supply or a level regulator for this module.",
    "module_undervoltage": "Power the module from a supply inside its rated range.",
    "module_logic_overvoltage": "Use a level shifter or a 3.3 V driver for this pin.",
    "floating_pin": "Wire the pin to a board pin or another part, or remove the part.",
    "orphan_wire": "Connect the wire to a part or board pin, or delete it.",
    "open_circuit": "Connect the open pin or part to complete the current path.",
    "missing_power": "Wire 5V or 3V3 to the circuit, or set an output high.",
}


def _ma(amps: float) -> float:
    value = round(amps * 1000.0, 3)
    return 0.0 if value == 0 else value


def _volts(value: float) -> float:
    rounded = round(value, 6)
    return 0.0 if abs(rounded) < 1e-9 else rounded


def _plain_number(value: float) -> int | float:
    return int(value) if float(value).is_integer() else float(value)


def _trim_number(value: float) -> str:
    text = f"{float(value):.6f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _format_sig(value: float, digits: int = 3) -> str:
    if value == 0:
        return "0"
    exponent = math.floor(math.log10(abs(value)))
    decimals = max(0, digits - 1 - exponent)
    text = f"{value:.{decimals}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def _is_finite_number(value: Any) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
    )


def format_capacitance_nf(capacitance_nf: float) -> str:
    value = float(capacitance_nf)
    if value < 1000:
        return f"{_trim_number(value)} nF"
    return f"{_format_sig(value / 1000.0)} µF"


def format_capacitance_uf(capacitance_uf: float) -> str:
    return f"{_trim_number(capacitance_uf)} µF"


def format_electrolytic_value(capacitance_uf: float, voltage: float) -> str:
    return (
        f"{format_capacitance_uf(capacitance_uf)} "
        f"{_trim_number(voltage)} V"
    )


def format_buzzer_voltage(rated_v: float) -> str:
    return f"{_trim_number(rated_v)} V"


def _warning(
    code: str,
    severity: str,
    message: str,
    part_id: str | None = None,
    *,
    title: str | None = None,
    suggestion: str | None = None,
    wire_ids: list[str] | None = None,
    net_id: str | None = None,
    anchors: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "code": code,
        "severity": severity,
        "title": title or _WARNING_TITLES.get(code, code.replace("_", " ").capitalize()),
        "message": message,
        "suggestion": (
            suggestion
            if suggestion is not None
            else _WARNING_SUGGESTIONS.get(code, "")
        ),
        "part_id": part_id,
        "wire_ids": list(wire_ids) if wire_ids else [],
        "net_id": net_id,
        "anchors": list(anchors) if anchors else [],
    }


def _anchor_key(
    anchor: Any,
    board_map: dict[str, BoardTemplate],
    module_map: dict[str, dict[str, Any]],
    size: str,
) -> tuple[Any, ...] | None:
    """Return the connectivity group key for a valid anchor, else None."""
    if not isinstance(anchor, str):
        return None
    match = breadboards.hole_match(anchor, size)
    if match is not None:
        row = match.group(1)
        col = int(match.group(2))
        half = "top" if row <= "e" else "bottom"
        return ("hole", half, col)
    match = breadboards.rail_match(anchor, size)
    if match is not None:
        return ("rail", match.group(1))
    if ":" in anchor:
        board_id, _, pin = anchor.partition(":")
        template = board_map.get(board_id)
        if template is not None and pin in template["pins"]:
            if pin in template["gnd_pins"]:
                return ("gnd", board_id)
            return ("pin", board_id, pin)
        module = module_map.get(board_id)
        if module is not None and pin in module["pins"]:
            # All supply pins of a module share one internal node, and all
            # ground pins share another. Wiring two supply pins to different
            # rails therefore merges those rails and trips supply_collision.
            use = module["pins"][pin]["use"]
            if use == "supply":
                return ("module_supply", board_id)
            if use == "gnd":
                return ("module_gnd", board_id)
            return ("module_pin", board_id, pin)
    return None


def _solve_linear(a: list[list[float]], b: list[float]) -> list[float]:
    """Small dense Gaussian elimination with partial pivoting."""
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
    result = [0.0] * n
    for i in range(n - 1, -1, -1):
        pivot_value = matrix[i][i]
        if abs(pivot_value) < 1e-20:
            result[i] = 0.0
            continue
        total = matrix[i][n]
        for j in range(i + 1, n):
            total -= matrix[i][j] * result[j]
        result[i] = total / pivot_value
    return result


def _network_solve(
    resistors: list[dict[str, Any]],
    leds: list[dict[str, Any]],
    buttons: list[dict[str, Any]],
    sources: list[dict[str, Any]],
    ground_net: str | None,
    led_states: list[bool],
    diodes: list[dict[str, Any]] | None = None,
    diode_states: list[bool] | None = None,
    buzzers: list[dict[str, Any]] | None = None,
    open_pairs: list[tuple[str, str]] | None = None,
) -> dict[str, float]:
    diodes = diodes or []
    diode_states = diode_states or [False] * len(diodes)
    buzzers = buzzers or []
    open_pairs = open_pairs or []
    nodes: set[str] = set()
    if ground_net is not None:
        nodes.add(ground_net)
    for resistor in resistors:
        nodes.add(resistor["a"])
        nodes.add(resistor["b"])
    for led in leds:
        nodes.add(led["anode"])
        nodes.add(led["cathode"])
    for diode in diodes:
        nodes.add(diode["anode"])
        nodes.add(diode["cathode"])
    for buzzer in buzzers:
        nodes.add(buzzer["plus"])
        nodes.add(buzzer["minus"])
    for node_a, node_b in open_pairs:
        nodes.add(node_a)
        nodes.add(node_b)
    for button in buttons:
        if button["pressed"]:
            nodes.add(button["a"])
            nodes.add(button["b"])
    for source in sources:
        nodes.add(source["node"])

    unknowns = sorted(node for node in nodes if node != ground_net)
    index = {node: i for i, node in enumerate(unknowns)}
    size = len(unknowns)
    matrix = [[0.0] * size for _ in range(size)]
    rhs = [0.0] * size

    def add_conductance(node_a: str, node_b: str, conductance: float) -> None:
        if node_a == node_b:
            return
        ia = index.get(node_a)
        ib = index.get(node_b)
        if ia is not None:
            matrix[ia][ia] += conductance
            if ib is not None:
                matrix[ia][ib] -= conductance
        if ib is not None:
            matrix[ib][ib] += conductance
            if ia is not None:
                matrix[ib][ia] -= conductance

    for resistor in resistors:
        add_conductance(resistor["a"], resistor["b"], 1.0 / resistor["ohms"])
    for led, is_on in zip(leds, led_states):
        if is_on:
            conductance = 1.0 / LED_SERIES_OHMS
            add_conductance(led["anode"], led["cathode"], conductance)
            ia = index.get(led["anode"])
            ic = index.get(led["cathode"])
            offset = conductance * led["vf"]
            if ia is not None:
                rhs[ia] += offset
            if ic is not None:
                rhs[ic] -= offset
        else:
            add_conductance(led["anode"], led["cathode"], 1.0 / OFF_LED_OHMS)
    for diode, is_on in zip(diodes, diode_states):
        if is_on:
            conductance = 1.0 / diode["series_ohms"]
            add_conductance(diode["anode"], diode["cathode"], conductance)
            ia = index.get(diode["anode"])
            ic = index.get(diode["cathode"])
            offset = conductance * diode["vf"]
            if ia is not None:
                rhs[ia] += offset
            if ic is not None:
                rhs[ic] -= offset
        else:
            add_conductance(diode["anode"], diode["cathode"], 1.0 / OFF_LED_OHMS)
    for buzzer in buzzers:
        add_conductance(buzzer["plus"], buzzer["minus"], 1.0 / BUZZER_OHMS)
    for button in buttons:
        if button["pressed"]:
            add_conductance(button["a"], button["b"], 1.0 / BUTTON_CLOSED_OHMS)
    for source in sources:
        conductance = 1.0 / source["resistance"]
        add_conductance(source["node"], ground_net if ground_net is not None else source["node"], conductance)
        node_index = index.get(source["node"])
        if node_index is not None:
            rhs[node_index] += source["voltage"] * conductance
    for i in range(size):
        matrix[i][i] += GMIN

    solution = _solve_linear(matrix, rhs) if size else []
    voltages = {node: 0.0 for node in nodes}
    for node, i in index.items():
        voltages[node] = solution[i]
    return voltages


def _solve_electrical(
    resistors: list[dict[str, Any]],
    leds: list[dict[str, Any]],
    buttons: list[dict[str, Any]],
    sources: list[dict[str, Any]],
    ground_net: str | None,
    diodes: list[dict[str, Any]] | None = None,
    buzzers: list[dict[str, Any]] | None = None,
    open_pairs: list[tuple[str, str]] | None = None,
) -> tuple[dict[str, float], list[bool], list[bool]]:
    diodes = diodes or []
    states = [False] * len(leds)
    diode_states = [False] * len(diodes)
    voltages = _network_solve(
        resistors,
        leds,
        buttons,
        sources,
        ground_net,
        states,
        diodes,
        diode_states,
        buzzers,
        open_pairs,
    )
    for _ in range(80):
        new_states: list[bool] = []
        for led, is_on in zip(leds, states):
            vdiff = voltages[led["anode"]] - voltages[led["cathode"]]
            if is_on:
                current = (vdiff - led["vf"]) / LED_SERIES_OHMS
                new_states.append(current > 1e-9)
            else:
                new_states.append(vdiff > led["vf"] + 1e-9)
        new_diode_states: list[bool] = []
        for diode, is_on in zip(diodes, diode_states):
            vdiff = voltages[diode["anode"]] - voltages[diode["cathode"]]
            if is_on:
                current = (vdiff - diode["vf"]) / diode["series_ohms"]
                new_diode_states.append(current > 1e-9)
            else:
                new_diode_states.append(vdiff > diode["vf"] + 1e-9)
        if new_states == states and new_diode_states == diode_states:
            break
        states = new_states
        diode_states = new_diode_states
        voltages = _network_solve(
            resistors,
            leds,
            buttons,
            sources,
            ground_net,
            states,
            diodes,
            diode_states,
            buzzers,
            open_pairs,
        )
    return voltages, states, diode_states


def build_nets_full(
    project: dict[str, Any],
) -> tuple[
    list[dict[str, Any]],
    dict[str, str],
    dict[str, BoardTemplate],
    list[str],
    dict[str, list[dict[str, Any]]],
    list[dict[str, Any]],
]:
    """Build nets and every parsed part kind. Returns warnings alongside them."""
    warnings: list[dict[str, Any]] = []
    size = breadboards.size_for_project(project)

    board_map: dict[str, BoardTemplate] = {}
    board_order: list[str] = []
    raw_boards = project.get("boards")
    if isinstance(raw_boards, list):
        for board in raw_boards:
            if not isinstance(board, dict):
                continue
            board_id = board.get("id")
            template_id = board.get("template")
            if not isinstance(board_id, str) or not isinstance(template_id, str):
                continue
            template = BOARD_TEMPLATES.get(template_id)
            if template is None or board_id in board_map:
                continue
            board_map[board_id] = template
            board_order.append(board_id)

    modules_parsed: list[dict[str, Any]] = []
    module_map: dict[str, dict[str, Any]] = {}
    raw_modules = project.get("modules")
    if isinstance(raw_modules, list):
        for entry in raw_modules:
            if not isinstance(entry, dict):
                continue
            module_id = entry.get("id")
            template_id = entry.get("template")
            if not isinstance(module_id, str) or _PART_ID_RE.fullmatch(module_id) is None:
                continue
            if not isinstance(template_id, str):
                continue
            template = MODULES.get(template_id)
            if template is None:
                continue
            if module_id in board_map or module_id in module_map:
                continue
            parsed_module = {
                "module_id": module_id,
                "template_id": template_id,
                "template": template,
                "pins": {pin["name"]: pin for pin in template["pins"]},
                "pin_order": [pin["name"] for pin in template["pins"]],
            }
            module_map[module_id] = parsed_module
            modules_parsed.append(parsed_module)

    anchors: set[str] = set()
    for board_id in board_order:
        for pin in board_map[board_id]["pins"]:
            anchors.add(pin_anchor(board_id, pin))

    parent: dict[str, str] = {}

    def find(anchor: str) -> str:
        parent.setdefault(anchor, anchor)
        root = anchor
        while parent[root] != root:
            root = parent[root]
        while parent[anchor] != root:
            parent[anchor], anchor = root, parent[anchor]
        return root

    def union(a: str, b: str) -> None:
        root_a = find(a)
        root_b = find(b)
        if root_a != root_b:
            parent[root_b] = root_a

    wire_pairs: list[tuple[str, str]] = []
    raw_wires = project.get("wires")
    if isinstance(raw_wires, list):
        for wire in raw_wires:
            if not isinstance(wire, dict):
                warnings.append(
                    _warning("unknown_anchor", "warning", "A wire is malformed and was skipped.")
                )
                continue
            wire_id = wire.get("id")
            start = wire.get("from")
            end = wire.get("to")
            if (
                _anchor_key(start, board_map, module_map, size) is None
                or _anchor_key(end, board_map, module_map, size) is None
            ):
                bad = [
                    str(value)
                    for value in (start, end)
                    if _anchor_key(value, board_map, module_map, size) is None
                ]
                label = wire_id if isinstance(wire_id, str) else "?"
                warnings.append(
                    _warning(
                        "unknown_anchor",
                        "warning",
                        f"Wire {label} uses unknown anchor {', '.join(bad)} and was skipped.",
                        wire_ids=[wire_id] if isinstance(wire_id, str) else [],
                    )
                )
                continue
            anchors.add(start)
            anchors.add(end)
            wire_pairs.append((start, end))

    parsed: dict[str, list[dict[str, Any]]] = {kind: [] for kind in PART_KINDS}
    parsed["modules"] = modules_parsed
    seen_ids: set[str] = set()
    raw_parts = project.get("parts")
    if isinstance(raw_parts, list):
        for part in raw_parts:
            if not isinstance(part, dict):
                warnings.append(_warning("invalid_part", "warning", "A part entry is malformed."))
                continue
            part_id = part.get("id")
            name_hint = part_id if isinstance(part_id, str) else None
            if not isinstance(part_id, str) or _PART_ID_RE.fullmatch(part_id) is None:
                warnings.append(
                    _warning(
                        "invalid_part",
                        "warning",
                        "A part has an invalid id and was skipped.",
                        name_hint,
                    )
                )
                continue
            if part_id in seen_ids:
                warnings.append(
                    _warning(
                        "invalid_part",
                        "warning",
                        f"Part id {part_id} is duplicated and was skipped.",
                        part_id,
                    )
                )
                continue
            seen_ids.add(part_id)

            kind = part.get("kind")
            if kind not in _REQUIRED_PINS:
                code = "unknown_part" if isinstance(kind, str) else "invalid_part"
                warnings.append(
                    _warning(
                        code,
                        "warning",
                        f"Part {part_id} has unknown kind {kind!r} and was skipped.",
                        part_id,
                    )
                )
                continue

            pins = part.get("pins")
            required = _REQUIRED_PINS[kind]
            if not isinstance(pins, dict) or any(
                not isinstance(pins.get(pin_name), str) for pin_name in required
            ):
                warnings.append(
                    _warning(
                        "invalid_part",
                        "warning",
                        f"Part {part_id} is missing required pins and was skipped.",
                        part_id,
                    )
                )
                continue

            invalid_reason = None
            fields: dict[str, Any] = {}
            if kind == "resistor":
                raw_value = part.get("value")
                if not _is_finite_number(raw_value) or not (
                    1 <= float(raw_value) <= 10_000_000
                ):
                    invalid_reason = "resistor value must be 1 to 10000000 ohms"
                else:
                    fields["value"] = float(raw_value)
            elif kind == "led":
                raw_color = part.get("color")
                if raw_color not in LED_VF:
                    invalid_reason = "LED color is invalid"
                else:
                    fields["color"] = raw_color
            elif kind == "button":
                raw_pressed = part.get("pressed", False)
                if not isinstance(raw_pressed, bool):
                    invalid_reason = "button pressed must be a boolean"
                else:
                    fields["pressed"] = raw_pressed
            elif kind == "capacitor":
                raw_cap = part.get("capacitance_nf")
                if not _is_finite_number(raw_cap) or not (
                    0.1 <= float(raw_cap) <= 10_000_000
                ):
                    invalid_reason = "capacitor capacitance_nf must be 0.1 to 10000000"
                else:
                    fields["capacitance_nf"] = float(raw_cap)
            elif kind == "electrolytic":
                raw_cap = part.get("capacitance_uf")
                raw_voltage = part.get("voltage")
                if not _is_finite_number(raw_cap) or not (
                    0.1 <= float(raw_cap) <= 100_000
                ):
                    invalid_reason = "electrolytic capacitance_uf must be 0.1 to 100000"
                elif not _is_finite_number(raw_voltage) or not (
                    1 <= float(raw_voltage) <= 100
                ):
                    invalid_reason = "electrolytic voltage must be 1 to 100"
                else:
                    fields["capacitance_uf"] = float(raw_cap)
                    fields["voltage"] = float(raw_voltage)
            elif kind == "diode":
                raw_model = part.get("model")
                if not isinstance(raw_model, str) or raw_model not in DIODE_MODELS:
                    invalid_reason = "diode model must be 1N4148 or 1N4007"
                else:
                    fields["model"] = raw_model
            else:
                raw_rated = part.get("rated_v")
                if (
                    not _is_finite_number(raw_rated)
                    or float(raw_rated) not in (3.3, 5.0, 12.0)
                ):
                    invalid_reason = "buzzer rated_v must be 3.3, 5 or 12"
                else:
                    fields["rated_v"] = float(raw_rated)

            if invalid_reason is not None:
                warnings.append(
                    _warning(
                        "invalid_part",
                        "warning",
                        f"Part {part_id}: {invalid_reason}; skipped.",
                        part_id,
                    )
                )
                continue

            bad_anchors = [
                str(pins[pin_name])
                for pin_name in required
                if _anchor_key(pins[pin_name], board_map, module_map, size) is None
            ]
            if bad_anchors:
                warnings.append(
                    _warning(
                        "unknown_anchor",
                        "warning",
                        f"Part {part_id} uses unknown anchor {', '.join(bad_anchors)} and was skipped.",
                        part_id,
                    )
                )
                continue

            raw_name = part.get("name")
            name = raw_name if isinstance(raw_name, str) and raw_name else part_id
            for pin_name in required:
                anchors.add(pins[pin_name])
            entry: dict[str, Any] = {
                "part_id": part_id,
                "kind": kind,
                "name": name,
                "pins": {pin_name: pins[pin_name] for pin_name in required},
            }
            entry.update(fields)
            parsed[kind].append(entry)

    for anchor in anchors:
        find(anchor)
    for start, end in wire_pairs:
        union(start, end)

    group_first: dict[tuple[Any, ...], str] = {}
    for anchor in sorted(anchors):
        key = _anchor_key(anchor, board_map, module_map, size)
        if key is None:
            continue
        first = group_first.get(key)
        if first is None:
            group_first[key] = anchor
        else:
            union(first, anchor)

    grouped: dict[str, list[str]] = {}
    for anchor in sorted(anchors):
        grouped.setdefault(find(anchor), []).append(anchor)
    sorted_groups = sorted(grouped.values(), key=lambda group: group[0])

    nets: list[dict[str, Any]] = []
    net_of: dict[str, str] = {}
    for index, group in enumerate(sorted_groups, start=1):
        net_id = f"n{index}"
        nets.append({"id": net_id, "anchors": group})
        for anchor in group:
            net_of[anchor] = net_id

    return (
        nets,
        net_of,
        board_map,
        board_order,
        parsed,
        warnings,
    )


def build_nets(
    project: dict[str, Any],
) -> tuple[
    list[dict[str, Any]],
    dict[str, str],
    dict[str, BoardTemplate],
    list[str],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    """Build nets and the classic three parsed part kinds."""
    (
        nets,
        net_of,
        board_map,
        board_order,
        parsed,
        warnings,
    ) = build_nets_full(project)
    return (
        nets,
        net_of,
        board_map,
        board_order,
        parsed["resistor"],
        parsed["led"],
        parsed["button"],
        warnings,
    )


def _board_pin_info(
    board_map: dict[str, BoardTemplate], board_order: list[str]
) -> dict[str, dict[str, Any]]:
    info: dict[str, dict[str, Any]] = {}
    for board_id in board_order:
        template = board_map[board_id]
        for pin in template["pins"]:
            info[pin_anchor(board_id, pin)] = {
                "board_id": board_id,
                "pin": pin,
                "template": template,
            }
    return info


def _part_entries(
    parsed: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for kind in PART_KINDS:
        for part in parsed.get(kind, []):
            for pin_name, anchor in part["pins"].items():
                entries.append(
                    {
                        "part_id": part["part_id"],
                        "part_name": part["name"],
                        "kind": kind,
                        "pin_name": pin_name,
                        "anchor": anchor,
                    }
                )
    return entries


def _pin_description(entry: dict[str, Any]) -> str:
    if entry["kind"] == "led":
        return f"{entry['part_name']} {entry['pin_name']}"
    return f"{entry['part_name']} pin {entry['pin_name']}"


def _wire_records(
    project: dict[str, Any], net_of: dict[str, str]
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    raw_wires = project.get("wires")
    if not isinstance(raw_wires, list):
        return records
    for wire in raw_wires:
        if not isinstance(wire, dict):
            continue
        start = wire.get("from")
        end = wire.get("to")
        if not isinstance(start, str) or not isinstance(end, str):
            continue
        if start not in net_of or end not in net_of:
            continue
        raw_id = wire.get("id")
        records.append(
            {
                "id": raw_id if isinstance(raw_id, str) else None,
                "from": start,
                "to": end,
                "net_id": net_of[start],
            }
        )
    return records


def _decorate_nets(
    nets: list[dict[str, Any]],
    board_pin_info: dict[str, dict[str, Any]],
    part_entries: list[dict[str, Any]],
    module_pin_entries: list[dict[str, Any]],
    size: str,
) -> tuple[list[dict[str, Any]], dict[str, str], dict[str, str]]:
    descriptions_by_anchor: dict[str, list[str]] = {}
    for entry in part_entries:
        descriptions_by_anchor.setdefault(entry["anchor"], []).append(
            _pin_description(entry)
        )
    for entry in module_pin_entries:
        descriptions_by_anchor.setdefault(entry["anchor"], []).append(
            entry["description"]
        )
    enriched: list[dict[str, Any]] = []
    labels: dict[str, str] = {}
    kinds: dict[str, str] = {}
    for net in nets:
        anchors = net["anchors"]
        supply_names: list[str] = []
        other_names: list[str] = []
        has_ground = False
        for anchor in anchors:
            info = board_pin_info.get(anchor)
            if info is None:
                continue
            pin = info["pin"]
            template = info["template"]
            if pin in template["supply_pins"]:
                if pin not in supply_names:
                    supply_names.append(pin)
            elif pin in template["gnd_pins"]:
                has_ground = True
            elif pin not in other_names:
                other_names.append(pin)
        board_labels = list(supply_names)
        if has_ground:
            board_labels.append("GND")
        board_labels.extend(other_names)
        part_labels: list[str] = []
        for anchor in anchors:
            for description in descriptions_by_anchor.get(anchor, []):
                if description not in part_labels:
                    part_labels.append(description)
        rail_label = None
        for anchor in anchors:
            match = breadboards.rail_match(anchor, size)
            if match is not None:
                rail_label = f"{match.group(1)} rail"
                break
        if board_labels:
            label = " / ".join(board_labels)
        elif rail_label is not None:
            label = rail_label
        elif part_labels:
            label = " / ".join(part_labels)
        elif anchors:
            label = ", ".join(anchors[:2])
            if len(anchors) > 2:
                label = f"{label} +{len(anchors) - 2}"
        else:
            label = net["id"]
        if has_ground:
            kind = "ground"
        elif supply_names:
            kind = "supply"
        elif board_labels:
            kind = "signal"
        else:
            kind = "net"
        enriched.append(
            {
                "id": net["id"],
                "label": label,
                "kind": kind,
                "anchors": list(anchors),
            }
        )
        labels[net["id"]] = label
        kinds[net["id"]] = kind
    return enriched, labels, kinds


def _reachable(
    start: str,
    targets: set[str],
    adjacency: dict[str, list[tuple[str, str | None]]],
    skip_part_id: str | None = None,
    blocked: set[str] | None = None,
) -> bool:
    if start in targets:
        return True
    seen = {start}
    stack = [start]
    while stack:
        node = stack.pop()
        for neighbor, via_part in adjacency.get(node, []):
            if skip_part_id is not None and via_part == skip_part_id:
                continue
            if blocked is not None and neighbor in blocked:
                continue
            if neighbor in targets:
                return True
            if neighbor not in seen:
                seen.add(neighbor)
                stack.append(neighbor)
    return False


def _join_names(names: list[str]) -> str:
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} and {names[1]}"
    return f"{', '.join(names[:-1])} and {names[-1]}"


def _edge_add(
    adjacency: dict[str, list[tuple[str, str | None]]],
    node_a: str,
    node_b: str,
    part_id: str | None,
) -> None:
    if node_a == node_b:
        return
    adjacency.setdefault(node_a, []).append((node_b, part_id))
    adjacency.setdefault(node_b, []).append((node_a, part_id))


def analyze_project(project: dict[str, Any]) -> dict[str, Any]:
    """Analyze a Kassiter project without mutating it."""
    (
        raw_nets,
        net_of,
        board_map,
        board_order,
        parsed,
        warnings,
    ) = build_nets_full(project)
    size = breadboards.size_for_project(project)
    resistors_in = parsed["resistor"]
    leds_in = parsed["led"]
    buttons_in = parsed["button"]
    capacitors_in = parsed["capacitor"]
    electrolytics_in = parsed["electrolytic"]
    diodes_in = parsed["diode"]
    buzzers_in = parsed["buzzer"]

    bench = project.get("bench")
    if not isinstance(bench, dict):
        bench = {}
    powered = bool(bench.get("power"))
    outputs = bench.get("outputs")
    if not isinstance(outputs, dict):
        outputs = {}

    main_board_id = board_order[0] if board_order else None
    main_template = board_map[main_board_id] if main_board_id is not None else None

    board_pin_info = _board_pin_info(board_map, board_order)
    part_entries = _part_entries(parsed)
    part_pin_lookup: dict[str, list[dict[str, Any]]] = {}
    for entry in part_entries:
        part_pin_lookup.setdefault(entry["anchor"], []).append(entry)

    parsed_modules: list[dict[str, Any]] = parsed.get("modules", [])
    module_pin_entries: list[dict[str, Any]] = []
    module_pin_lookup: dict[str, list[dict[str, Any]]] = {}
    for parsed_module in parsed_modules:
        template = parsed_module["template"]
        module_id = parsed_module["module_id"]
        for pin in template["pins"]:
            label = pin_label(pin)
            entry = {
                "module_id": module_id,
                "template_id": parsed_module["template_id"],
                "pin_name": pin["name"],
                "label": label,
                "description": f"{template['short_name']} {label}",
                "anchor": f"{module_id}:{pin['name']}",
            }
            module_pin_entries.append(entry)
            module_pin_lookup.setdefault(entry["anchor"], []).append(entry)

    wire_records = _wire_records(project, net_of)
    net_wires: dict[str, list[str]] = {}
    for record in wire_records:
        wire_id = record["id"]
        if wire_id is None:
            continue
        wire_ids = net_wires.setdefault(record["net_id"], [])
        if wire_id not in wire_ids:
            wire_ids.append(wire_id)

    def wires_for_nets(*node_ids: str) -> list[str]:
        found: list[str] = []
        for node_id in node_ids:
            for wire_id in net_wires.get(node_id, []):
                if wire_id not in found:
                    found.append(wire_id)
        return found

    nets, net_labels, net_kinds = _decorate_nets(
        raw_nets, board_pin_info, part_entries, module_pin_entries, size
    )
    net_by_id = {net["id"]: net for net in nets}

    gnd_nets: set[str] = set()
    main_gnd_net = None
    for board_id in board_order:
        template = board_map[board_id]
        for gnd_pin in sorted(template["gnd_pins"]):
            node = net_of.get(pin_anchor(board_id, gnd_pin))
            if node is not None:
                gnd_nets.add(node)
                if board_id == main_board_id and main_gnd_net is None:
                    main_gnd_net = node

    supply_entries: list[dict[str, Any]] = []
    for board_id in board_order:
        template = board_map[board_id]
        for pin, supply in template["supply_pins"].items():
            anchor = pin_anchor(board_id, pin)
            node = net_of.get(anchor)
            if node is None:
                continue
            supply_entries.append(
                {
                    "board_id": board_id,
                    "pin": pin,
                    "voltage": supply["voltage"],
                    "resistance": supply["resistance"],
                    "anchor": anchor,
                    "net_id": node,
                }
            )
    supply_by_net: dict[str, list[dict[str, Any]]] = {}
    for entry in supply_entries:
        supply_by_net.setdefault(entry["net_id"], []).append(entry)

    output_entries: list[dict[str, Any]] = []
    if main_board_id is not None:
        for pin in main_template["output_pins"] if main_template else ():
            anchor = pin_anchor(main_board_id, pin)
            node = net_of.get(anchor)
            if node is not None:
                output_entries.append(
                    {"pin": pin, "anchor": anchor, "net_id": node}
                )

    resistors: list[dict[str, Any]] = []
    for part in resistors_in:
        resistors.append(
            {
                **part,
                "a": net_of[part["pins"]["a"]],
                "b": net_of[part["pins"]["b"]],
                "ohms": part["value"],
            }
        )
    leds: list[dict[str, Any]] = []
    for part in leds_in:
        leds.append(
            {
                **part,
                "anode": net_of[part["pins"]["anode"]],
                "cathode": net_of[part["pins"]["cathode"]],
                "vf": LED_VF[part["color"]],
            }
        )
    buttons: list[dict[str, Any]] = []
    for part in buttons_in:
        buttons.append(
            {
                **part,
                "a": net_of[part["pins"]["a"]],
                "b": net_of[part["pins"]["b"]],
            }
        )
    capacitors: list[dict[str, Any]] = []
    for part in capacitors_in:
        capacitors.append(
            {
                **part,
                "positive": net_of[part["pins"]["a"]],
                "negative": net_of[part["pins"]["b"]],
            }
        )
    electrolytics: list[dict[str, Any]] = []
    for part in electrolytics_in:
        electrolytics.append(
            {
                **part,
                "positive": net_of[part["pins"]["plus"]],
                "negative": net_of[part["pins"]["minus"]],
            }
        )
    diodes: list[dict[str, Any]] = []
    for part in diodes_in:
        model = part["model"]
        diodes.append(
            {
                **part,
                "anode": net_of[part["pins"]["anode"]],
                "cathode": net_of[part["pins"]["cathode"]],
                "vf": DIODE_MODELS[model]["vf"],
                "series_ohms": DIODE_SERIES_OHMS,
                "max_forward_a": DIODE_MODELS[model]["max_forward_a"],
            }
        )
    buzzers: list[dict[str, Any]] = []
    for part in buzzers_in:
        buzzers.append(
            {
                **part,
                "plus": net_of[part["pins"]["plus"]],
                "minus": net_of[part["pins"]["minus"]],
            }
        )
    open_pairs = [
        (capacitor["positive"], capacitor["negative"])
        for capacitor in capacitors
    ] + [
        (electrolytic["positive"], electrolytic["negative"])
        for electrolytic in electrolytics
    ]

    short = False
    emitted_short: set[tuple[str, str]] = set()
    for entry in supply_entries:
        node = entry["net_id"]
        if node not in gnd_nets:
            continue
        short = True
        pin = entry["pin"]
        if pin == "5V":
            code = "short_5v_gnd"
        elif pin == "3V3":
            code = "short_3v3_gnd"
        else:
            code = "supply_short"
        key = (code, node)
        if key in emitted_short:
            continue
        emitted_short.add(key)
        gnd_anchors = sorted(
            anchor
            for anchor, info in board_pin_info.items()
            if info["pin"] in info["template"]["gnd_pins"]
            and net_of.get(anchor) == node
        )
        warnings.append(
            _warning(
                code,
                "error",
                f"The {pin} pin is shorted to ground.",
                None,
                suggestion=f"Remove the connection between {pin} and ground.",
                wire_ids=net_wires.get(node, []),
                net_id=node,
                anchors=[entry["anchor"], *gnd_anchors],
            )
        )

    for node, entries in supply_by_net.items():
        if len(entries) < 2:
            continue
        voltages = {round(float(entry["voltage"]), 6) for entry in entries}
        if len(voltages) < 2:
            continue
        pins: list[str] = []
        for entry in entries:
            if entry["pin"] not in pins:
                pins.append(entry["pin"])
        if len(pins) >= 2:
            message = f"The {_join_names(pins)} pins are tied together."
        else:
            message = "Two supply rails with different voltages are tied together."
        warnings.append(
            _warning(
                "supply_collision",
                "error",
                message,
                None,
                title="Supply collision",
                suggestion=f"Separate the {_join_names(pins)} rails. Never tie them together.",
                wire_ids=net_wires.get(node, []),
                net_id=node,
                anchors=[entry["anchor"] for entry in entries],
            )
        )

    supply_net_names: dict[str, list[str]] = {}
    for entry in supply_entries:
        names = supply_net_names.setdefault(entry["net_id"], [])
        if entry["pin"] not in names:
            names.append(entry["pin"])

    # Pins wired to a supply above the logic voltage. This holds with bench
    # power off too, because the wiring itself is the fault.
    overvoltage_nets: set[str] = set()
    if main_board_id is not None and main_template is not None:
        limit = main_template["logic_v"] + OVERVOLTAGE_MARGIN_V
        for node, entries in supply_by_net.items():
            if max(entry["voltage"] for entry in entries) > limit:
                overvoltage_nets.add(node)
        for pin in main_template["pins"]:
            if pin not in main_template["reserved_pins"]:
                continue
            anchor = pin_anchor(main_board_id, pin)
            node = net_of.get(anchor)
            if node is None or not net_wires.get(node):
                continue
            warnings.append(
                _warning(
                    "reserved_pin",
                    "error",
                    f"{pin} runs the flash chip on the {main_template['name']}. Using it can stop the board from starting.",
                    None,
                    suggestion=f"Move the wire from {pin} to a free pin such as {main_template['default_output']}.",
                    wire_ids=net_wires.get(node, []),
                    net_id=node,
                    anchors=[anchor],
                )
            )

    def flag_overvoltage(pin: str, node: str, volts: float) -> None:
        assert main_board_id is not None and main_template is not None
        logic = f"{main_template['logic_v']:g} V"
        warnings.append(
            _warning(
                "pin_overvoltage",
                "error",
                f"{pin} gets {_volts(volts):g} V, but {main_template['name']} pins take {logic} at most. This can destroy the board.",
                None,
                suggestion=f"Feed {pin} from 3V3, or bring the signal down to {logic} with a divider or level shifter.",
                wire_ids=net_wires.get(node, []),
                net_id=node,
                anchors=[pin_anchor(main_board_id, pin)],
            )
        )

    signal_entries: list[tuple[str, str]] = []
    if main_board_id is not None and main_template is not None:
        for pin in main_template["pins"]:
            if pin in main_template["output_pins"] or pin in main_template["input_pins"]:
                node = net_of.get(pin_anchor(main_board_id, pin))
                if node is not None:
                    signal_entries.append((pin, node))
        for pin, node in signal_entries:
            if node in overvoltage_nets and node not in gnd_nets:
                flag_overvoltage(
                    pin, node, max(entry["voltage"] for entry in supply_by_net[node])
                )

    for entry in output_entries:
        node = entry["net_id"]
        pin = entry["pin"]
        if node in gnd_nets:
            gnd_anchors = sorted(
                anchor
                for anchor, info in board_pin_info.items()
                if info["pin"] in info["template"]["gnd_pins"]
                and net_of.get(anchor) == node
            )
            warnings.append(
                _warning(
                    "output_short",
                    "error",
                    f"{pin} is shorted to ground.",
                    None,
                    title="Output shorted",
                    suggestion=f"Disconnect {pin} from ground and drive a load through a resistor.",
                    wire_ids=net_wires.get(node, []),
                    net_id=node,
                    anchors=[entry["anchor"], *gnd_anchors],
                )
            )
        elif node in supply_net_names:
            if node in overvoltage_nets:
                continue
            phrase = " / ".join(supply_net_names[node])
            supply_anchors = sorted(
                anchor
                for anchor, info in board_pin_info.items()
                if info["pin"] in info["template"]["supply_pins"]
                and net_of.get(anchor) == node
            )
            warnings.append(
                _warning(
                    "output_short",
                    "error",
                    f"{pin} is shorted to the {phrase} supply.",
                    None,
                    title="Output shorted",
                    suggestion=f"Disconnect {pin} from the supply and drive a load through a resistor.",
                    wire_ids=net_wires.get(node, []),
                    net_id=node,
                    anchors=[entry["anchor"], *supply_anchors],
                )
            )

    driven_outputs_by_net: dict[str, list[tuple[str, str, str]]] = {}
    for entry in output_entries:
        level = outputs.get(entry["pin"])
        if level in ("high", "low"):
            driven_outputs_by_net.setdefault(entry["net_id"], []).append(
                (entry["pin"], level, entry["anchor"])
            )
    for node, items in driven_outputs_by_net.items():
        high_pins = [pin for pin, level, _ in items if level == "high"]
        low_pins = [pin for pin, level, _ in items if level == "low"]
        if not high_pins or not low_pins:
            continue
        warnings.append(
            _warning(
                "output_conflict",
                "error",
                f"{_join_names(high_pins)} high and {_join_names(low_pins)} low drive the same net.",
                None,
                title="Outputs fighting",
                suggestion="Set only one output on a net, or give each output its own load.",
                wire_ids=net_wires.get(node, []),
                net_id=node,
                anchors=[anchor for _, _, anchor in items],
            )
        )

    part_records: list[tuple[str, dict[str, Any]]] = []
    for kind in PART_KINDS:
        for part in parsed[kind]:
            part_records.append((kind, part))
    part_name_by_id = {part["part_id"]: part["name"] for _, part in part_records}

    def pin_has_connection(part_id: str, anchor: str) -> bool:
        node = net_of[anchor]
        for net_anchor in net_by_id[node]["anchors"]:
            if net_anchor in board_pin_info:
                return True
            if net_anchor in module_pin_lookup:
                return True
            for entry in part_pin_lookup.get(net_anchor, []):
                if entry["part_id"] != part_id:
                    return True
        return False

    floating_by_part: dict[str, list[tuple[str, str, str]]] = {}
    for kind, part in part_records:
        part_id = part["part_id"]
        floating: list[tuple[str, str, str]] = []
        for pin_name, anchor in part["pins"].items():
            if pin_has_connection(part_id, anchor):
                continue
            node = net_of[anchor]
            floating.append((pin_name, anchor, node))
            description = (
                f"{part['name']} {pin_name}"
                if kind == "led"
                else f"{part['name']} pin {pin_name}"
            )
            warnings.append(
                _warning(
                    "floating_pin",
                    "warning",
                    f"{description} ({anchor}) is not connected to the rest of the circuit.",
                    part_id,
                    title="Floating pin",
                    suggestion=f"Wire {description} at {anchor} to a board pin or another part, or remove {part['name']}.",
                    wire_ids=net_wires.get(node, []),
                    net_id=node,
                    anchors=[anchor],
                )
            )
        if floating:
            floating_by_part[part_id] = floating
            if powered:
                anchors = [anchor for _, anchor, _ in floating]
                wire_ids = wires_for_nets(*(node for _, _, node in floating))
                descriptions = [
                    (
                        f"{part['name']} {pin_name}"
                        if kind == "led"
                        else f"{part['name']} pin {pin_name}"
                    )
                    for pin_name, _, _ in floating
                ]
                warnings.append(
                    _warning(
                        "open_circuit",
                        "warning",
                        f"The circuit is open at {_join_names(descriptions)} ({', '.join(anchors)}); no current can flow through {part['name']}.",
                        part_id,
                        title="Open circuit",
                        suggestion=f"Connect {_join_names(descriptions)} to complete the current path.",
                        wire_ids=wire_ids,
                        net_id=net_of[anchors[0]],
                        anchors=anchors,
                    )
                )

    for record in wire_records:
        node = record["net_id"]
        net_anchors = net_by_id[node]["anchors"]
        has_board = any(anchor in board_pin_info for anchor in net_anchors)
        has_part = any(anchor in part_pin_lookup for anchor in net_anchors)
        has_module = any(anchor in module_pin_lookup for anchor in net_anchors)
        if has_board or has_part or has_module:
            continue
        label = record["id"] if record["id"] is not None else "?"
        warnings.append(
            _warning(
                "orphan_wire",
                "warning",
                f"Wire {label} does not connect to any part or board pin.",
                None,
                title="Orphan wire",
                suggestion="Connect the wire to a part or board pin, or delete it.",
                wire_ids=[record["id"]] if record["id"] is not None else [],
                net_id=node,
                anchors=[record["from"], record["to"]],
            )
        )

    adjacency_parts: dict[str, list[tuple[str, str | None]]] = {}
    adjacency_series: dict[str, list[tuple[str, str | None]]] = {}
    for resistor in resistors:
        _edge_add(adjacency_parts, resistor["a"], resistor["b"], resistor["part_id"])
        _edge_add(adjacency_series, resistor["a"], resistor["b"], resistor["part_id"])
    for button in buttons:
        _edge_add(adjacency_parts, button["a"], button["b"], button["part_id"])
        _edge_add(adjacency_series, button["a"], button["b"], button["part_id"])
    for led in leds:
        _edge_add(adjacency_parts, led["anode"], led["cathode"], led["part_id"])
    for diode in diodes:
        _edge_add(adjacency_parts, diode["anode"], diode["cathode"], diode["part_id"])
    for capacitor in capacitors:
        _edge_add(
            adjacency_parts,
            capacitor["positive"],
            capacitor["negative"],
            capacitor["part_id"],
        )
    for electrolytic in electrolytics:
        _edge_add(
            adjacency_parts,
            electrolytic["positive"],
            electrolytic["negative"],
            electrolytic["part_id"],
        )
    for buzzer in buzzers:
        _edge_add(adjacency_parts, buzzer["plus"], buzzer["minus"], buzzer["part_id"])

    part_net_ids = sorted({net_of[entry["anchor"]] for entry in part_entries})
    visited_nets: set[str] = set()
    for start_net in part_net_ids:
        if start_net in visited_nets:
            continue
        component: list[str] = []
        stack = [start_net]
        visited_nets.add(start_net)
        while stack:
            node = stack.pop()
            component.append(node)
            for neighbor, _ in adjacency_parts.get(node, []):
                if neighbor not in visited_nets:
                    visited_nets.add(neighbor)
                    stack.append(neighbor)
        component.sort()
        has_board_pin = any(
            anchor in board_pin_info
            for node in component
            for anchor in net_by_id[node]["anchors"]
        )
        if has_board_pin:
            continue
        component_parts: list[str] = []
        component_anchors: list[str] = []
        for entry in part_entries:
            if net_of[entry["anchor"]] in component:
                if entry["part_id"] not in component_parts:
                    component_parts.append(entry["part_id"])
                if entry["anchor"] not in component_anchors:
                    component_anchors.append(entry["anchor"])
        if any(part_id in floating_by_part for part_id in component_parts):
            continue
        component_wires: list[str] = []
        for node in component:
            for wire_id in net_wires.get(node, []):
                if wire_id not in component_wires:
                    component_wires.append(wire_id)
        if not component_wires:
            continue
        names = [part_name_by_id[part_id] for part_id in component_parts]
        if len(names) == 1:
            message = f"{names[0]} is not connected to any board pin."
        else:
            message = (
                f"{_join_names(names)} are wired together but not connected to any board pin."
            )
        warnings.append(
            _warning(
                "open_circuit",
                "warning",
                message,
                component_parts[0] if component_parts else None,
                title="Open circuit",
                suggestion=(
                    "Connect the circuit to a board pin such as "
                    + (
                        f"{main_template['default_output']}, {next(iter(main_template['supply_pins']))} or GND."
                        if main_template is not None
                        else "a supply or GND."
                    )
                ),
                wire_ids=component_wires,
                net_id=component[0] if component else None,
                anchors=sorted(component_anchors),
            )
        )

    driving_nets = {entry["net_id"] for entry in supply_entries}
    driving_nets.update(entry["net_id"] for entry in output_entries)

    adjacency_zero: dict[str, list[tuple[str, str | None]]] = {}
    for button in buttons:
        _edge_add(adjacency_zero, button["a"], button["b"], button["part_id"])
    for led in leds:
        _edge_add(adjacency_zero, led["anode"], led["cathode"], led["part_id"])

    for led in leds:
        target_id = led["part_id"]
        anode_net = led["anode"]
        cathode_net = led["cathode"]
        anchors = [led["pins"]["anode"], led["pins"]["cathode"]]
        wire_ids = wires_for_nets(anode_net, cathode_net)
        if anode_net in gnd_nets:
            anode_grounded = True
        elif anode_net in driving_nets:
            anode_grounded = False
        else:
            anode_grounded = _reachable(
                anode_net,
                gnd_nets,
                adjacency_series,
                target_id,
                blocked=driving_nets,
            )
        cathode_driven = cathode_net in driving_nets or _reachable(
            cathode_net,
            driving_nets,
            adjacency_series,
            target_id,
            blocked=gnd_nets - driving_nets,
        )
        if anode_grounded and cathode_driven:
            warnings.append(
                _warning(
                    "led_reversed",
                    "error",
                    f"LED {led['name']} is reversed: its cathode faces the driving node and its anode faces ground.",
                    target_id,
                    title="LED reversed",
                    suggestion=f"Swap the pins of {led['name']} or wire its anode toward the driver and its cathode toward ground.",
                    wire_ids=wire_ids,
                    net_id=cathode_net,
                    anchors=anchors,
                )
            )
        anode_driven = anode_net in driving_nets or _reachable(
            anode_net, driving_nets, adjacency_zero, target_id
        )
        cathode_grounded = cathode_net in gnd_nets or _reachable(
            cathode_net, gnd_nets, adjacency_zero, target_id
        )
        cathode_driven_free = cathode_net in driving_nets or _reachable(
            cathode_net, driving_nets, adjacency_zero, target_id
        )
        anode_grounded_free = anode_net in gnd_nets or _reachable(
            anode_net, gnd_nets, adjacency_zero, target_id
        )
        if (anode_driven and cathode_grounded) or (
            cathode_driven_free and anode_grounded_free
        ):
            warnings.append(
                _warning(
                    "led_no_resistor",
                    "error",
                    f"LED {led['name']} has no series resistor to limit its current.",
                    target_id,
                    title="LED without resistor",
                    suggestion=f"Add a resistor in series with {led['name']}, for example 220 ohms.",
                    wire_ids=wire_ids,
                    net_id=anode_net,
                    anchors=anchors,
                )
            )

    if powered and part_entries:
        active_source_nets: set[str] = set()
        for entry in supply_entries:
            if entry["board_id"] == main_board_id:
                active_source_nets.add(entry["net_id"])
        for entry in output_entries:
            if outputs.get(entry["pin"]) in ("high", "low"):
                active_source_nets.add(entry["net_id"])
        reaches_part = any(
            anchor in part_pin_lookup
            for node in active_source_nets
            for anchor in net_by_id[node]["anchors"]
        )
        if not reaches_part:
            anchors = []
            if main_board_id is not None:
                for pin in main_template["supply_pins"] if main_template else ():
                    anchor = pin_anchor(main_board_id, pin)
                    if anchor in board_pin_info:
                        anchors.append(anchor)
            warnings.append(
                _warning(
                    "missing_power",
                    "warning",
                    "Bench power is on, but no supply or driven output reaches the parts.",
                    None,
                    title="No power to circuit",
                    suggestion=(
                        f"Wire {' or '.join(main_template['supply_pins'])} to the circuit, or set an output high."
                        if main_template is not None
                        else "Add a board to the bench."
                    ),
                    anchors=anchors,
                )
            )

    sources: list[dict[str, Any]] = []
    if powered and main_board_id is not None and main_template is not None:
        for pin, supply in main_template["supply_pins"].items():
            anchor = pin_anchor(main_board_id, pin)
            node = net_of.get(anchor)
            if node is None:
                continue
            sources.append(
                {
                    "kind": "supply",
                    "pin": pin,
                    "node": node,
                    "voltage": supply["voltage"],
                    "resistance": supply["resistance"],
                    "anchor": anchor,
                }
            )
        for pin in main_template["output_pins"]:
            level = outputs.get(pin)
            if level not in ("high", "low"):
                continue
            anchor = pin_anchor(main_board_id, pin)
            node = net_of.get(anchor)
            if node is None:
                continue
            sources.append(
                {
                    "kind": "digital",
                    "pin": pin,
                    "node": node,
                    "voltage": main_template["logic_v"] if level == "high" else 0.0,
                    "resistance": main_template["drive_ohms"],
                    "anchor": anchor,
                }
            )

    voltages: dict[str, float] = {}
    led_states: list[bool] = [False] * len(leds)
    diode_states: list[bool] = [False] * len(diodes)
    if powered and sources:
        voltages, led_states, diode_states = _solve_electrical(
            resistors,
            leds,
            buttons,
            sources,
            main_gnd_net,
            diodes,
            buzzers,
            open_pairs,
        )

    solved = powered and bool(sources)
    net_voltages = {
        net["id"]: _volts(voltages.get(net["id"], 0.0)) if solved else 0.0
        for net in nets
    }

    board_supply_nets = {entry["net_id"] for entry in supply_entries}
    module_results: list[dict[str, Any]] = []
    for parsed_module in parsed_modules:
        template = parsed_module["template"]
        module_id = parsed_module["module_id"]
        display = f"{module_id} ({template['short_name']})"
        pins_out: list[dict[str, Any]] = []
        supply_pins: list[tuple[str, str]] = []
        gnd_pins: list[tuple[str, str]] = []
        signal_pins: list[tuple[str, dict[str, Any], str | None]] = []
        for pin in template["pins"]:
            pin_name = pin["name"]
            anchor = f"{module_id}:{pin_name}"
            node = net_of.get(anchor)
            pins_out.append(
                {
                    "pin": pin_name,
                    "label": pin_label(pin),
                    "net_id": node,
                    "voltage": net_voltages[node] if node is not None else None,
                }
            )
            if node is not None:
                if pin["use"] == "supply":
                    supply_pins.append((anchor, node))
                elif pin["use"] == "gnd":
                    gnd_pins.append((anchor, node))
            if pin["use"] in ("input", "bidirectional"):
                signal_pins.append((anchor, pin, node))
        supply_node = supply_pins[0][1] if supply_pins else None
        ground_node = gnd_pins[0][1] if gnd_pins else None
        supply_v = net_voltages.get(supply_node) if supply_node is not None else None
        ground_v = net_voltages.get(ground_node) if ground_node is not None else None
        supply_reaches_board = any(
            node in board_supply_nets for _, node in supply_pins
        )
        gnd_reaches_board = any(node in gnd_nets for _, node in gnd_pins)
        module_powered = supply_reaches_board and gnd_reaches_board
        module_results.append(
            {
                "module_id": module_id,
                "template": parsed_module["template_id"],
                "name": template["name"],
                "powered": module_powered,
                "supply_v": supply_v,
                "ground_v": ground_v,
                "pins": pins_out,
            }
        )

        if not supply_reaches_board or not gnd_reaches_board:
            missing: list[str] = []
            if not supply_reaches_board:
                missing.append("no supply pin on a board supply net")
            if not gnd_reaches_board:
                missing.append("no ground pin on a board ground net")
            message = f"Module {display} has {_join_names(missing)}."
            if len(missing) > 1:
                message = (
                    f"Module {display} has no supply pin on a board supply net "
                    "and no ground pin on a board ground net."
                )
            supply_anchors = [
                f"{module_id}:{pin['name']}"
                for pin in template["pins"]
                if pin["use"] == "supply"
            ]
            gnd_anchors = [
                f"{module_id}:{pin['name']}"
                for pin in template["pins"]
                if pin["use"] == "gnd"
            ]
            warning_anchors: list[str] = []
            if not supply_reaches_board:
                warning_anchors.extend(supply_anchors)
            if not gnd_reaches_board:
                warning_anchors.extend(gnd_anchors)
            wired_nodes = [node for _, node in (*supply_pins, *gnd_pins)]
            warnings.append(
                _warning(
                    "module_unpowered",
                    "warning",
                    message,
                    module_id,
                    wire_ids=wires_for_nets(*wired_nodes) if wired_nodes else [],
                    anchors=warning_anchors,
                    suggestion=(
                        f"Wire {template['short_name']} VCC to a board supply or rail "
                        "and GND to GND."
                    ),
                )
            )

        if solved and supply_node is not None:
            assert supply_v is not None
            ground_ref = ground_v if ground_node is not None else 0.0
            relative = supply_v - ground_ref
            supply_anchors = [anchor for anchor, _ in supply_pins]
            gnd_anchors = [anchor for anchor, _ in gnd_pins]
            reversed_module = bool(
                ground_node is not None
                and ground_v is not None
                and supply_v < ground_v - MODULE_REVERSE_MARGIN_V
            )
            if reversed_module:
                assert ground_v is not None
                warnings.append(
                    _warning(
                        "module_reversed",
                        "error",
                        f"Module {display} is reversed: its supply pin is "
                        f"{_volts(ground_v - supply_v):g} V below its ground pin.",
                        module_id,
                        wire_ids=wires_for_nets(supply_node, ground_node),
                        net_id=supply_node,
                        anchors=[*supply_anchors, *gnd_anchors],
                        suggestion=(
                            f"Swap the supply leads so {template['short_name']} VCC goes "
                            "to the supply and GND goes to ground."
                        ),
                    )
                )
            supply = template["supply"]
            min_v = float(supply["min_v"])
            max_v = float(supply["max_v"])
            nominal_v = float(supply["nominal_v"])
            if relative > max_v + MODULE_SUPPLY_MARGIN_V:
                warnings.append(
                    _warning(
                        "module_overvoltage",
                        "error",
                        f"Module {display} supply is {_volts(relative):g} V, above "
                        f"its {max_v:g} V maximum.",
                        module_id,
                        wire_ids=wires_for_nets(supply_node),
                        net_id=supply_node,
                        anchors=supply_anchors,
                        suggestion=(
                            f"Power {template['short_name']} from {min_v:g} to {max_v:g} V "
                            f"(nominal {nominal_v:g} V), or use a regulator."
                        ),
                    )
                )
            if relative < min_v - MODULE_SUPPLY_MARGIN_V:
                warnings.append(
                    _warning(
                        "module_undervoltage",
                        "warning",
                        f"Module {display} supply is {_volts(relative):g} V, below "
                        f"its {min_v:g} V minimum.",
                        module_id,
                        wire_ids=wires_for_nets(supply_node),
                        net_id=supply_node,
                        anchors=supply_anchors,
                        suggestion=(
                            f"Power {template['short_name']} from {min_v:g} to {max_v:g} V "
                            f"(nominal {nominal_v:g} V)."
                        ),
                    )
                )

        if solved and not template["inputs_5v_tolerant"]:
            limit = float(template["logic_v"]) + MODULE_LOGIC_MARGIN_V
            offending: list[tuple[str, str, str, float]] = []
            for anchor, pin, node in signal_pins:
                if node is None or node in gnd_nets:
                    continue
                volts = voltages.get(node, 0.0)
                if volts > limit:
                    offending.append((anchor, pin_label(pin), node, volts))
            if offending:
                pin_bits = ", ".join(
                    f"{name} ({_volts(volts):g} V)"
                    for _, name, _, volts in offending
                )
                singular = len(offending) == 1
                warnings.append(
                    _warning(
                        "module_logic_overvoltage",
                        "warning",
                        f"Module {display} signal {'pin' if singular else 'pins'} "
                        f"{pin_bits} {'sits' if singular else 'sit'} above its "
                        f"{float(template['logic_v']):g} V logic level.",
                        module_id,
                        wire_ids=wires_for_nets(
                            *(node for _, _, node, _ in offending)
                        ),
                        net_id=offending[0][2],
                        anchors=[anchor for anchor, _, _, _ in offending],
                        suggestion=(
                            f"Add a level shifter or drive {template['short_name']} "
                            f"from a {float(template['logic_v']):g} V output."
                        ),
                    )
                )

    if solved and main_template is not None:
        limit = main_template["logic_v"] + OVERVOLTAGE_MARGIN_V
        for pin, node in signal_entries:
            if node in overvoltage_nets or node in gnd_nets:
                continue
            volts = voltages.get(node, 0.0)
            if volts > limit:
                flag_overvoltage(pin, node, volts)

    led_results: list[dict[str, Any]] = []
    for led, is_on in zip(leds, led_states):
        current = 0.0
        on = False
        vanode = voltages.get(led["anode"], 0.0) if solved else 0.0
        vcathode = voltages.get(led["cathode"], 0.0) if solved else 0.0
        vdiff = vanode - vcathode
        if is_on:
            raw_current = (vdiff - led["vf"]) / LED_SERIES_OHMS
            if raw_current > 0.0:
                current = raw_current
                on = True
        led_results.append(
            {
                "part_id": led["part_id"],
                "name": led["name"],
                "current_ma": _ma(current),
                "on": on,
                "vf": led["vf"],
                "voltage_drop_v": _volts(vdiff) if solved else 0.0,
            }
        )
        if on and powered:
            anchors = [led["pins"]["anode"], led["pins"]["cathode"]]
            wire_ids = wires_for_nets(led["anode"], led["cathode"])
            if current > LED_OVERCURRENT_A:
                warnings.append(
                    _warning(
                        "led_overcurrent",
                        "error",
                        f"LED {led['name']} draws {_ma(current)} mA (limit 30 mA).",
                        led["part_id"],
                        title="LED overcurrent",
                        suggestion="Add or increase the series resistor, or lower the supply voltage.",
                        wire_ids=wire_ids,
                        net_id=led["anode"],
                        anchors=anchors,
                    )
                )
            elif current < LED_DIM_A:
                warnings.append(
                    _warning(
                        "led_dim",
                        "warning",
                        f"LED {led['name']} is dim at {_ma(current)} mA.",
                        led["part_id"],
                        title="LED is dim",
                        suggestion="Use a smaller series resistor or a higher supply voltage.",
                        wire_ids=wire_ids,
                        net_id=led["anode"],
                        anchors=anchors,
                    )
                )

    raw_parts = project.get("parts")
    part_order: dict[str, int] = {}
    if isinstance(raw_parts, list):
        for index, part in enumerate(raw_parts):
            if isinstance(part, dict) and isinstance(part.get("id"), str):
                part_order.setdefault(part["id"], index)
    capacitor_entries: list[tuple[str, dict[str, Any]]] = [
        ("capacitor", part) for part in capacitors
    ] + [("electrolytic", part) for part in electrolytics]
    capacitor_entries.sort(
        key=lambda item: part_order.get(item[1]["part_id"], len(part_order))
    )

    capacitor_results: list[dict[str, Any]] = []
    for kind, part in capacitor_entries:
        vplus = voltages.get(part["positive"], 0.0) if solved else 0.0
        vminus = voltages.get(part["negative"], 0.0) if solved else 0.0
        vdiff = vplus - vminus
        if kind == "capacitor":
            capacitor_results.append(
                {
                    "part_id": part["part_id"],
                    "name": part["name"],
                    "kind": "capacitor",
                    "capacitance_nf": _plain_number(part["capacitance_nf"]),
                    "voltage_drop_v": _volts(vdiff) if solved else 0.0,
                }
            )
            continue
        rated = float(part["voltage"])
        reverse = bool(
            solved and (vminus - vplus) > ELECTROLYTIC_REVERSE_MARGIN_V
        )
        overvoltage = bool(
            solved
            and (vplus - vminus)
            > rated + ELECTROLYTIC_OVERVOLTAGE_MARGIN_V
        )
        capacitor_results.append(
            {
                "part_id": part["part_id"],
                "name": part["name"],
                "kind": "electrolytic",
                "voltage_drop_v": _volts(vdiff) if solved else 0.0,
                "reverse": reverse,
                "overvoltage": overvoltage,
            }
        )
        anchors = [part["pins"]["plus"], part["pins"]["minus"]]
        wire_ids = wires_for_nets(part["positive"], part["negative"])
        if reverse:
            warnings.append(
                _warning(
                    "electrolytic_reversed",
                    "error",
                    f"Electrolytic capacitor {part['name']} is reversed: its minus pin is "
                    f"{_volts(vminus - vplus):g} V above its plus pin.",
                    part["part_id"],
                    title="Electrolytic capacitor reversed",
                    suggestion="Swap the plus and minus pins, or turn the capacitor around on the breadboard.",
                    wire_ids=wire_ids,
                    net_id=part["positive"],
                    anchors=anchors,
                )
            )
        if overvoltage:
            warnings.append(
                _warning(
                    "electrolytic_overvoltage",
                    "error",
                    f"Electrolytic capacitor {part['name']} has {_volts(vplus - vminus):g} V "
                    f"across it (rating {_trim_number(rated)} V).",
                    part["part_id"],
                    title="Electrolytic capacitor over voltage",
                    suggestion="Use a capacitor with a higher voltage rating or lower the supply voltage.",
                    wire_ids=wire_ids,
                    net_id=part["positive"],
                    anchors=anchors,
                )
            )

    diode_results: list[dict[str, Any]] = []
    for diode, is_on in zip(diodes, diode_states):
        current = 0.0
        forward = False
        vanode = voltages.get(diode["anode"], 0.0) if solved else 0.0
        vcathode = voltages.get(diode["cathode"], 0.0) if solved else 0.0
        vdiff = vanode - vcathode
        if is_on:
            raw_current = (vdiff - diode["vf"]) / diode["series_ohms"]
            if raw_current > 0.0:
                current = raw_current
                forward = True
        diode_results.append(
            {
                "part_id": diode["part_id"],
                "name": diode["name"],
                "model": diode["model"],
                "forward": forward,
                "current_ma": _ma(current),
                "voltage_drop_v": _volts(vdiff) if solved else 0.0,
            }
        )
        if forward and powered and current > diode["max_forward_a"]:
            anchors = [diode["pins"]["anode"], diode["pins"]["cathode"]]
            wire_ids = wires_for_nets(diode["anode"], diode["cathode"])
            limit_ma = _ma(diode["max_forward_a"])
            warnings.append(
                _warning(
                    "diode_overcurrent",
                    "error",
                    f"Diode {diode['name']} ({diode['model']}) draws {_ma(current)} mA "
                    f"(limit {limit_ma:g} mA).",
                    diode["part_id"],
                    title="Diode overcurrent",
                    suggestion="Add or increase the series resistor to limit the diode current.",
                    wire_ids=wire_ids,
                    net_id=diode["anode"],
                    anchors=anchors,
                )
            )

    buzzer_results: list[dict[str, Any]] = []
    for buzzer in buzzers:
        vplus = voltages.get(buzzer["plus"], 0.0) if solved else 0.0
        vminus = voltages.get(buzzer["minus"], 0.0) if solved else 0.0
        voltage_v = vplus - vminus
        current = abs(voltage_v) / BUZZER_OHMS if solved else 0.0
        rated = float(buzzer["rated_v"])
        sounding = bool(
            solved and voltage_v >= BUZZER_SOUND_RATIO * rated
        )
        buzzer_results.append(
            {
                "part_id": buzzer["part_id"],
                "name": buzzer["name"],
                "rated_v": _plain_number(rated),
                "sounding": sounding,
                "voltage_v": _volts(voltage_v) if solved else 0.0,
                "current_ma": _ma(current),
            }
        )
        if not solved:
            continue
        anchors = [buzzer["pins"]["plus"], buzzer["pins"]["minus"]]
        wire_ids = wires_for_nets(buzzer["plus"], buzzer["minus"])
        if vminus - vplus > BUZZER_REVERSE_MARGIN_V:
            warnings.append(
                _warning(
                    "buzzer_reversed",
                    "error",
                    f"Buzzer {buzzer['name']} is reversed: its minus pin is "
                    f"{_volts(vminus - vplus):g} V above its plus pin.",
                    buzzer["part_id"],
                    title="Buzzer reversed",
                    suggestion="Swap the plus and minus pins, or turn the buzzer around on the breadboard.",
                    wire_ids=wire_ids,
                    net_id=buzzer["plus"],
                    anchors=anchors,
                )
            )
        if vplus - vminus > rated + BUZZER_OVERVOLTAGE_MARGIN_V:
            warnings.append(
                _warning(
                    "buzzer_overvoltage",
                    "error",
                    f"Buzzer {buzzer['name']} has {_volts(vplus - vminus):g} V "
                    f"across it (rating {_trim_number(rated)} V).",
                    buzzer["part_id"],
                    title="Buzzer over voltage",
                    suggestion="Use a buzzer with a higher voltage rating or lower the supply voltage.",
                    wire_ids=wire_ids,
                    net_id=buzzer["plus"],
                    anchors=anchors,
                )
            )

    resistor_results: list[dict[str, Any]] = []
    for resistor in resistors:
        current = 0.0
        drop = 0.0
        if solved:
            va = voltages.get(resistor["a"], 0.0)
            vb = voltages.get(resistor["b"], 0.0)
            current = abs((va - vb) / resistor["ohms"])
            drop = abs(va - vb)
        resistor_results.append(
            {
                "part_id": resistor["part_id"],
                "name": resistor["name"],
                "current_ma": _ma(current),
                "voltage_drop_v": _volts(drop),
            }
        )

    button_results = [
        {
            "part_id": button["part_id"],
            "name": button["name"],
            "pressed": bool(button["pressed"]),
        }
        for button in buttons
    ]
    button_currents_ma: dict[str, float] = {}
    for button in buttons:
        current = 0.0
        if solved and button["pressed"]:
            va = voltages.get(button["a"], 0.0)
            vb = voltages.get(button["b"], 0.0)
            current = abs(va - vb) / BUTTON_CLOSED_OHMS
        button_currents_ma[button["part_id"]] = _ma(current)

    supply_current = 0.0
    output_currents_ma: dict[str, float] = {}
    strongest_source: dict[str, Any] | None = None
    strongest_current = 0.0
    if solved:
        delivered = []
        for source in sources:
            node_voltage = voltages.get(source["node"], 0.0)
            current = (source["voltage"] - node_voltage) / source["resistance"]
            delivered.append((source, current))
            if source["kind"] == "digital":
                output_currents_ma[source["pin"]] = _ma(current)
            if current > strongest_current:
                strongest_current = current
                strongest_source = source
        supply_current = sum(current for _, current in delivered if current > 0.0)
        if supply_current > SUPPLY_OVERCURRENT_A:
            warnings.append(
                _warning(
                    "supply_overcurrent",
                    "error",
                    f"Board supply current is {_ma(supply_current)} mA (limit 500 mA).",
                    None,
                    title="Supply overcurrent",
                    suggestion="Check for a short or too many loads on the supply.",
                    wire_ids=(
                        wires_for_nets(strongest_source["node"])
                        if strongest_source is not None
                        else []
                    ),
                    net_id=(
                        strongest_source["node"]
                        if strongest_source is not None
                        else None
                    ),
                    anchors=(
                        [strongest_source["anchor"]]
                        if strongest_source is not None
                        else []
                    ),
                )
            )

    def source_label(node_id: str) -> str:
        net_anchors = net_by_id[node_id]["anchors"]
        board_entries = [
            board_pin_info[anchor]
            for anchor in net_anchors
            if anchor in board_pin_info
        ]
        labels: list[str] = []
        for info in board_entries:
            pin = info["pin"]
            if pin in info["template"]["supply_pins"]:
                label = f"{pin} supply"
                if label not in labels:
                    labels.append(label)
        for info in board_entries:
            if info["pin"] in info["template"]["gnd_pins"]:
                if "GND" not in labels:
                    labels.append("GND")
        for info in board_entries:
            pin = info["pin"]
            if pin in info["template"]["supply_pins"] or pin in info["template"]["gnd_pins"]:
                continue
            level = outputs.get(pin)
            if pin in info["template"]["output_pins"] and level in ("high", "low"):
                label = f"{pin} {level}"
            elif pin in info["template"]["output_pins"]:
                label = f"{pin} off"
            else:
                label = pin
            if label not in labels:
                labels.append(label)
        if labels:
            return " / ".join(labels)
        descriptions: list[str] = []
        for anchor in net_anchors:
            for entry in module_pin_lookup.get(anchor, []):
                description = entry["description"]
                if description not in descriptions:
                    descriptions.append(description)
        for anchor in net_anchors:
            for entry in part_pin_lookup.get(anchor, []):
                description = _pin_description(entry)
                if description not in descriptions:
                    descriptions.append(description)
        if descriptions:
            if len(descriptions) > 3:
                return f"{' / '.join(descriptions[:3])} +{len(descriptions) - 3}"
            return " / ".join(descriptions)
        wire_ids = net_wires.get(node_id, [])
        if wire_ids:
            return f"wire {wire_ids[0]}"
        return "unconnected"

    source_by_net = {net["id"]: source_label(net["id"]) for net in nets}

    probes = []
    for anchor in sorted(net_of):
        node_id = net_of[anchor]
        probes.append(
            {
                "anchor": anchor,
                "net_id": node_id,
                "net_label": net_labels[node_id],
                "kind": net_kinds[node_id],
                "voltage": net_voltages[node_id],
                "source": source_by_net[node_id],
            }
        )

    has_error = any(warning["severity"] == "error" for warning in warnings)
    has_warning = any(warning["severity"] == "warning" for warning in warnings)
    if has_error:
        status = "error"
    elif has_warning:
        status = "warning"
    elif not powered:
        status = "off"
    else:
        status = "ok"

    lesson = lessons.build_lesson(
        project.get("lesson"),
        board_map=board_map,
        board_order=board_order,
        net_of=net_of,
        resistors=resistors_in,
        leds=leds_in,
        resistor_results=resistor_results,
        led_results=led_results,
        warnings=warnings,
        powered=powered,
    )

    return {
        "status": status,
        "powered": powered,
        "short": short,
        "warnings": warnings,
        "nets": nets,
        "net_of": net_of,
        "leds": led_results,
        "resistors": resistor_results,
        "buttons": button_results,
        "capacitors": capacitor_results,
        "diodes": diode_results,
        "buzzers": buzzer_results,
        "modules": module_results,
        "supply": {
            "current_ma": _ma(supply_current),
            "d13_current_ma": output_currents_ma.get("D13", 0.0),
            "output_currents_ma": output_currents_ma,
        },
        "button_currents_ma": button_currents_ma,
        "net_voltages": net_voltages,
        "probes": probes,
        "lesson": lesson,
    }
