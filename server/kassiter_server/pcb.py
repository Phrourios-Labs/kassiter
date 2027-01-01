"""Project-specific Uno R3 shield/carrier PCB board specification.

The board spec is the single source of truth for the PCB panel and the
tscircuit TSX generator. Positions use board-centered millimetres: x grows to
the right and y grows up, matching tscircuit's board coordinates.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from .boards import (
    ARDUINO_UNO_R3,
    BoardNotSupported,
    BoardTemplate,
    project_board,
    require_uno,
)
from .circuit import (
    PART_KINDS,
    analyze_project,
    build_nets_full,
    format_buzzer_voltage,
    format_capacitance_nf,
    format_electrolytic_value,
)
from .geometry import PIN_POSITIONS_MM, UNO_R3
from .pcb_checks import PART_COURTYARD_MM, PART_GAP_MM, check_carrier
from .pcb_design import (
    DIODE_PAD_OFFSETS_MM,
    PART_PAD_OFFSETS_MM,
    resolve_design,
    rotate_point,
    round_mm,
)

PCB_SPEC_VERSION = 1
CARRIER_TEMPLATE = "uno-r3-shield"
CUSTOM_CARRIER_TEMPLATE = "esp32-carrier"
CARRIER_MODULE_FILES: dict[str, str] = {
    "esp32-devkit-v1": "esp32_devkit_v1.json",
    "esp32-devkitc-v4": "esp32_devkitc_v4.json",
}
CARRIER_HEADER_IDS: tuple[str, str] = ("M1", "M2")
CARRIER_RESERVED_NAMES = frozenset(CARRIER_HEADER_IDS)
BOARD_WIDTH_MM: float = UNO_R3["width_mm"]
BOARD_HEIGHT_MM: float = UNO_R3["height_mm"]
BOARD_THICKNESS_MM: float = UNO_R3["thickness_mm"]
HEADER_PITCH_MM = 2.54
DEFAULT_BOARD_ID = "uno-1"
DEFAULT_UNO_TEMPLATE = ARDUINO_UNO_R3["id"]

MOUNTING_HOLES: tuple[dict[str, Any], ...] = tuple(UNO_R3["mounting_holes"])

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
    "capacitor": {
        "footprint": "radial_p5.08mm_id0.7mm_od1.4mm",
        "height_mm": 5.0,
    },
    "electrolytic": {
        "footprint": "radial_p2.5mm_id0.8mm_od1.6mm_electrolytic",
        "height_mm": 11.0,
    },
    "diode": {
        "footprint": "axial_p10.16mm_id0.9mm_od1.4mm",
        "height_mm": 3.2,
    },
    "diode_1n4148": {
        "footprint": "axial_p7.62mm_id0.7mm_od1.4mm",
        "height_mm": 3.2,
    },
    "buzzer": {
        "footprint": "radial_p7.62mm_id0.9mm_od1.8mm_electrolytic",
        "height_mm": 9.5,
    },
}

PART_PIN_NAMES: dict[str, tuple[str, ...]] = {
    "resistor": ("a", "b"),
    "led": ("anode", "cathode"),
    "button": ("a", "b"),
    "capacitor": ("a", "b"),
    "electrolytic": ("plus", "minus"),
    "diode": ("anode", "cathode"),
    "buzzer": ("plus", "minus"),
}

PART_PCB_PINS: dict[str, dict[str, str]] = {
    "resistor": {"a": "pin1", "b": "pin2"},
    "led": {"anode": "anode", "cathode": "cathode"},
    "button": {"a": "pin1", "b": "pin2"},
    "capacitor": {"a": "a", "b": "b"},
    "electrolytic": {"plus": "plus", "minus": "minus"},
    "diode": {"anode": "anode", "cathode": "cathode"},
    "buzzer": {"plus": "plus", "minus": "minus"},
}

# Deterministic placement slots inside the header rows, mounting holes and
# board edge. Six columns by four rows fit the largest pushbutton footprint
# (about 7 x 9 mm) without touching a neighbour. Nothing sits further left than
# x = -19.5 mm: soldered leads there would hang over the metal USB shell and
# the DC jack of the Uno below.
PART_COLUMNS_MM: tuple[float, ...] = (-16.0, -8.0, 0.0, 8.0, 16.0, 24.0)
PART_ROWS_MM: tuple[float, ...] = (14.0, 4.5, -4.5, -14.0)
PART_SLOTS: tuple[tuple[float, float], ...] = tuple(
    (x, y) for y in PART_ROWS_MM for x in PART_COLUMNS_MM
)

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9_]+")
_RAIL_RE = re.compile(r"^(TR|TB|BR|BN)\d+$")
_RESERVED_NAMES = frozenset({"J1", "J2", "J3", "J4"})

_CONNECTOR_NOTE = (
    "Position from the KiCad Uno R3 footprint. Clone boards can differ: "
    "print the fit check and compare your board before ordering."
)

CONNECTORS: tuple[dict[str, Any], ...] = (
    {
        "id": "J_USB",
        "name": "USB-B",
        "silkscreen_label": "USB-B",
        "side": "left",
        "x_mm": -34.29,
        "y_mm": UNO_R3["connectors"]["usb"]["y_mm"],
        "modeled": True,
        "note": _CONNECTOR_NOTE,
    },
    {
        "id": "J_DC",
        "name": "DC barrel jack",
        "silkscreen_label": "DC",
        "side": "left",
        "x_mm": -34.29,
        "y_mm": UNO_R3["connectors"]["power"]["y_mm"],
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


def _build_headers(board_id: str) -> list[dict[str, Any]]:
    headers: list[dict[str, Any]] = []
    for group in HEADER_GROUPS:
        positioned: list[dict[str, Any]] = []
        for index, pin_name in enumerate(group["pins"], start=1):
            x_mm, y_mm = PIN_POSITIONS_MM[pin_name]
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
                # Pin 1 of the digital headers is on the right, so they turn round.
                "rotation_deg": 180 if positioned[0]["x_mm"] > positioned[-1]["x_mm"] else 0,
                "pins": positioned,
            }
        )
    return headers


def _ordered_parsed_parts(
    parsed: dict[str, list[dict[str, Any]]],
    project: dict[str, Any] | None = None,
) -> list[tuple[str, dict[str, Any]]]:
    by_id: dict[str, tuple[str, dict[str, Any]]] = {}
    for kind in PART_KINDS:
        for entry in parsed[kind]:
            by_id[entry["part_id"]] = (kind, entry)
    ordered: list[tuple[str, dict[str, Any]]] = []
    seen: set[str] = set()
    raw_parts = (project or {}).get("parts")
    if isinstance(raw_parts, list):
        for part in raw_parts:
            if not isinstance(part, dict):
                continue
            part_id = part.get("id")
            if isinstance(part_id, str) and part_id in by_id and part_id not in seen:
                seen.add(part_id)
                ordered.append(by_id[part_id])
    for kind in PART_KINDS:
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
    if kind == "capacitor":
        return format_capacitance_nf(float(entry["capacitance_nf"])), None
    if kind == "electrolytic":
        return (
            format_electrolytic_value(
                float(entry["capacitance_uf"]), float(entry["voltage"])
            ),
            None,
        )
    if kind == "diode":
        return str(entry["model"]), None
    if kind == "buzzer":
        return format_buzzer_voltage(float(entry["rated_v"])), None
    return "pushbutton", None


def _part_footprint(kind: str, entry: dict[str, Any]) -> dict[str, Any]:
    if kind == "diode" and entry.get("model") == "1N4148":
        return PART_FOOTPRINTS["diode_1n4148"]
    return PART_FOOTPRINTS[kind]


def _extra_part_fields(kind: str, entry: dict[str, Any]) -> dict[str, Any]:
    if kind == "capacitor":
        return {
            "capacitance_nf": _plain_number(float(entry["capacitance_nf"])),
        }
    if kind == "electrolytic":
        return {
            "capacitance_uf": _plain_number(float(entry["capacitance_uf"])),
            "voltage": _plain_number(float(entry["voltage"])),
        }
    if kind == "diode":
        return {"model": str(entry["model"])}
    if kind == "buzzer":
        return {"rated_v": _plain_number(float(entry["rated_v"]))}
    return {}


def _part_pad_offsets(kind: str, entry: dict[str, Any]) -> dict[str, tuple[float, float]]:
    if kind == "diode":
        return DIODE_PAD_OFFSETS_MM[str(entry.get("model", "1N4007"))]
    return PART_PAD_OFFSETS_MM[kind]


def _boxes_within_gap(
    first: tuple[float, float, float, float],
    second: tuple[float, float, float, float],
    gap: float,
) -> bool:
    gap_x = max(first[0] - second[2], second[0] - first[2])
    gap_y = max(first[1] - second[3], second[1] - first[3])
    return gap_x < gap - 1e-9 and gap_y < gap - 1e-9


def _circle_meets_bbox(
    cx: float, cy: float, radius: float, box: tuple[float, float, float, float]
) -> bool:
    dx = max(box[0] - cx, 0.0, cx - box[2])
    dy = max(box[1] - cy, 0.0, cy - box[3])
    return dx * dx + dy * dy < (radius - 1e-9) ** 2


_NEW_PART_KINDS = ("capacitor", "electrolytic", "diode", "buzzer")


def _shield_slot(
    kind: str,
    placed: list[tuple[float, float, float, float]],
) -> tuple[float, float] | None:
    half_x, half_y = PART_COURTYARD_MM[kind]
    half_w = BOARD_WIDTH_MM / 2.0 - 0.5
    half_h = BOARD_HEIGHT_MM / 2.0 - 0.5
    for x_mm, y_mm in PART_SLOTS:
        box = (
            x_mm - half_x,
            y_mm - half_y,
            x_mm + half_x,
            y_mm + half_y,
        )
        if box[0] < -half_w or box[2] > half_w or box[1] < -half_h or box[3] > half_h:
            continue
        if any(_boxes_within_gap(box, other, PART_GAP_MM) for other in placed):
            continue
        if any(
            _circle_meets_bbox(
                float(hole["x_mm"]),
                float(hole["y_mm"]),
                float(hole["diameter_mm"]) / 2.0 + PART_GAP_MM,
                box,
            )
            for hole in MOUNTING_HOLES
        ):
            continue
        return x_mm, y_mm
    return None


def _build_parts(
    project: dict[str, Any],
    parsed: dict[str, list[dict[str, Any]]],
    net_of: dict[str, str],
    warnings: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = []
    used_names = set(_RESERVED_NAMES)
    overflow_warned = False
    placed_boxes: list[tuple[float, float, float, float]] = []
    for index, (kind, entry) in enumerate(_ordered_parsed_parts(parsed, project)):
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
        slot = _shield_slot(kind, placed_boxes)
        if slot is None:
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
            slot = PART_SLOTS[index % len(PART_SLOTS)]
        x_mm, y_mm = slot
        half_x, half_y = PART_COURTYARD_MM[kind]
        placed_boxes.append(
            (x_mm - half_x, y_mm - half_y, x_mm + half_x, y_mm + half_y)
        )
        value, color = _format_part_value(kind, entry)
        pins: dict[str, str] = {}
        pin_anchors: dict[str, str] = {}
        for pin_name in PART_PIN_NAMES[kind]:
            anchor = str(entry["pins"][pin_name])
            pin_anchors[pin_name] = anchor
            pins[pin_name] = net_of.get(anchor, "")
        footprint = _part_footprint(kind, entry)
        part_entry: dict[str, Any] = {
            "id": entry["part_id"],
            "ref": ref,
            "name": name,
            "kind": kind,
            "value": value,
            "color": color,
            **_extra_part_fields(kind, entry),
            "pins": pins,
            "pin_anchors": pin_anchors,
            "pcb_pins": dict(PART_PCB_PINS[kind]),
            "footprint": footprint["footprint"],
            "height_mm": footprint["height_mm"],
            "x_mm": x_mm,
            "y_mm": y_mm,
            "rotation_deg": 0,
        }
        if kind in _NEW_PART_KINDS:
            offsets = _part_pad_offsets(kind, entry)
            part_entry["pads"] = {
                pin_name: {
                    "x_mm": round_mm(x_mm + offsets[pin_name][0]),
                    "y_mm": round_mm(y_mm + offsets[pin_name][1]),
                }
                for pin_name in PART_PIN_NAMES[kind]
            }
        parts.append(part_entry)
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
    """Build the board spec for a project: Uno shield or ESP32 carrier."""
    if not isinstance(project, dict):
        project = {}
    board = project_board(project)
    if board is not None and board["id"] in CARRIER_MODULE_FILES:
        return build_carrier_spec(project, board)
    if board is not None and board["id"] != ARDUINO_UNO_R3["id"]:
        raise BoardNotSupported(
            "PCB design works with the Arduino Uno R3 and the ESP32 boards so "
            f"far. This project uses the {board['name']}."
        )
    return _build_uno_board_spec(project)


def _build_uno_board_spec(project: dict[str, Any]) -> dict[str, Any]:
    """Build the deterministic Uno R3 shield board spec for a project."""
    require_uno(project, "The shield tool")
    warnings: list[dict[str, Any]] = []

    analysis = analyze_project(project)
    (
        _built_nets,
        net_of,
        board_map,
        board_order,
        parsed,
        _build_warnings,
    ) = build_nets_full(project)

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


@lru_cache(maxsize=8)
def _carrier_module_geometry(template_id: str) -> dict[str, Any]:
    """Read the module outline and pin rows from the board's JSON file."""
    filename = CARRIER_MODULE_FILES.get(template_id)
    if filename is None:
        raise BoardNotSupported(f"{template_id} is not a carrier module.")
    data = json.loads(
        (Path(__file__).parent / filename).read_text(encoding="utf-8")
    )
    rows: list[dict[str, Any]] = []
    for row in data["rows"]:
        rows.append(
            {
                "side": str(row["side"]),
                "x_mm": float(row["x_mm"]),
                "y_mm": float(row["y_mm"]),
                "step_mm": float(row["step_mm"]),
                "pins": [str(pin["name"]) for pin in row["pins"]],
            }
        )
    return {
        "template": str(data["id"]),
        "name": str(data["name"]),
        "instance": str(data["instance"]),
        "width_mm": float(data["width_mm"]),
        "height_mm": float(data["height_mm"]),
        "rows": rows,
    }


