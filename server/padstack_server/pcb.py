"""Project-specific Uno R3 shield/carrier PCB board specification.

The board spec is the single source of truth for the PCB panel and the
tscircuit TSX generator. Positions use board-centered millimetres: x grows to
the right and y grows up, matching tscircuit's board coordinates.
"""

from __future__ import annotations

import re
from typing import Any

from .boards import ARDUINO_UNO_R3, BoardTemplate
from .circuit import analyze_project, build_nets

PCB_SPEC_VERSION = 1
CARRIER_TEMPLATE = "uno-r3-shield"
BOARD_WIDTH_MM = 68.58
BOARD_HEIGHT_MM = 53.34
BOARD_THICKNESS_MM = 1.6
MM_PER_LAYOUT_UNIT = 10.0
HEADER_PITCH_MM = 2.54
DEFAULT_BOARD_ID = "uno-1"
DEFAULT_UNO_TEMPLATE = ARDUINO_UNO_R3["id"]

MOUNTING_HOLES: tuple[dict[str, Any], ...] = (
    {"id": "H1", "x_mm": -30.5, "y_mm": 19.5, "diameter_mm": 3.2},
    {"id": "H2", "x_mm": 30.5, "y_mm": 19.5, "diameter_mm": 3.2},
    {"id": "H3", "x_mm": -30.5, "y_mm": -19.5, "diameter_mm": 3.2},
    {"id": "H4", "x_mm": 30.5, "y_mm": -19.5, "diameter_mm": 3.2},
)

_TOP_PINS = ARDUINO_UNO_R3["top_pins"]
_BOTTOM_PINS = ARDUINO_UNO_R3["bottom_pins"]

HEADER_GROUPS: tuple[dict[str, Any], ...] = (
    {"id": "J1", "label": "Digital 0-7", "side": "top", "pins": _TOP_PINS[:8]},
    {
        "id": "J2",
        "label": "Digital 8-13 and control",
        "side": "top",
        "pins": _TOP_PINS[8:],
    },
    {"id": "J3", "label": "Power and control", "side": "bottom", "pins": _BOTTOM_PINS[:8]},
    {"id": "J4", "label": "Analog 0-5", "side": "bottom", "pins": _BOTTOM_PINS[8:]},
)

PART_FOOTPRINTS: dict[str, dict[str, Any]] = {
    "resistor": {
        "footprint": "axial_p2.54mm_id0.7mm_od1.4mm",
        "height_mm": 2.5,
    },
    "led": {
        "footprint": "led_p2.54mm_pw1.5mm_ph1.5mm_cyw4mm_cyh4mm_tht",
        "height_mm": 8.6,
    },
    "button": {
        "footprint": "pushbutton",
        "height_mm": 5.0,
    },
}

PART_PIN_NAMES: dict[str, tuple[str, ...]] = {
    "resistor": ("a", "b"),
    "led": ("anode", "cathode"),
    "button": ("a", "b"),
}

PART_PCB_PINS: dict[str, dict[str, str]] = {
    "resistor": {"a": "pin1", "b": "pin2"},
    "led": {"anode": "anode", "cathode": "cathode"},
    "button": {"a": "pin1", "b": "pin2"},
}

# Deterministic placement slots inside the header rows, mounting holes and
# board edge. Seven columns by four rows fit the largest pushbutton footprint
# (about 7 x 9 mm) without touching a neighbour.
PART_COLUMNS_MM: tuple[float, ...] = (-24.0, -16.0, -8.0, 0.0, 8.0, 16.0, 24.0)
PART_ROWS_MM: tuple[float, ...] = (14.0, 4.5, -4.5, -14.0)
PART_SLOTS: tuple[tuple[float, float], ...] = tuple(
    (x, y) for y in PART_ROWS_MM for x in PART_COLUMNS_MM
)

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9_]+")
_RAIL_RE = re.compile(r"^(TR|TB|BR|BN)\d+$")
_RESERVED_NAMES = frozenset({"J1", "J2", "J3", "J4"})

_CONNECTOR_NOTE = (
    "Modeled position on the left edge for enclosure and silkscreen. "
    "Measure the physical board before ordering an enclosure."
)

CONNECTORS: tuple[dict[str, Any], ...] = (
    {
        "id": "J_USB",
        "name": "USB-B",
        "silkscreen_label": "USB-B",
        "side": "left",
        "x_mm": -34.29,
        "y_mm": 13.0,
        "modeled": True,
        "note": _CONNECTOR_NOTE,
    },
    {
        "id": "J_DC",
        "name": "DC barrel jack",
        "silkscreen_label": "DC",
        "side": "left",
        "x_mm": -34.29,
        "y_mm": -13.0,
        "modeled": True,
        "note": _CONNECTOR_NOTE,
    },
)


