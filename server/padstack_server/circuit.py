"""Pure-Python Phase 1 circuit analysis for Padstack."""

from __future__ import annotations

import math
import re
from typing import Any

from .boards import BOARD_TEMPLATES, BoardTemplate, pin_anchor

LED_VF: dict[str, float] = {
    "red": 1.8,
    "yellow": 2.0,
    "green": 2.2,
    "blue": 3.0,
    "white": 3.1,
}

LED_SERIES_OHMS = 2.0
OFF_LED_OHMS = 1e9
BUTTON_CLOSED_OHMS = 1e-4
GMIN = 1e-12
DIGITAL_OHMS = 25.0
DIGITAL_HIGH_V = 5.0
LED_OVERCURRENT_A = 0.030
LED_DIM_A = 0.001
SUPPLY_OVERCURRENT_A = 0.5

_HOLE_RE = re.compile(r"^([a-j])([1-9]|[1-5][0-9]|60)$")
_RAIL_RE = re.compile(r"^(TR|TB|BR|BN)([1-9]|[1-4][0-9]|50)$")
_PART_ID_RE = re.compile(r"^[a-z0-9-]+$")

_REQUIRED_PINS = {
    "resistor": ("a", "b"),
    "led": ("anode", "cathode"),
    "button": ("a", "b"),
}


def _ma(amps: float) -> float:
    value = round(amps * 1000.0, 3)
    return 0.0 if value == 0 else value


def _warning(
    code: str,
    severity: str,
    message: str,
    part_id: str | None = None,
) -> dict[str, Any]:
    return {
        "code": code,
        "severity": severity,
        "message": message,
        "part_id": part_id,
    }


def _anchor_key(anchor: Any, board_map: dict[str, BoardTemplate]) -> tuple[Any, ...] | None:
    """Return the connectivity group key for a valid anchor, else None."""
    if not isinstance(anchor, str):
        return None
    match = _HOLE_RE.match(anchor)
    if match is not None:
        row = match.group(1)
        col = int(match.group(2))
        half = "top" if row <= "e" else "bottom"
        return ("hole", half, col)
    match = _RAIL_RE.match(anchor)
    if match is not None:
        return ("rail", match.group(1))
    if ":" in anchor:
        board_id, _, pin = anchor.partition(":")
        template = board_map.get(board_id)
        if template is not None and pin in template["pins"]:
            if pin in template["gnd_pins"]:
                return ("gnd", board_id)
            return ("pin", board_id, pin)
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
) -> dict[str, float]:
    nodes: set[str] = set()
    if ground_net is not None:
        nodes.add(ground_net)
    for resistor in resistors:
        nodes.add(resistor["a"])
        nodes.add(resistor["b"])
    for led in leds:
        nodes.add(led["anode"])
        nodes.add(led["cathode"])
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
) -> tuple[dict[str, float], list[bool]]:
    states = [False] * len(leds)
    voltages = _network_solve(resistors, leds, buttons, sources, ground_net, states)
    for _ in range(80):
        new_states: list[bool] = []
        for led, is_on in zip(leds, states):
            vdiff = voltages[led["anode"]] - voltages[led["cathode"]]
            if is_on:
                current = (vdiff - led["vf"]) / LED_SERIES_OHMS
                new_states.append(current > 1e-9)
            else:
                new_states.append(vdiff > led["vf"] + 1e-9)
        if new_states == states:
            break
        states = new_states
        voltages = _network_solve(resistors, leds, buttons, sources, ground_net, states)
    return voltages, states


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
    """Build nets and parsed parts. Returns warnings alongside nets and parts."""
    warnings: list[dict[str, Any]] = []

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
            if _anchor_key(start, board_map) is None or _anchor_key(end, board_map) is None:
                bad = [str(value) for value in (start, end) if _anchor_key(value, board_map) is None]
                label = wire_id if isinstance(wire_id, str) else "?"
                warnings.append(
                    _warning(
                        "unknown_anchor",
                        "warning",
                        f"Wire {label} uses unknown anchor {', '.join(bad)} and was skipped.",
                    )
                )
                continue
            anchors.add(start)
            anchors.add(end)
            wire_pairs.append((start, end))

    parsed: dict[str, list[dict[str, Any]]] = {
        "resistor": [],
        "led": [],
        "button": [],
    }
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
            value: float | None = None
            color: str | None = None
            pressed = False
            if kind == "resistor":
                raw_value = part.get("value")
                if (
                    isinstance(raw_value, bool)
                    or not isinstance(raw_value, (int, float))
                    or not math.isfinite(float(raw_value))
                    or not (1 <= raw_value <= 10_000_000)
                ):
                    invalid_reason = "resistor value must be 1 to 10000000 ohms"
                else:
                    value = float(raw_value)
            elif kind == "led":
                raw_color = part.get("color")
                if raw_color not in LED_VF:
                    invalid_reason = "LED color is invalid"
                else:
                    color = raw_color
            else:
                raw_pressed = part.get("pressed", False)
                if not isinstance(raw_pressed, bool):
                    invalid_reason = "button pressed must be a boolean"
                else:
                    pressed = raw_pressed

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
                if _anchor_key(pins[pin_name], board_map) is None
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
            if kind == "resistor":
                entry["value"] = value
            elif kind == "led":
                entry["color"] = color
            else:
                entry["pressed"] = pressed
            parsed[kind].append(entry)

    for anchor in anchors:
        find(anchor)
    for start, end in wire_pairs:
        union(start, end)

    group_first: dict[tuple[Any, ...], str] = {}
    for anchor in sorted(anchors):
        key = _anchor_key(anchor, board_map)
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
        parsed["resistor"],
        parsed["led"],
        parsed["button"],
        warnings,
    )