def _carrier_abs_point(
    local_x: float, local_y: float, module: dict[str, Any]
) -> tuple[float, float]:
    rotated_x, rotated_y = rotate_point(
        local_x, local_y, int(module["rotation_deg"])
    )
    return (
        round_mm(float(module["x_mm"]) + rotated_x),
        round_mm(float(module["y_mm"]) + rotated_y),
    )


def _build_module_headers(
    geometry: dict[str, Any], module: dict[str, Any], board_id: str
) -> list[dict[str, Any]]:
    rows_by_side = {row["side"]: row for row in geometry["rows"]}
    headers: list[dict[str, Any]] = []
    module_rotation = int(module["rotation_deg"])
    for index, (side, header_id) in enumerate(
        zip(("top", "bottom"), CARRIER_HEADER_IDS)
    ):
        row = rows_by_side.get(side)
        if row is None:
            raise BoardNotSupported(
                f"{geometry['name']} has no {side} pin row for a carrier board."
            )
        positioned: list[dict[str, Any]] = []
        for pin_index, pin_name in enumerate(row["pins"]):
            local_x = float(row["x_mm"]) + pin_index * float(row["step_mm"])
            x_mm, y_mm = _carrier_abs_point(local_x, float(row["y_mm"]), module)
            positioned.append(
                {
                    "pin": pin_index + 1,
                    "name": pin_name,
                    "x_mm": x_mm,
                    "y_mm": y_mm,
                    "anchor": f"{board_id}:{pin_name}",
                }
            )
        first = positioned[0]
        last = positioned[-1]
        headers.append(
            {
                "id": header_id,
                "name": header_id,
                "label": f"{geometry['name']} row {index + 1}",
                "role": "module",
                "gender": "female",
                "side": side,
                "pin_count": len(positioned),
                "pitch_mm": HEADER_PITCH_MM,
                "x_mm": round_mm((first["x_mm"] + last["x_mm"]) / 2.0),
                "y_mm": round_mm((first["y_mm"] + last["y_mm"]) / 2.0),
                "rotation_deg": (180 + module_rotation) % 360,
                "pins": positioned,
            }
        )
    return headers