def _warning(
    code: str,
    severity: str,
    message: str,
    *,
    part_id: str | None = None,
    net_id: str | None = None,
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "code": code,
        "severity": severity,
        "message": message,
    }
    if part_id is not None:
        entry["part_id"] = part_id
    if net_id is not None:
        entry["net_id"] = net_id
    return entry


def _layout_pin_position(name: str) -> tuple[float, float]:
    """Mirror web/src/scene/layout.ts pin x/z scaled to 10 mm per unit."""
    if name in _TOP_PINS:
        index = _TOP_PINS.index(name)
        if index < 8:
            ux = -1.3 + index * 0.254
        else:
            ux = 0.86 + (index - 8) * 0.254
        uz = -2.22
    else:
        index = _BOTTOM_PINS.index(name)
        if index < 8:
            ux = -1.3 + index * 0.254
        else:
            ux = 1.78 + (index - 8) * 0.254
        uz = 2.22
    return (
        round(ux * MM_PER_LAYOUT_UNIT, 3),
        round(-uz * MM_PER_LAYOUT_UNIT, 3),
    )


def _build_headers(board_id: str) -> list[dict[str, Any]]:
    headers: list[dict[str, Any]] = []
    for group in HEADER_GROUPS:
        positioned: list[dict[str, Any]] = []
        for index, pin_name in enumerate(group["pins"], start=1):
            x_mm, y_mm = _layout_pin_position(pin_name)
            positioned.append(
                {
                    "pin": index,
                    "name": pin_name,
                    "x_mm": x_mm,
                    "y_mm": y_mm,
                    "anchor": f"{board_id}:{pin_name}",
                }
            )
        center_x = round(
            (positioned[0]["x_mm"] + positioned[-1]["x_mm"]) / 2.0, 3
        )
        center_y = positioned[0]["y_mm"]
        headers.append(
            {
                "id": group["id"],
                "name": group["id"],
                "label": group["label"],
                "side": group["side"],
                "pin_count": len(positioned),
                "pitch_mm": HEADER_PITCH_MM,
                "x_mm": center_x,
                "y_mm": center_y,
                "rotation_deg": 0,
                "pins": positioned,
            }
        )
    return headers


def _ordered_parsed_parts(
    project: dict[str, Any], parsed: dict[str, list[dict[str, Any]]]
) -> list[tuple[str, dict[str, Any]]]:
    by_id: dict[str, tuple[str, dict[str, Any]]] = {}
    for kind in ("resistor", "led", "button"):
        for entry in parsed[kind]:
            by_id[entry["part_id"]] = (kind, entry)
    ordered: list[tuple[str, dict[str, Any]]] = []
    seen: set[str] = set()
    raw_parts = project.get("parts")
    if isinstance(raw_parts, list):
        for part in raw_parts:
            if not isinstance(part, dict):
                continue
            part_id = part.get("id")
            if isinstance(part_id, str) and part_id in by_id and part_id not in seen:
                seen.add(part_id)
                ordered.append(by_id[part_id])
    for kind in ("resistor", "led", "button"):
        for entry in parsed[kind]:
            if entry["part_id"] not in seen:
                seen.add(entry["part_id"])
                ordered.append((kind, entry))
    return ordered


def _plain_number(value: float) -> int | float:
    return int(value) if float(value).is_integer() else float(value)


def _safe_component_name(
    ref: str, kind: str, part_id: str, used: set[str]
) -> str:
    cleaned = _SAFE_NAME_RE.sub("_", ref).strip("_")
    if not cleaned or not (cleaned[0].isalpha() or cleaned[0] == "_"):
        cleaned = f"{kind}_{cleaned}" if cleaned else f"{kind}_{part_id}"
    cleaned = cleaned[:48].rstrip("_") or f"{kind}_{part_id}"
    name = cleaned
    suffix = 2
    while name in used:
        name = f"{cleaned}_{suffix}"
        suffix += 1
    used.add(name)
    return name


def _format_part_value(kind: str, entry: dict[str, Any]) -> tuple[Any, str | None]:
    if kind == "resistor":
        return _plain_number(float(entry["value"])), None
    if kind == "led":
        color = str(entry["color"])
        return color, color
    return "pushbutton", None