def _lesson_step(step_id: str, title: str, done: bool, hint: str) -> dict[str, Any]:
    return {"id": step_id, "title": title, "done": bool(done), "hint": hint}


def _build_lesson(
    project: dict[str, Any],
    board_map: dict[str, BoardTemplate],
    board_order: list[str],
    net_of: dict[str, str],
    resistors: list[dict[str, Any]],
    leds: list[dict[str, Any]],
    led_results: list[dict[str, Any]],
    warnings: list[dict[str, Any]],
    powered: bool,
) -> dict[str, Any]:
    d13_nets = {
        net_of[pin_anchor(board_id, "D13")]
        for board_id in board_order
        if pin_anchor(board_id, "D13") in net_of
    }
    gnd_nets = {
        net_of[pin_anchor(board_id, gnd_pin)]
        for board_id in board_order
        for gnd_pin in board_map[board_id]["gnd_pins"]
        if pin_anchor(board_id, gnd_pin) in net_of
    }

    resistor_choices = [
        resistor
        for resistor in resistors
        if 100 <= resistor["value"] <= 1000
    ]
    led_choices = list(leds)
    led_by_id = {result["part_id"]: result for result in led_results}

    step_resistor = bool(resistor_choices)
    step_led = bool(led_choices)
    step_d13 = False
    step_resistor_to_led = False
    step_led_to_gnd = False
    chain_led_ids: set[str] = set()

    for resistor in resistor_choices:
        pin_a_net = net_of.get(resistor["pins"]["a"])
        pin_b_net = net_of.get(resistor["pins"]["b"])
        for first_net, other_net in ((pin_a_net, pin_b_net), (pin_b_net, pin_a_net)):
            if first_net not in d13_nets:
                continue
            step_d13 = True
            for led in led_choices:
                anode_net = net_of.get(led["pins"]["anode"])
                cathode_net = net_of.get(led["pins"]["cathode"])
                if anode_net != other_net:
                    continue
                step_resistor_to_led = True
                if cathode_net in gnd_nets:
                    step_led_to_gnd = True
                    chain_led_ids.add(led["part_id"])

    has_error = any(warning["severity"] == "error" for warning in warnings)
    step_current = False
    if powered and not has_error:
        for led_id in chain_led_ids:
            result = led_by_id.get(led_id)
            if result is None:
                continue
            if result["on"] and 5.0 <= result["current_ma"] <= 25.0:
                step_current = True
                break

    steps = [
        _lesson_step(
            "resistor",
            "Place a resistor",
            step_resistor,
            "Which part limits the current? Add a resistor between 100 and 1000 ohms.",
        ),
        _lesson_step(
            "led",
            "Place an LED",
            step_led,
            "Which part should light up? Add an LED to the breadboard.",
        ),
        _lesson_step(
            "d13_to_resistor",
            "Wire D13 to the resistor",
            step_d13,
            "Where should the signal from D13 go? Connect D13 to one resistor pin.",
        ),
        _lesson_step(
            "resistor_to_led",
            "Wire the resistor to the LED",
            step_resistor_to_led,
            "Which LED pin must current enter? Join the other resistor pin to the LED anode.",
        ),
        _lesson_step(
            "led_to_gnd",
            "Wire the LED to ground",
            step_led_to_gnd,
            "Where must the current return? Connect the LED cathode to a GND pin.",
        ),
        _lesson_step(
            "power_and_current",
            "Power the LED",
            step_current,
            "Is the bench power on, and does the LED draw 5 to 25 mA? Turn power on and check.",
        ),
    ]
    return {
        "id": "blink-uno",
        "complete": all(step["done"] for step in steps),
        "steps": steps,
    }