def _build_carrier_parts(
    project: dict[str, Any],
    parsed: dict[str, list[dict[str, Any]]],
    net_of: dict[str, str],
    design: dict[str, Any],
    warnings: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = []
    used_names = set(CARRIER_RESERVED_NAMES)
    for kind, entry in _ordered_parsed_parts(parsed, project):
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
        placement = design["parts"].get(entry["part_id"]) or {
            "x_mm": 0.0,
            "y_mm": 0.0,
            "rotation_deg": 0,
        }
        x_mm = round_mm(float(placement["x_mm"]))
        y_mm = round_mm(float(placement["y_mm"]))
        rotation = int(placement["rotation_deg"])
        value, color = _format_part_value(kind, entry)
        pins: dict[str, str] = {}
        pin_anchors: dict[str, str] = {}
        pads: dict[str, dict[str, float]] = {}
        offsets = _part_pad_offsets(kind, entry)
        for pin_name in PART_PIN_NAMES[kind]:
            anchor = str(entry["pins"][pin_name])
            pin_anchors[pin_name] = anchor
            pins[pin_name] = net_of.get(anchor, "")
            offset_x, offset_y = offsets[pin_name]
            rotated_x, rotated_y = rotate_point(offset_x, offset_y, rotation)
            pads[pin_name] = {
                "x_mm": round_mm(x_mm + rotated_x),
                "y_mm": round_mm(y_mm + rotated_y),
            }
        footprint = _part_footprint(kind, entry)
        parts.append(
            {
                "id": entry["part_id"],
                "ref": ref,
                "name": name,
                "kind": kind,
                "value": value,
                "color": color,
                **_extra_part_fields(kind, entry),
                "pins": pins,
                "pin_anchors": pin_anchors,
                "pcb_pins": dict(PART_PCB_PINS[kind]),
                "footprint": footprint["footprint"],
                "height_mm": footprint["height_mm"],
                "x_mm": x_mm,
                "y_mm": y_mm,
                "rotation_deg": rotation,
                "pads": pads,
            }
        )
    return parts


def build_carrier_spec(
    project: dict[str, Any], board: BoardTemplate
) -> dict[str, Any]:
    """Build the editable carrier board spec around an ESP32 module."""
    geometry = _carrier_module_geometry(board["id"])
    warnings: list[dict[str, Any]] = []
    analysis = analyze_project(project)
    (
        _built_nets,
        net_of,
        board_map,
        board_order,
        parsed,
        _build_warnings,
    ) = build_nets_full(project)
    warnings.extend(
        dict(warning)
        for warning in analysis.get("warnings", [])
        if isinstance(warning, dict)
    )
    part_id = project.get("id") if isinstance(project.get("id"), str) else None
    project_name = (
        project.get("name") if isinstance(project.get("name"), str) else None
    )
    ordered = _ordered_parsed_parts(parsed, project)
    parts_meta = [
        {"id": str(entry["part_id"]), "kind": kind} for kind, entry in ordered
    ]
    design = resolve_design(
        project.get("pcb"),
        module_width=geometry["width_mm"],
        module_height=geometry["height_mm"],
        parts_meta=parts_meta,
    )
    board_id = board_order[0] if board_order else geometry["instance"]
    if len(board_order) > 1:
        warnings.append(
            _warning(
                "extra_board_ignored",
                "warning",
                f"Only board {board_id} is modeled on the carrier; "
                f"{len(board_order) - 1} extra board instance(s) are ignored.",
            )
        )
    module = design["module"]
    headers = _build_module_headers(geometry, module, board_id)
    parts = _build_carrier_parts(project, parsed, net_of, design, warnings)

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
        net_board_pin_labels = [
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
                "board_pin_labels": net_board_pin_labels,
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
                    f"Part {part['ref']} is not connected to the module header "
                    "or another part; its pins have no PCB traces.",
                    part_id=part["id"],
                )
            )

    anchor_to_net = {anchor: net_of[anchor] for anchor in sorted(net_of)}
    module_info = {
        "board_id": board_id,
        "template": geometry["template"],
        "name": geometry["name"],
        "width_mm": geometry["width_mm"],
        "height_mm": geometry["height_mm"],
        "x_mm": module["x_mm"],
        "y_mm": module["y_mm"],
        "rotation_deg": module["rotation_deg"],
        "headers": list(CARRIER_HEADER_IDS),
    }
    spec: dict[str, Any] = {
        "version": PCB_SPEC_VERSION,
        "project": {"id": part_id, "name": project_name},
        "template": CUSTOM_CARRIER_TEMPLATE,
        "editable": True,
        "board_id": board_id,
        "module": module_info,
        "width_mm": design["width_mm"],
        "height_mm": design["height_mm"],
        "thickness_mm": design["thickness_mm"],
        "corner_radius_mm": design["corner_radius_mm"],
        "units": "mm",
        "mounting_holes": [dict(hole) for hole in design["mounting_holes"]],
        "headers": headers,
        "parts": parts,
        "nets": nets,
        "anchor_to_net": anchor_to_net,
        "board_pin_labels": {
            anchor: board_pin_labels[anchor]
            for anchor in sorted(board_pin_labels)
        },
        "connectors": [],
        "warnings": warnings,
    }
    spec["checks"] = check_carrier(spec)
    spec["design"] = design
    return spec