def _build_parts(
    project: dict[str, Any],
    parsed: dict[str, list[dict[str, Any]]],
    net_of: dict[str, str],
    warnings: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = []
    used_names = set(_RESERVED_NAMES)
    overflow_warned = False
    for index, (kind, entry) in enumerate(_ordered_parsed_parts(project, parsed)):
        ref = str(entry["name"])
        name = _safe_component_name(ref, kind, entry["part_id"], used_names)
        if name != ref:
            warnings.append(
                _warning(
                    "component_renamed",
                    "warning",
                    f"Part {ref} uses a name tscircuit cannot select directly; "
                    f"the PCB component is named {name}.",
                    part_id=entry["part_id"],
                )
            )
        if index < len(PART_SLOTS):
            x_mm, y_mm = PART_SLOTS[index]
        else:
            if not overflow_warned:
                warnings.append(
                    _warning(
                        "placement_overflow",
                        "warning",
                        f"The project has more than {len(PART_SLOTS)} parts; "
                        "extra parts reuse placement slots and can overlap.",
                    )
                )
                overflow_warned = True
            x_mm, y_mm = PART_SLOTS[index % len(PART_SLOTS)]
        value, color = _format_part_value(kind, entry)
        pins: dict[str, str] = {}
        pin_anchors: dict[str, str] = {}
        for pin_name in PART_PIN_NAMES[kind]:
            anchor = str(entry["pins"][pin_name])
            pin_anchors[pin_name] = anchor
            pins[pin_name] = net_of.get(anchor, "")
        footprint = PART_FOOTPRINTS[kind]
        parts.append(
            {
                "id": entry["part_id"],
                "ref": ref,
                "name": name,
                "kind": kind,
                "value": value,
                "color": color,
                "pins": pins,
                "pin_anchors": pin_anchors,
                "pcb_pins": dict(PART_PCB_PINS[kind]),
                "footprint": footprint["footprint"],
                "height_mm": footprint["height_mm"],
                "x_mm": x_mm,
                "y_mm": y_mm,
                "rotation_deg": 0,
            }
        )
    return parts


def _net_label(
    anchors: list[str], board_map: dict[str, BoardTemplate]
) -> str | None:
    supply_pins: list[str] = []
    gnd_present = False
    other_pins: list[str] = []
    for anchor in anchors:
        if ":" not in anchor:
            continue
        board_id, _, pin = anchor.partition(":")
        template = board_map.get(board_id)
        if template is None or pin not in template["pins"]:
            continue
        if pin in template["supply_pins"]:
            if pin not in supply_pins:
                supply_pins.append(pin)
        elif pin in template["gnd_pins"]:
            gnd_present = True
        elif pin not in other_pins:
            other_pins.append(pin)
    labels = list(supply_pins)
    if gnd_present:
        labels.append("GND")
    labels.extend(other_pins)
    if labels:
        return " / ".join(labels)
    for anchor in anchors:
        match = _RAIL_RE.match(anchor)
        if match is not None:
            return f"{match.group(1)} rail"
    return None


def build_board_spec(project: dict[str, Any]) -> dict[str, Any]:
    """Build the deterministic Uno R3 shield board spec for a project."""
    if not isinstance(project, dict):
        project = {}
    warnings: list[dict[str, Any]] = []

    analysis = analyze_project(project)
    (
        _built_nets,
        net_of,
        board_map,
        board_order,
        resistors,
        leds,
        buttons,
        _build_warnings,
    ) = build_nets(project)

    warnings.extend(
        dict(warning)
        for warning in analysis.get("warnings", [])
        if isinstance(warning, dict)
    )
    part_id = project.get("id") if isinstance(project.get("id"), str) else None
    project_name = project.get("name") if isinstance(project.get("name"), str) else None

    board_id = DEFAULT_BOARD_ID
    if board_order:
        board_id = board_order[0]
        if len(board_order) > 1:
            warnings.append(
                _warning(
                    "extra_board_ignored",
                    "warning",
                    f"Only board {board_id} is modeled on the shield; "
                    f"{len(board_order) - 1} extra board instance(s) are ignored.",
                )
            )
    else:
        warnings.append(
            _warning(
                "board_missing",
                "warning",
                "No Arduino Uno R3 board instance was found; using default "
                f"pin anchors for {DEFAULT_BOARD_ID}.",
            )
        )

    headers = _build_headers(board_id)
    parsed = {"resistor": resistors, "led": leds, "button": buttons}
    parts = _build_parts(project, parsed, net_of, warnings)

    board_pin_lookup: dict[str, dict[str, Any]] = {}
    board_pin_labels: dict[str, str] = {}
    nodes_by_anchor: dict[str, list[dict[str, Any]]] = {}
    for header in headers:
        for pin in header["pins"]:
            anchor = pin["anchor"]
            board_pin_lookup[anchor] = {
                "ref": header["name"],
                "pin": pin["name"],
                "x_mm": pin["x_mm"],
                "y_mm": pin["y_mm"],
            }
            board_pin_labels[anchor] = pin["name"]
            nodes_by_anchor.setdefault(anchor, []).append(
                {
                    "kind": "header",
                    "ref": header["name"],
                    "pin": pin["name"],
                    "anchor": anchor,
                }
            )
    for part in parts:
        for logical_pin in PART_PIN_NAMES[part["kind"]]:
            anchor = part["pin_anchors"][logical_pin]
            nodes_by_anchor.setdefault(anchor, []).append(
                {
                    "kind": "part",
                    "ref": part["name"],
                    "part_id": part["id"],
                    "pin": logical_pin,
                    "pcb_pin": part["pcb_pins"][logical_pin],
                    "anchor": anchor,
                }
            )

    nets: list[dict[str, Any]] = []
    net_nodes: dict[str, list[dict[str, Any]]] = {}
    for raw_net in analysis.get("nets", []):
        if not isinstance(raw_net, dict):
            continue
        net_id = raw_net.get("id")
        raw_anchors = raw_net.get("anchors")
        if not isinstance(net_id, str) or not isinstance(raw_anchors, list):
            continue
        anchors = [str(anchor) for anchor in raw_anchors]
        nodes: list[dict[str, Any]] = []
        seen_nodes: set[tuple[Any, ...]] = set()
        for anchor in anchors:
            for node in nodes_by_anchor.get(anchor, ()):
                key = (
                    node.get("kind"),
                    node.get("ref"),
                    node.get("pin"),
                    node.get("pcb_pin"),
                    node.get("anchor"),
                )
                if key in seen_nodes:
                    continue
                seen_nodes.add(key)
                nodes.append(dict(node))
        net_nodes[net_id] = nodes
        board_pins = [anchor for anchor in anchors if anchor in board_pin_lookup]
        board_pin_labels_for_net = [
            board_pin_lookup[anchor]["pin"] for anchor in board_pins
        ]
        label = _net_label(anchors, board_map)
        traceable = len(nodes) >= 2
        nets.append(
            {
                "id": net_id,
                "label": label,
                "anchors": anchors,
                "board_pins": board_pins,
                "board_pin_labels": board_pin_labels_for_net,
                "nodes": nodes,
                "traceable": traceable,
            }
        )
        if len(anchors) > 1 and not traceable:
            shown = label or ", ".join(anchors)
            warnings.append(
                _warning(
                    "unrouted_net",
                    "warning",
                    f"Net {net_id} ({shown}) has fewer than two part or header "
                    "pins and is not routed on the PCB.",
                    net_id=net_id,
                )
            )

    for part in parts:
        connected = False
        for logical_pin in PART_PIN_NAMES[part["kind"]]:
            net_id = part["pins"].get(logical_pin, "")
            for node in net_nodes.get(net_id, ()):
                if node.get("ref") != part["name"]:
                    connected = True
                    break
            if connected:
                break
        if not connected:
            warnings.append(
                _warning(
                    "unconnected_part",
                    "warning",
                    f"Part {part['ref']} is not connected to the shield header or "
                    "another part; its pins have no PCB traces.",
                    part_id=part["id"],
                )
            )

    warnings.append(
        _warning(
            "modeled_connector_position",
            "info",
            "USB-B and DC barrel jack positions are modeled on the left edge; "
            "measure the physical board before ordering an enclosure.",
        )
    )

    anchor_to_net = {anchor: net_of[anchor] for anchor in sorted(net_of)}
    return {
        "version": PCB_SPEC_VERSION,
        "project": {"id": part_id, "name": project_name},
        "template": CARRIER_TEMPLATE,
        "board_id": board_id,
        "width_mm": BOARD_WIDTH_MM,
        "height_mm": BOARD_HEIGHT_MM,
        "thickness_mm": BOARD_THICKNESS_MM,
        "units": "mm",
        "mounting_holes": [dict(hole) for hole in MOUNTING_HOLES],
        "headers": headers,
        "parts": parts,
        "nets": nets,
        "anchor_to_net": anchor_to_net,
        "board_pin_labels": {
            anchor: board_pin_labels[anchor]
            for anchor in sorted(board_pin_labels)
        },
        "connectors": [dict(connector) for connector in CONNECTORS],
        "warnings": warnings,
    }