def analyze_project(project: dict[str, Any]) -> dict[str, Any]:
    """Analyze a Padstack project without mutating it."""
    (
        nets,
        net_of,
        board_map,
        board_order,
        resistors_in,
        leds_in,
        buttons_in,
        warnings,
    ) = build_nets(project)

    bench = project.get("bench")
    if not isinstance(bench, dict):
        bench = {}
    powered = bool(bench.get("power"))
    outputs = bench.get("outputs")
    if not isinstance(outputs, dict):
        outputs = {}

    main_board_id = board_order[0] if board_order else None
    main_template = board_map[main_board_id] if main_board_id is not None else None

    gnd_net = None
    if main_board_id is not None and main_template is not None:
        for gnd_pin in sorted(main_template["gnd_pins"]):
            gnd_net = net_of.get(pin_anchor(main_board_id, gnd_pin))
            if gnd_net is not None:
                break

    short = False
    for board_id in board_order:
        template = board_map[board_id]
        net_5v = net_of.get(pin_anchor(board_id, "5V"))
        if net_5v is None:
            continue
        for gnd_pin in template["gnd_pins"]:
            if net_of.get(pin_anchor(board_id, gnd_pin)) == net_5v:
                short = True
                break
        if short:
            break
    if short:
        warnings.append(
            _warning(
                "short_5v_gnd",
                "error",
                "The 5V pin is shorted to ground.",
            )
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
                }
            )
        for number in range(2, 14):
            pin = f"D{number}"
            level = outputs.get(pin)
            if level not in ("high", "low"):
                continue
            node = net_of.get(pin_anchor(main_board_id, pin))
            if node is None:
                continue
            sources.append(
                {
                    "kind": "digital",
                    "pin": pin,
                    "node": node,
                    "voltage": DIGITAL_HIGH_V if level == "high" else 0.0,
                    "resistance": DIGITAL_OHMS,
                }
            )

    voltages: dict[str, float] = {}
    led_states: list[bool] = [False] * len(leds)
    if powered and sources:
        voltages, led_states = _solve_electrical(
            resistors, leds, buttons, sources, gnd_net
        )

    led_results: list[dict[str, Any]] = []
    for led, is_on in zip(leds, led_states):
        current = 0.0
        on = False
        if is_on:
            vdiff = voltages.get(led["anode"], 0.0) - voltages.get(led["cathode"], 0.0)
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
            }
        )
        if on and powered:
            if current > LED_OVERCURRENT_A:
                warnings.append(
                    _warning(
                        "led_overcurrent",
                        "error",
                        f"LED {led['name']} draws {_ma(current)} mA (limit 30 mA).",
                        led["part_id"],
                    )
                )
            elif current < LED_DIM_A:
                warnings.append(
                    _warning(
                        "led_dim",
                        "warning",
                        f"LED {led['name']} is dim at {_ma(current)} mA.",
                        led["part_id"],
                    )
                )

    resistor_results: list[dict[str, Any]] = []
    for resistor in resistors:
        current = 0.0
        if powered and sources:
            va = voltages.get(resistor["a"], 0.0)
            vb = voltages.get(resistor["b"], 0.0)
            current = abs((va - vb) / resistor["ohms"])
        resistor_results.append(
            {
                "part_id": resistor["part_id"],
                "name": resistor["name"],
                "current_ma": _ma(current),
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

    supply_current = 0.0
    d13_current = 0.0
    if powered and sources:
        delivered = []
        for source in sources:
            node_voltage = voltages.get(source["node"], 0.0)
            current = (source["voltage"] - node_voltage) / source["resistance"]
            delivered.append((source, current))
            if source["kind"] == "digital" and source["pin"] == "D13":
                d13_current = current
        supply_current = sum(current for _, current in delivered if current > 0.0)
        if supply_current > SUPPLY_OVERCURRENT_A:
            warnings.append(
                _warning(
                    "supply_overcurrent",
                    "error",
                    f"Board supply current is {_ma(supply_current)} mA (limit 500 mA).",
                )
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

    lesson = None
    if project.get("lesson") == "blink-uno":
        lesson = _build_lesson(
            project,
            board_map,
            board_order,
            net_of,
            resistors_in,
            leds_in,
            led_results,
            warnings,
            powered,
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
        "supply": {
            "current_ma": _ma(supply_current),
            "d13_current_ma": _ma(d13_current),
        },
        "lesson": lesson,
    }
