"""Board mechanics, enclosure generation, casing packages and fit review.

Pure-Python helpers derive a board model from the saved project, generate a
Replicator BuildProgram for a two-part printable enclosure, validate the
``kassiter-casing/v1`` import package and review a casing against the current
board. The generator and review need no Replicator install; an optional helper
runs the real Replicator ``tools.check`` and ``tools.printcheck`` through
subprocess when a local checkout is configured.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .boards import require_uno
from .geometry import UNO_R3, connector_overhang_mm

CASING_FORMAT = "kassiter-casing"
CASING_VERSION = 1
CASING_UNITS = "mm"
MAX_CASING_BYTES = 1024 * 1024
MAX_CASING_JSON_BYTES = MAX_CASING_BYTES + 64 * 1024
MAX_DIM_MM = 1000.0
MIN_DIM_MM = 0.1
MAX_WALL_MM = 100.0
MAX_COORD_MM = 1000.0
MAX_MOUNTING_HOLES = 16
MAX_STANDOFFS = 32
MAX_OPENINGS = 64
MAX_PRINT_ISSUES = 100
MAX_PRINT_PARTS = 50
MAX_NOTES = 4000
MAX_ID_LEN = 80
MAX_LABEL_LEN = 120
MAX_MESSAGE_LEN = 1000
MAX_REVIEW_CHECKS = 64
MAX_REVIEW_NOTES = 10

FIT_TOLERANCE_MM = 0.6
ALIGN_TOLERANCE_MM = 1.5
MIN_STANDOFF_HOLE_MM = 2.8
MIN_STANDOFF_OUTER_MM = 4.5
MIN_CAVITY_CLEARANCE_MM = 0.25
DEFAULT_CLEARANCE_MM = 1.0
MIN_TOP_CLEARANCE_MM = 1.0
MIN_WALL_MM = 0.8
MIN_FEATURE_MM = 0.8
OVERHANG_FLAG_FRACTION = 0.02

DEFAULT_PART_ALLOWANCE_MM = 12.0
PART_HEIGHT_MM: dict[str, float] = {
    "resistor": 6.0,
    "led": 9.0,
    "button": 5.0,
}

FACES = ("left", "right", "front", "back", "top", "bottom")
SIDE_FACES = ("left", "right", "front", "back")
SHAPES = ("rect", "circle")
PURPOSES = ("usb", "power", "button", "vent", "display", "other")
PORT_PURPOSES = ("usb", "power", "button")
NON_PORT_PURPOSES = ("vent", "display", "other")
SEVERITIES = ("error", "warn", "warning", "fix", "info")

# Board templates. Coordinates in the board plane use x (width) and y (depth);
# the enclosure and BuildProgram use X = x, Z = y, Y up. Front is +Z (board y
# positive), back is -Z, left is -X, right is +X. The digital header edge is the
# back, so depth y is the negated y of the shared geometry file.
ARDUINO_UNO_R3_BOARD: dict[str, Any] = {
    "template": "arduino-uno-r3",
    "name": "Arduino Uno R3",
    "width_mm": UNO_R3["width_mm"],
    "depth_mm": UNO_R3["height_mm"],
    "thickness_mm": UNO_R3["thickness_mm"],
    "mounting_holes": [
        {
            "id": f"mh-{index}",
            "x_mm": hole["x_mm"],
            "y_mm": -hole["y_mm"],
            "diameter_mm": hole["diameter_mm"],
        }
        for index, hole in enumerate(UNO_R3["mounting_holes"], start=1)
    ],
    # The R3 reset button is pressed from above, so it gets no side opening.
    "ports": [
        {
            "id": "usb-b",
            "label": "USB-B",
            "purpose": "usb",
            "face": "left",
            "x_mm": -34.29,
            "y_mm": -UNO_R3["connectors"]["usb"]["y_mm"],
            "width_mm": 12.0,
            "height_mm": UNO_R3["connectors"]["usb"]["height_mm"],
            "center_height_above_board_mm": 5.5,
            "overhang_mm": connector_overhang_mm("usb"),
        },
        {
            "id": "dc-jack",
            "label": "DC barrel jack",
            "purpose": "power",
            "face": "left",
            "x_mm": -34.29,
            "y_mm": -UNO_R3["connectors"]["power"]["y_mm"],
            "width_mm": 9.0,
            "height_mm": UNO_R3["connectors"]["power"]["height_mm"],
            "center_height_above_board_mm": 5.5,
            "overhang_mm": connector_overhang_mm("power"),
        },
    ],
}

BOARD_TEMPLATES: dict[str, dict[str, Any]] = {
    ARDUINO_UNO_R3_BOARD["template"]: ARDUINO_UNO_R3_BOARD,
}

DEFAULT_ENCLOSURE_OPTIONS: dict[str, float] = {
    "wall_mm": 2.4,
    "clearance_mm": 1.0,
    "floor_mm": 2.4,
    "lid_mm": 2.4,
    "standoff_height_mm": 6.0,
    "top_clearance_mm": 2.0,
    "lip_mm": 1.5,
    "port_margin_mm": 0.5,
}

OPTION_LIMITS: dict[str, tuple[float, float]] = {
    "wall_mm": (0.8, 20.0),
    "clearance_mm": (0.0, 20.0),
    "floor_mm": (0.8, 20.0),
    "lid_mm": (0.8, 20.0),
    "standoff_height_mm": (0.5, 50.0),
    "top_clearance_mm": (0.0, 50.0),
    "lip_mm": (0.0, 20.0),
    "port_margin_mm": (0.0, 10.0),
}

STANDOFF_OUTER_DIAMETER_MM = 5.5
STANDOFF_HOLE_DIAMETER_MM = 3.2
LIP_WALL_MM = 1.6
LIP_CLEARANCE_MM = 0.3

DEFAULT_REPLICATOR_HOME = os.path.expanduser("~/projects/replicator")
REPLICATOR_TIMEOUT_S = 60
REPLICATOR_MAX_OUTPUT = 64 * 1024

REVIEW_NOTES = [
    "These checks compare the casing package with the saved board model. They cannot replace a test print or a physical fit check.",
    "Kassiter did not slice or print the enclosure and did not verify printer calibration, material shrinkage or screw length.",
]

_CHECK_ISSUE_RE = re.compile(r"^\s*(FIX|WARN)\s+(\S+)\s+(.*?):\s?(.*)$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


class CasingError(Exception):
    """Base class for casing package problems."""


class CasingValidationError(CasingError):
    """Raised when a casing package or stored mechanical record is malformed."""


class CasingJsonError(CasingValidationError):
    """Raised when casing JSON bytes cannot be decoded."""


class CasingTooLarge(CasingError):
    """Raised when a casing package exceeds the 1 MiB limit."""


class MechanicalValidationError(ValueError):
    """Raised when enclosure options or board data are invalid."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _board_geometry(board: dict[str, Any]) -> dict[str, Any]:
    holes = sorted(
        (
            {
                "id": hole["id"],
                "x_mm": round(float(hole["x_mm"]), 4),
                "y_mm": round(float(hole["y_mm"]), 4),
                "diameter_mm": round(float(hole["diameter_mm"]), 4),
            }
            for hole in board["mounting_holes"]
        ),
        key=lambda item: item["id"],
    )
    ports = sorted(
        (
            {
                "id": port["id"],
                "label": port["label"],
                "purpose": port["purpose"],
                "face": port["face"],
                "x_mm": round(float(port["x_mm"]), 4),
                "y_mm": round(float(port["y_mm"]), 4),
                "width_mm": round(float(port["width_mm"]), 4),
                "height_mm": round(float(port["height_mm"]), 4),
                "center_height_above_board_mm": round(
                    float(port["center_height_above_board_mm"]), 4
                ),
            }
            for port in board["ports"]
        ),
        key=lambda item: item["id"],
    )
    return {
        "template": board["template"],
        "width_mm": round(float(board["width_mm"]), 4),
        "depth_mm": round(float(board["depth_mm"]), 4),
        "thickness_mm": round(float(board["thickness_mm"]), 4),
        "mounting_holes": holes,
        "ports": ports,
    }


def board_fingerprint(board: dict[str, Any]) -> str:
    """Return the sha256 hex digest of the canonical board geometry."""
    return hashlib.sha256(_canonical_json(_board_geometry(board)).encode("utf-8")).hexdigest()


def _template_port_top(port: dict[str, Any]) -> float:
    return float(port["center_height_above_board_mm"]) + float(port["height_mm"]) / 2.0


def derive_board(project: dict[str, Any]) -> dict[str, Any]:
    """Derive the board spec for a project, using the first known board template."""
    require_uno(project, "The case tool")
    template = ARDUINO_UNO_R3_BOARD
    raw_boards = project.get("boards") if isinstance(project, dict) else None
    if isinstance(raw_boards, list):
        for entry in raw_boards:
            if not isinstance(entry, dict):
                continue
            candidate = BOARD_TEMPLATES.get(entry.get("template"))
            if candidate is not None:
                template = candidate
                break

    width = float(template["width_mm"])
    depth = float(template["depth_mm"])
    thickness = float(template["thickness_mm"])
    holes = [
        {
            "id": str(hole["id"]),
            "x_mm": float(hole["x_mm"]),
            "y_mm": float(hole["y_mm"]),
            "diameter_mm": float(hole["diameter_mm"]),
        }
        for hole in template["mounting_holes"]
    ]
    ports = [
        {
            "id": str(port["id"]),
            "label": str(port["label"]),
            "purpose": str(port["purpose"]),
            "face": str(port["face"]),
            "x_mm": float(port["x_mm"]),
            "y_mm": float(port["y_mm"]),
            "width_mm": float(port["width_mm"]),
            "height_mm": float(port["height_mm"]),
            "center_height_above_board_mm": float(
                port["center_height_above_board_mm"]
            ),
            "overhang_mm": float(port.get("overhang_mm", 0.0)),
        }
        for port in template["ports"]
    ]
    component_height = max((_template_port_top(port) for port in ports), default=0.0)

    raw_parts = project.get("parts") if isinstance(project, dict) else None
    parts = raw_parts if isinstance(raw_parts, list) else []
    unknown = not parts
    tallest_part = 0.0
    for part in parts:
        if not isinstance(part, dict):
            unknown = True
            continue
        height = PART_HEIGHT_MM.get(part.get("kind"))
        if height is None:
            unknown = True
            continue
        tallest_part = max(tallest_part, height)

    if unknown:
        allowance = DEFAULT_PART_ALLOWANCE_MM
        source = "default"
    else:
        allowance = max(tallest_part, component_height)
        source = "parts"

    core = {
        "template": template["template"],
        "name": template["name"],
        "width_mm": width,
        "depth_mm": depth,
        "thickness_mm": thickness,
        "mounting_holes": holes,
        "ports": ports,
        "board_component_height_mm": round(component_height, 3),
        "part_allowance_mm": round(allowance, 3),
        "part_allowance_source": source,
    }
    core["fingerprint"] = board_fingerprint(core)
    return core


def resolve_options(options: dict[str, Any] | None = None) -> dict[str, float]:
    """Validate and resolve enclosure options against the defaults."""
    resolved = dict(DEFAULT_ENCLOSURE_OPTIONS)
    if options is None:
        return resolved
    if not isinstance(options, dict):
        raise MechanicalValidationError("Enclosure options must be an object.")
    for key, value in options.items():
        if key not in OPTION_LIMITS:
            raise MechanicalValidationError(f"Unknown enclosure option: {key!r}.")
        number = _option_number(value, key)
        low, high = OPTION_LIMITS[key]
        if number < low or number > high:
            raise MechanicalValidationError(
                f"{key} must be between {low:g} and {high:g} mm."
            )
        resolved[key] = number
    return resolved


def _option_number(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MechanicalValidationError(f"{field} must be a number.")
    number = float(value)
    if not math.isfinite(number):
        raise MechanicalValidationError(f"{field} must be a finite number.")
    return number


def _opening_u(board: dict[str, Any], outer: dict[str, Any], port: dict[str, Any]) -> float:
    if port["face"] in ("left", "right"):
        return float(port["y_mm"]) + outer["depth_mm"] / 2.0
    return float(port["x_mm"]) + outer["width_mm"] / 2.0


def _opening_v(
    board: dict[str, Any], options: dict[str, float], port: dict[str, Any]
) -> float:
    return (
        options["floor_mm"]
        + options["standoff_height_mm"]
        + float(board["thickness_mm"])
        + float(port["center_height_above_board_mm"])
    )


def enclosure_spec(
    board: dict[str, Any], options: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Compute enclosure dimensions, standoffs and openings for a board."""
    opts = resolve_options(options)
    outer_w = float(board["width_mm"]) + 2.0 * opts["clearance_mm"] + 2.0 * opts["wall_mm"]
    outer_d = float(board["depth_mm"]) + 2.0 * opts["clearance_mm"] + 2.0 * opts["wall_mm"]
    inner_w = float(board["width_mm"]) + 2.0 * opts["clearance_mm"]
    inner_d = float(board["depth_mm"]) + 2.0 * opts["clearance_mm"]
    interior_h = (
        opts["standoff_height_mm"]
        + float(board["thickness_mm"])
        + float(board["part_allowance_mm"])
        + opts["top_clearance_mm"]
    )
    base_height = opts["floor_mm"] + interior_h
    outer_h = base_height + opts["lid_mm"]
    outer = {
        "width_mm": round(outer_w, 3),
        "depth_mm": round(outer_d, 3),
        "height_mm": round(outer_h, 3),
    }
    inner = {
        "width_mm": round(inner_w, 3),
        "depth_mm": round(inner_d, 3),
        "height_mm": round(interior_h, 3),
    }
    standoffs = []
    for index, hole in enumerate(board["mounting_holes"], start=1):
        standoffs.append(
            {
                "id": f"standoff-{index}",
                "x_mm": round(float(hole["x_mm"]), 3),
                "y_mm": round(float(hole["y_mm"]), 3),
                "height_mm": round(opts["standoff_height_mm"], 3),
                "outer_diameter_mm": STANDOFF_OUTER_DIAMETER_MM,
                "hole_diameter_mm": max(
                    STANDOFF_HOLE_DIAMETER_MM, float(hole["diameter_mm"])
                ),
            }
        )
    openings = []
    for port in board["ports"]:
        face = port["face"]
        if face not in SIDE_FACES:
            raise MechanicalValidationError(
                f"Port {port['id']!r} uses face {face!r}; enclosure cutouts support side faces only."
            )
        width = float(port["width_mm"]) + 2.0 * opts["port_margin_mm"]
        height = float(port["height_mm"]) + 2.0 * opts["port_margin_mm"]
        center_v = _opening_v(board, opts, port)
        if float(port.get("overhang_mm", 0.0)) > opts["clearance_mm"]:
            # The socket sticks out through the wall, so the slot runs up to the
            # rim. The board then drops straight in and the lid closes the slot.
            bottom = center_v - height / 2.0
            height = base_height - bottom
            center_v = (base_height + bottom) / 2.0
        openings.append(
            {
                "id": f"opening-{port['id']}",
                "label": port["label"],
                "face": face,
                "shape": "rect",
                "center_u_mm": round(_opening_u(board, outer, port), 3),
                "center_v_mm": round(center_v, 3),
                "width_mm": round(width, 3),
                "height_mm": round(height, 3),
                "purpose": port["purpose"],
            }
        )
    spec: dict[str, Any] = {
        "options": opts,
        "outer": outer,
        "inner": inner,
        "wall_mm": opts["wall_mm"],
        "floor_mm": opts["floor_mm"],
        "lid_mm": opts["lid_mm"],
        "base_height_mm": round(base_height, 3),
        "standoffs": standoffs,
        "openings": openings,
    }
    return spec


def _enclosure_record(spec: dict[str, Any]) -> dict[str, Any]:
    return {
        "outer": copy.deepcopy(spec["outer"]),
        "wall_mm": spec["wall_mm"],
        "floor_mm": spec["floor_mm"],
        "lid_mm": spec["lid_mm"],
        "inner": copy.deepcopy(spec["inner"]),
        "standoffs": copy.deepcopy(spec["standoffs"]),
        "openings": copy.deepcopy(spec["openings"]),
    }


def _opening_cutout_op(
    opening: dict[str, Any],
    outer: dict[str, Any],
    wall_mm: float,
    base_height_mm: float,
) -> dict[str, Any]:
    face = opening["face"]
    u = float(opening["center_u_mm"])
    v = float(opening["center_v_mm"])
    height = float(opening["height_mm"])
    if opening["shape"] == "circle":
        # Circle cutouts are approximated by their bounding square in the program.
        width = float(opening["diameter_mm"])
        height = float(opening["diameter_mm"])
    else:
        width = float(opening["width_mm"])
    overshoot = 1.0
    if v + height / 2.0 >= base_height_mm - 0.001:
        # Cut past the rim so the boolean leaves no thin skin on top.
        height += overshoot
        v += overshoot / 2.0
    outer_w = float(outer["width_mm"])
    outer_d = float(outer["depth_mm"])
    if face == "left":
        size = [wall_mm + 2.0 * overshoot, height, width]
        translate = [-outer_w / 2.0 + wall_mm / 2.0, v, u - outer_d / 2.0]
    elif face == "right":
        size = [wall_mm + 2.0 * overshoot, height, width]
        translate = [outer_w / 2.0 - wall_mm / 2.0, v, u - outer_d / 2.0]
    elif face == "front":
        size = [width, height, wall_mm + 2.0 * overshoot]
        translate = [u - outer_w / 2.0, v, outer_d / 2.0 - wall_mm / 2.0]
    elif face == "back":
        size = [width, height, wall_mm + 2.0 * overshoot]
        translate = [u - outer_w / 2.0, v, -outer_d / 2.0 + wall_mm / 2.0]
    else:
        raise MechanicalValidationError(
            f"Opening face {face!r} is not supported for side wall cutouts."
        )
    safe_id = re.sub(r"[^A-Za-z0-9_-]+", "-", opening["id"]).strip("-") or "opening"
    return {
        "id": f"cutout_{safe_id}",
        "op": "box",
        "label": f"{opening['label']} cutout",
        "component": "base",
        "material": "petg_black",
        "params": {
            "size": [round(value, 3) for value in size],
            "translate": [round(value, 3) for value in translate],
        },
    }


def build_enclosure(
    project: dict[str, Any], options: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Build a printable Replicator BuildProgram for base and lid.

    The base and the lid sit side by side on the print plane (Y up), the lid
    with its optional lip pointing up so both parts print without supports.
    """
    board = derive_board(project)
    spec = enclosure_spec(board, options)
    opts = spec["options"]
    outer = spec["outer"]
    inner = spec["inner"]
    wall = float(opts["wall_mm"])
    floor = float(opts["floor_mm"])
    lid = float(opts["lid_mm"])
    standoff_height = float(opts["standoff_height_mm"])
    lip = float(opts["lip_mm"])
    outer_w = float(outer["width_mm"])
    outer_d = float(outer["depth_mm"])
    inner_w = float(inner["width_mm"])
    inner_d = float(inner["depth_mm"])
    interior_h = float(inner["height_mm"])
    base_height = float(spec["base_height_mm"])

    ops: list[dict[str, Any]] = [
        {
            "id": "base_outer",
            "op": "box",
            "label": "Base outer block",
            "component": "base",
            "material": "petg_black",
            "params": {
                "size": [round(outer_w, 3), round(base_height, 3), round(outer_d, 3)],
                "translate": [0, round(base_height / 2.0, 3), 0],
            },
        },
        {
            "id": "base_cavity",
            "op": "box",
            "label": "Base cavity",
            "component": "base",
            "material": "petg_black",
            "params": {
                "size": [round(inner_w, 3), round(interior_h, 3), round(inner_d, 3)],
                "translate": [0, round(floor + interior_h / 2.0, 3), 0],
            },
        },
        {
            "id": "base_tray",
            "op": "boolean",
            "label": "Open-top tray",
            "component": "base",
            "material": "petg_black",
            "inputs": ["base_outer", "base_cavity"],
            "params": {"mode": "difference"},
        },
    ]

    standoff_ids: list[str] = []
    for index, standoff in enumerate(spec["standoffs"], start=1):
        op_id = f"standoff_{index}"
        standoff_ids.append(op_id)
        ops.append(
            {
                "id": op_id,
                "op": "cylinder",
                "label": f"Standoff {index}",
                "component": "base",
                "material": "petg_black",
                "params": {
                    "radius": round(float(standoff["outer_diameter_mm"]) / 2.0, 3),
                    "height": round(standoff_height, 3),
                    "segments": 32,
                    "translate": [
                        round(float(standoff["x_mm"]), 3),
                        round(floor + standoff_height / 2.0, 3),
                        round(float(standoff["y_mm"]), 3),
                    ],
                },
            }
        )

    if standoff_ids:
        ops.append(
            {
                "id": "base_standoffs",
                "op": "boolean",
                "label": "Tray with standoffs",
                "component": "base",
                "material": "petg_black",
                "inputs": ["base_tray", *standoff_ids],
                "params": {"mode": "union"},
            }
        )
        hole_points = [
            [
                round(float(hole["x_mm"]), 3),
                0,
                round(float(hole["y_mm"]), 3),
            ]
            for hole in board["mounting_holes"]
        ]
        ops.append(
            {
                "id": "base_mounting_holes",
                "op": "hole",
                "label": "M3 standoff screw holes",
                "component": "base",
                "material": "petg_black",
                "input": "base_standoffs",
                "params": {
                    "size": "M3",
                    "fit": "close",
                    "axis": "y",
                    "segments": 32,
                    "at": hole_points,
                },
            }
        )
        base_with_holes = "base_mounting_holes"
    else:
        base_with_holes = "base_tray"

    cutters = [
        _opening_cutout_op(opening, outer, wall, spec["base_height_mm"]) for opening in spec["openings"]
    ]
    if cutters:
        ops.extend(cutters)
        cutout_inputs = [base_with_holes, *[cutter["id"] for cutter in cutters]]
        ops.append(
            {
                "id": "base",
                "op": "boolean",
                "label": "Enclosure base",
                "component": "base",
                "material": "petg_black",
                "inputs": cutout_inputs,
                "params": {"mode": "difference"},
            }
        )
    else:
        ops.append(
            {
                "id": "base",
                "op": "transform",
                "label": "Enclosure base",
                "component": "base",
                "material": "petg_black",
                "input": base_with_holes,
                "params": {},
            }
        )

    lid_x = outer_w
    ops.append(
        {
            "id": "lid_plate",
            "op": "box",
            "label": "Lid plate",
            "component": "lid",
            "material": "petg_black",
            "params": {
                "size": [round(outer_w, 3), round(lid, 3), round(outer_d, 3)],
                "translate": [round(lid_x, 3), round(lid / 2.0, 3), 0],
            },
        }
    )
    if lip > 0:
        lip_outer_w = inner_w - 2.0 * LIP_CLEARANCE_MM
        lip_outer_d = inner_d - 2.0 * LIP_CLEARANCE_MM
        lip_inner_w = lip_outer_w - 2.0 * LIP_WALL_MM
        lip_inner_d = lip_outer_d - 2.0 * LIP_WALL_MM
        if lip_inner_w <= 0 or lip_inner_d <= 0:
            raise MechanicalValidationError(
                "Lid lip does not fit inside the cavity; reduce lip_mm or wall thickness."
            )
        ops.extend(
            [
                {
                    "id": "lid_lip_outer",
                    "op": "box",
                    "label": "Lid lip outer",
                    "component": "lid",
                    "material": "petg_black",
                    "params": {
                        "size": [
                            round(lip_outer_w, 3),
                            round(lip, 3),
                            round(lip_outer_d, 3),
                        ],
                        "translate": [
                            round(lid_x, 3),
                            round(lid + lip / 2.0, 3),
                            0,
                        ],
                    },
                },
                {
                    "id": "lid_lip_inner",
                    "op": "box",
                    "label": "Lid lip inner",
                    "component": "lid",
                    "material": "petg_black",
                    "params": {
                        "size": [
                            round(lip_inner_w, 3),
                            round(lip + 2.0, 3),
                            round(lip_inner_d, 3),
                        ],
                        "translate": [
                            round(lid_x, 3),
                            round(lid + lip / 2.0, 3),
                            0,
                        ],
                    },
                },
                {
                    "id": "lid_lip",
                    "op": "boolean",
                    "label": "Lid lip ring",
                    "component": "lid",
                    "material": "petg_black",
                    "inputs": ["lid_lip_outer", "lid_lip_inner"],
                    "params": {"mode": "difference"},
                },
                {
                    "id": "lid",
                    "op": "boolean",
                    "label": "Enclosure lid",
                    "component": "lid",
                    "material": "petg_black",
                    "inputs": ["lid_plate", "lid_lip"],
                    "params": {"mode": "union"},
                },
            ]
        )
    else:
        ops.append(
            {
                "id": "lid",
                "op": "transform",
                "label": "Enclosure lid",
                "component": "lid",
                "material": "petg_black",
                "input": "lid_plate",
                "params": {},
            }
        )

    return {
        "version": 1,
        "name": f"{board['name']} enclosure",
        "units": "mm",
        "summary": (
            "Two-part printed enclosure with standoffs, M3 screw holes and port cutouts. "
            "The base and the lid sit side by side on the print plane."
        ),
        "components": [
            {
                "id": "base",
                "label": "Enclosure base",
                "role": "Tray with four standoffs, M3 screw holes and port cutouts",
            },
            {
                "id": "lid",
                "label": "Enclosure lid",
                "role": "Outer lid with optional locating lip",
            },
        ],
        "materials": {
            "petg_black": {
                "base_color": [0.05, 0.06, 0.06],
                "metalness": 0.0,
                "roughness": 0.5,
            }
        },
        "ops": ops,
    }


def build_casing_package(
    project: dict[str, Any],
    options: dict[str, Any] | None = None,
    print_report: dict[str, Any] | None = None,
    *,
    captured_at: str | None = None,
    source_tool: str = "kassiter",
    source_version: str = __version__,
    notes: str | None = None,
) -> dict[str, Any]:
    """Build a kassiter-casing/v1 package matching build_enclosure(project, options)."""
    board = derive_board(project)
    spec = enclosure_spec(board, options)
    package: dict[str, Any] = {
        "format": CASING_FORMAT,
        "version": CASING_VERSION,
        "captured_at": captured_at or _utc_now(),
        "units": CASING_UNITS,
        "source": {"tool": source_tool, "version": source_version},
        "board": {
            "width_mm": board["width_mm"],
            "depth_mm": board["depth_mm"],
            "thickness_mm": board["thickness_mm"],
            "mounting_holes": copy.deepcopy(board["mounting_holes"]),
            "fingerprint": board["fingerprint"],
        },
        "enclosure": _enclosure_record(spec),
    }
    if print_report is not None:
        package["print_report"] = copy.deepcopy(print_report)
    if notes is not None:
        package["notes"] = notes
    return package


# ---------------------------------------------------------------------------
# Replicator subprocess helper


def _replicator_paths(home: str | Path | None = None) -> tuple[Path, Path | None, str | None]:
    root = Path(
        home
        if home is not None
        else os.environ.get("KASSITER_REPLICATOR_HOME", DEFAULT_REPLICATOR_HOME)
    )
    if not root.is_dir():
        return root, None, f"Replicator checkout not found at {root}."
    if not (root / "tools" / "check.py").is_file() or not (
        root / "tools" / "printcheck.py"
    ).is_file():
        return root, None, f"Replicator tools are missing under {root / 'tools'}."
    override = os.environ.get("KASSITER_REPLICATOR_PYTHON")
    if override:
        python = Path(override)
        if not python.is_file() or not os.access(python, os.X_OK):
            return root, None, f"KASSITER_REPLICATOR_PYTHON is not executable: {python}."
        return root, python, None
    python = root / ".venv" / "bin" / "python"
    if python.is_file() and os.access(python, os.X_OK):
        return root, python, None
    return root, None, f"Replicator Python not found at {python}; set KASSITER_REPLICATOR_PYTHON."


def _run_bounded(
    command: list[str], cwd: Path, timeout_s: float
) -> tuple[int, str, str, bool, str | None]:
    env = dict(os.environ)
    env.setdefault("CUDA_VISIBLE_DEVICES", "")
    try:
        completed = subprocess.run(
            command,
            cwd=str(cwd),
            capture_output=True,
            timeout=timeout_s,
            check=False,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return -1, "", "", False, f"Replicator command timed out after {timeout_s:g} s."
    except OSError as exc:
        return -1, "", "", False, f"Could not run Replicator: {exc}"
    stdout = completed.stdout[:REPLICATOR_MAX_OUTPUT].decode("utf-8", "replace")
    stderr = completed.stderr[:REPLICATOR_MAX_OUTPUT].decode("utf-8", "replace")
    truncated = (
        len(completed.stdout) > REPLICATOR_MAX_OUTPUT
        or len(completed.stderr) > REPLICATOR_MAX_OUTPUT
    )
    return completed.returncode, stdout, stderr, truncated, None


def _parse_check_output(stdout: str, returncode: int) -> dict[str, Any]:
    lines = [line for line in stdout.splitlines() if line.strip()]
    summary_line = lines[0][:300] if lines else ""
    issues: list[dict[str, Any]] = []
    for line in lines[1:]:
        match = _CHECK_ISSUE_RE.match(line)
        if match is None:
            continue
        severity = "error" if match.group(1) == "FIX" else "warn"
        kind = match.group(2)[:80]
        subject = match.group(3).strip()
        subject = "" if subject == "-" else subject[:200]
        message = match.group(4).strip()[:MAX_MESSAGE_LEN] or kind
        issues.append(
            {
                "severity": severity,
                "kind": kind,
                "subject": subject,
                "message": message,
            }
        )
    if not lines:
        issues.append(
            {
                "severity": "error",
                "kind": "program",
                "subject": "",
                "message": f"Replicator check exited with code {returncode} and no output.",
            }
        )
    elif not issues and returncode != 0:
        issues.append(
            {
                "severity": "error",
                "kind": "program",
                "subject": "",
                "message": summary_line[:MAX_MESSAGE_LEN] or "Replicator rejected the program.",
            }
        )
    blocking = sum(1 for issue in issues if issue["severity"] == "error")
    return {
        "ok": returncode == 0 and blocking == 0,
        "blocking": blocking,
        "summary_line": summary_line,
        "issues": issues,
    }


def _round_optional(value: Any, digits: int = 3) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return round(number, digits)


def normalize_print_report(raw: dict[str, Any]) -> dict[str, Any]:
    """Convert a Replicator printcheck JSON report into the casing schema."""
    raw_parts = raw.get("parts") if isinstance(raw.get("parts"), list) else []
    parts: list[dict[str, Any]] = []
    for item in raw_parts[:MAX_PRINT_PARTS]:
        if not isinstance(item, dict):
            continue
        part: dict[str, Any] = {
            "id": str(item.get("id", ""))[:MAX_ID_LEN],
            "label": str(item.get("label", ""))[:200],
            "component": str(item.get("component", ""))[:MAX_ID_LEN],
            "overhang_mm2": round(float(item.get("overhang_mm2", 0.0) or 0.0), 1),
            "overhang_fraction": round(float(item.get("overhang_fraction", 0.0) or 0.0), 4),
            "wall_p05_mm": _round_optional(item.get("wall_p05_mm")),
            "wall_min_mm": _round_optional(item.get("wall_min_mm")),
            "wall_samples": int(item.get("wall_samples", 0) or 0),
            "feature_mm": round(float(item.get("feature_mm", 0.0) or 0.0), 3),
        }
        if part["id"]:
            parts.append(part)
    raw_issues = raw.get("issues") if isinstance(raw.get("issues"), list) else []
    issues: list[dict[str, Any]] = []
    for item in raw_issues[:MAX_PRINT_ISSUES]:
        if not isinstance(item, dict):
            continue
        severity = str(item.get("severity", "warn")).lower()
        if severity not in SEVERITIES:
            severity = "warn"
        issues.append(
            {
                "severity": severity,
                "kind": str(item.get("kind", "print"))[:80],
                "subject": str(item.get("subject", ""))[:200],
                "message": str(item.get("message", ""))[:MAX_MESSAGE_LEN],
            }
        )
    walls = [p["wall_min_mm"] for p in parts if p["wall_min_mm"] is not None]
    features = [p["feature_mm"] for p in parts if p["feature_mm"] > 0]
    overhang = round(sum(float(p["overhang_mm2"]) for p in parts), 1)
    wall_min = round(min(walls), 3) if walls else None
    feature_min = round(min(features), 3) if features else 0.0
    blocking = any(issue["severity"] in ("error", "fix") for issue in issues)
    return {
        "ok": not blocking,
        "wall_min_mm": wall_min,
        "overhang_mm2": overhang,
        "feature_mm": feature_min,
        "issues": issues,
        "parts": parts,
    }


def check_program_with_replicator(
    program: dict[str, Any],
    *,
    home: str | Path | None = None,
    timeout_s: float = REPLICATOR_TIMEOUT_S,
) -> dict[str, Any]:
    """Run Replicator check and printcheck on a program; never raises on tool failure."""
    root, python, reason = _replicator_paths(home)
    if python is None:
        return {
            "available": False,
            "ok": None,
            "warning": reason or "Replicator is not available.",
            "check": None,
            "print_report": None,
        }
    with tempfile.TemporaryDirectory(prefix="kassiter-enclosure-") as tmp:
        program_path = Path(tmp) / "enclosure.replicator.json"
        program_path.write_text(json.dumps(program, indent=2) + "\n", encoding="utf-8")
        code, stdout, stderr, truncated, error = _run_bounded(
            [str(python), "-m", "tools.check", str(program_path)],
            root,
            timeout_s,
        )
        if error is not None:
            return {
                "available": False,
                "ok": None,
                "warning": error,
                "check": None,
                "print_report": None,
            }
        check = _parse_check_output(stdout, code)
        check["truncated"] = truncated
        if stderr.strip() and not check["issues"]:
            check["stderr"] = stderr.strip()[:500]
        pcode, pstdout, pstderr, ptruncated, perror = _run_bounded(
            [str(python), "-m", "tools.printcheck", str(program_path), "--json"],
            root,
            timeout_s,
        )
        warning: str | None = None
        print_report: dict[str, Any] | None = None
        if perror is not None:
            warning = perror
        elif pcode != 0:
            detail = pstderr.strip() or pstdout.strip() or f"exit code {pcode}"
            warning = f"Replicator printcheck failed: {detail[:300]}"
        else:
            try:
                raw_report = json.loads(pstdout)
            except json.JSONDecodeError:
                warning = "Replicator printcheck returned invalid JSON."
            else:
                if isinstance(raw_report, dict):
                    print_report = normalize_print_report(raw_report)
                else:
                    warning = "Replicator printcheck returned an unexpected report."
        ok = bool(check["ok"] and print_report is not None and print_report["ok"])
        return {
            "available": True,
            "ok": ok,
            "warning": warning,
            "check": check,
            "print_report": print_report,
            "printcheck_truncated": ptruncated,
        }


# ---------------------------------------------------------------------------
# Casing package validation


def _fail(message: str) -> None:
    raise CasingValidationError(message)


def _object(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        _fail(f"{field} must be an object.")
    return value


def _expect_keys(
    value: Any,
    field: str,
    required: tuple[str, ...],
    optional: tuple[str, ...] = (),
) -> dict[str, Any]:
    obj = _object(value, field)
    allowed = set(required) | set(optional)
    extra = sorted(key for key in obj if key not in allowed)
    if extra:
        _fail(f"{field} has unknown field(s): {', '.join(extra)}.")
    missing = sorted(key for key in required if key not in obj)
    if missing:
        _fail(f"{field} is missing field(s): {', '.join(missing)}.")
    return obj


def _number(
    value: Any,
    field: str,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _fail(f"{field} must be a number.")
    number = float(value)
    if not math.isfinite(number):
        _fail(f"{field} must be a finite number.")
    if minimum is not None and number < minimum - 1e-12:
        _fail(f"{field} must be at least {minimum:g}.")
    if maximum is not None and number > maximum + 1e-12:
        _fail(f"{field} must be at most {maximum:g}.")
    return number


def _integer(value: Any, field: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        _fail(f"{field} must be an integer.")
    if value < minimum or value > maximum:
        _fail(f"{field} must be between {minimum} and {maximum}.")
    return value


def _string(
    value: Any,
    field: str,
    max_len: int,
    *,
    allow_empty: bool = False,
    allowed: tuple[str, ...] | None = None,
) -> str:
    if not isinstance(value, str):
        _fail(f"{field} must be a string.")
    if not allow_empty and not value.strip():
        _fail(f"{field} must be a non-empty string.")
    if len(value) > max_len:
        _fail(f"{field} must be at most {max_len} characters.")
    if allowed is not None and value not in allowed:
        _fail(f"{field} must be one of: {', '.join(allowed)}.")
    return value


def _timestamp(value: Any, field: str) -> str:
    text = _string(value, field, 64)
    candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        datetime.fromisoformat(candidate)
    except ValueError:
        _fail(f"{field} must be an ISO 8601 timestamp.")
    return text


def _list(value: Any, field: str, maximum: int) -> list[Any]:
    if not isinstance(value, list):
        _fail(f"{field} must be a list.")
    if len(value) > maximum:
        _fail(f"{field} can have at most {maximum} entries.")
    return value


def _unique_ids(items: list[dict[str, Any]], field: str) -> None:
    seen: set[str] = set()
    for index, item in enumerate(items):
        item_id = item["id"]
        if item_id in seen:
            _fail(f"{field}[{index}].id is duplicated: {item_id!r}.")
        seen.add(item_id)


def _validate_dimensions(value: Any, field: str) -> None:
    obj = _expect_keys(value, field, ("width_mm", "depth_mm", "height_mm"))
    for key in ("width_mm", "depth_mm", "height_mm"):
        _number(obj[key], f"{field}.{key}", MIN_DIM_MM, MAX_DIM_MM)


def _validate_source(value: Any) -> None:
    source = _expect_keys(
        value, "source", ("tool", "version"), ("program_revision",)
    )
    _string(source["tool"], "source.tool", MAX_ID_LEN)
    _string(source["version"], "source.version", 40)
    if "program_revision" in source:
        revision = source["program_revision"]
        if isinstance(revision, bool) or not isinstance(revision, (str, int)):
            _fail("source.program_revision must be a string or integer.")
        if isinstance(revision, str) and len(revision) > 100:
            _fail("source.program_revision must be at most 100 characters.")
        if isinstance(revision, int) and revision < 0:
            _fail("source.program_revision must be non-negative.")


def _validate_board(value: Any) -> None:
    board = _expect_keys(
        value,
        "board",
        ("width_mm", "depth_mm", "thickness_mm", "mounting_holes", "fingerprint"),
    )
    _number(board["width_mm"], "board.width_mm", MIN_DIM_MM, MAX_DIM_MM)
    _number(board["depth_mm"], "board.depth_mm", MIN_DIM_MM, MAX_DIM_MM)
    _number(board["thickness_mm"], "board.thickness_mm", MIN_DIM_MM, MAX_WALL_MM)
    fingerprint = _string(board["fingerprint"], "board.fingerprint", 64)
    if _HEX64_RE.fullmatch(fingerprint) is None:
        _fail("board.fingerprint must be a 64-character lowercase sha256 hex digest.")
    holes = _list(board["mounting_holes"], "board.mounting_holes", MAX_MOUNTING_HOLES)
    cleaned: list[dict[str, Any]] = []
    for index, item in enumerate(holes):
        field = f"board.mounting_holes[{index}]"
        hole = _expect_keys(
            item, field, ("id", "x_mm", "y_mm", "diameter_mm")
        )
        hole_id = _string(hole["id"], f"{field}.id", MAX_ID_LEN)
        _number(hole["x_mm"], f"{field}.x_mm", -MAX_COORD_MM, MAX_COORD_MM)
        _number(hole["y_mm"], f"{field}.y_mm", -MAX_COORD_MM, MAX_COORD_MM)
        _number(hole["diameter_mm"], f"{field}.diameter_mm", MIN_DIM_MM, MAX_WALL_MM)
        cleaned.append({"id": hole_id})
    _unique_ids(cleaned, "board.mounting_holes")


def _validate_opening(item: Any, field: str) -> str:
    opening = _expect_keys(
        item,
        field,
        ("id", "label", "face", "shape", "center_u_mm", "center_v_mm", "purpose"),
        ("width_mm", "height_mm", "diameter_mm"),
    )
    opening_id = _string(opening["id"], f"{field}.id", MAX_ID_LEN)
    _string(opening["label"], f"{field}.label", MAX_LABEL_LEN)
    _string(opening["face"], f"{field}.face", 16, allowed=FACES)
    shape = _string(opening["shape"], f"{field}.shape", 16, allowed=SHAPES)
    _number(opening["center_u_mm"], f"{field}.center_u_mm", -MAX_COORD_MM, MAX_COORD_MM)
    _number(opening["center_v_mm"], f"{field}.center_v_mm", -MAX_COORD_MM, MAX_COORD_MM)
    _string(opening["purpose"], f"{field}.purpose", 16, allowed=PURPOSES)
    if shape == "rect":
        if "diameter_mm" in opening:
            _fail(f"{field}.diameter_mm is only valid for circle openings.")
        if "width_mm" not in opening or "height_mm" not in opening:
            _fail(f"{field} with shape 'rect' needs width_mm and height_mm.")
        _number(opening["width_mm"], f"{field}.width_mm", MIN_DIM_MM, MAX_DIM_MM)
        _number(opening["height_mm"], f"{field}.height_mm", MIN_DIM_MM, MAX_DIM_MM)
    else:
        if "diameter_mm" not in opening:
            _fail(f"{field} with shape 'circle' needs diameter_mm.")
        _number(opening["diameter_mm"], f"{field}.diameter_mm", MIN_DIM_MM, MAX_DIM_MM)
        for key in ("width_mm", "height_mm"):
            if key in opening:
                _number(opening[key], f"{field}.{key}", MIN_DIM_MM, MAX_DIM_MM)
    return opening_id


def _validate_enclosure(value: Any) -> None:
    enclosure = _expect_keys(
        value,
        "enclosure",
        (
            "outer",
            "wall_mm",
            "floor_mm",
            "lid_mm",
            "inner",
            "standoffs",
            "openings",
        ),
    )
    _validate_dimensions(enclosure["outer"], "enclosure.outer")
    _validate_dimensions(enclosure["inner"], "enclosure.inner")
    _number(enclosure["wall_mm"], "enclosure.wall_mm", MIN_DIM_MM, MAX_WALL_MM)
    _number(enclosure["floor_mm"], "enclosure.floor_mm", MIN_DIM_MM, MAX_WALL_MM)
    _number(enclosure["lid_mm"], "enclosure.lid_mm", MIN_DIM_MM, MAX_WALL_MM)

    standoffs = _list(enclosure["standoffs"], "enclosure.standoffs", MAX_STANDOFFS)
    standoff_ids: list[dict[str, Any]] = []
    for index, item in enumerate(standoffs):
        field = f"enclosure.standoffs[{index}]"
        standoff = _expect_keys(
            item,
            field,
            (
                "id",
                "x_mm",
                "y_mm",
                "height_mm",
                "outer_diameter_mm",
                "hole_diameter_mm",
            ),
        )
        standoff_id = _string(standoff["id"], f"{field}.id", MAX_ID_LEN)
        _number(standoff["x_mm"], f"{field}.x_mm", -MAX_COORD_MM, MAX_COORD_MM)
        _number(standoff["y_mm"], f"{field}.y_mm", -MAX_COORD_MM, MAX_COORD_MM)
        _number(standoff["height_mm"], f"{field}.height_mm", MIN_DIM_MM, MAX_DIM_MM)
        _number(
            standoff["outer_diameter_mm"],
            f"{field}.outer_diameter_mm",
            MIN_DIM_MM,
            MAX_WALL_MM,
        )
        _number(
            standoff["hole_diameter_mm"],
            f"{field}.hole_diameter_mm",
            MIN_DIM_MM,
            MAX_WALL_MM,
        )
        standoff_ids.append({"id": standoff_id})
    _unique_ids(standoff_ids, "enclosure.standoffs")

    openings = _list(enclosure["openings"], "enclosure.openings", MAX_OPENINGS)
    opening_ids = [
        {"id": _validate_opening(item, f"enclosure.openings[{index}]")}
        for index, item in enumerate(openings)
    ]
    _unique_ids(opening_ids, "enclosure.openings")


def _validate_print_issue(item: Any, field: str) -> None:
    issue = _expect_keys(
        item, field, ("severity", "kind", "subject", "message")
    )
    _string(issue["severity"], f"{field}.severity", 16, allowed=SEVERITIES)
    _string(issue["kind"], f"{field}.kind", 80)
    _string(issue["subject"], f"{field}.subject", 200, allow_empty=True)
    _string(issue["message"], f"{field}.message", MAX_MESSAGE_LEN)


def _validate_print_part(item: Any, field: str) -> None:
    part = _expect_keys(
        item,
        field,
        ("id",),
        (
            "label",
            "component",
            "overhang_mm2",
            "overhang_fraction",
            "wall_p05_mm",
            "wall_min_mm",
            "wall_samples",
            "feature_mm",
        ),
    )
    _string(part["id"], f"{field}.id", MAX_ID_LEN)
    for key in ("label", "component"):
        if key in part:
            _string(part[key], f"{field}.{key}", 200, allow_empty=True)
    if "overhang_mm2" in part:
        _number(part["overhang_mm2"], f"{field}.overhang_mm2", 0.0, 1e7)
    if "overhang_fraction" in part:
        _number(part["overhang_fraction"], f"{field}.overhang_fraction", 0.0, 1.0)
    for key in ("wall_p05_mm", "wall_min_mm"):
        if key in part and part[key] is not None:
            _number(part[key], f"{field}.{key}", 0.0, MAX_DIM_MM)
    if "wall_samples" in part:
        _integer(part["wall_samples"], f"{field}.wall_samples", 0, 1000000)
    if "feature_mm" in part:
        _number(part["feature_mm"], f"{field}.feature_mm", 0.0, MAX_DIM_MM)


def _validate_print_report(value: Any) -> None:
    report = _expect_keys(
        value,
        "print_report",
        ("ok", "wall_min_mm", "overhang_mm2", "feature_mm", "issues"),
        ("parts",),
    )
    if not isinstance(report["ok"], bool):
        _fail("print_report.ok must be a boolean.")
    if report["wall_min_mm"] is not None:
        _number(report["wall_min_mm"], "print_report.wall_min_mm", 0.0, MAX_DIM_MM)
    _number(report["overhang_mm2"], "print_report.overhang_mm2", 0.0, 1e7)
    _number(report["feature_mm"], "print_report.feature_mm", 0.0, MAX_DIM_MM)
    issues = _list(report["issues"], "print_report.issues", MAX_PRINT_ISSUES)
    for index, item in enumerate(issues):
        _validate_print_issue(item, f"print_report.issues[{index}]")
    if "parts" in report:
        parts = _list(report["parts"], "print_report.parts", MAX_PRINT_PARTS)
        for index, item in enumerate(parts):
            _validate_print_part(item, f"print_report.parts[{index}]")


def validate_casing_package(package: Any) -> dict[str, Any]:
    """Validate a kassiter-casing/v1 package in memory and return it."""
    if not isinstance(package, dict):
        _fail("Casing package must be an object.")
    data = _expect_keys(
        package,
        "package",
        ("format", "version", "captured_at", "units", "source", "board", "enclosure"),
        ("print_report", "notes"),
    )
    if data["format"] != CASING_FORMAT:
        _fail(f"format must be {CASING_FORMAT!r}.")
    if isinstance(data["version"], bool) or not isinstance(data["version"], int):
        _fail("version must be an integer.")
    if data["version"] != CASING_VERSION:
        _fail(f"version must be {CASING_VERSION}; got {data['version']}.")
    if data["units"] != CASING_UNITS:
        _fail(f"units must be {CASING_UNITS!r}.")
    _timestamp(data["captured_at"], "captured_at")
    _validate_source(data["source"])
    _validate_board(data["board"])
    _validate_enclosure(data["enclosure"])
    if "print_report" in data and data["print_report"] is not None:
        _validate_print_report(data["print_report"])
    if "notes" in data:
        _string(data["notes"], "notes", MAX_NOTES, allow_empty=True)
    return package


def parse_casing_package_bytes(raw: bytes) -> Any:
    """Decode bounded casing JSON bytes; does not validate the schema."""
    if not isinstance(raw, (bytes, bytearray, memoryview)):
        raise CasingJsonError("Casing package must be JSON bytes.")
    data = bytes(raw)
    if len(data) > MAX_CASING_BYTES:
        raise CasingTooLarge(
            f"Casing package is {len(data)} bytes; the limit is {MAX_CASING_BYTES} bytes."
        )
    if not data:
        raise CasingJsonError("Casing package is empty.")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CasingJsonError("Casing package must be UTF-8 JSON.") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise CasingJsonError("Casing package must be valid JSON.") from exc
    except RecursionError as exc:
        raise CasingJsonError("Casing package is nested too deeply.") from exc


def package_json_size(package: Any) -> int:
    try:
        return len(json.dumps(package, ensure_ascii=False).encode("utf-8"))
    except (RecursionError, ValueError) as exc:
        raise CasingValidationError("Casing package is nested too deeply.") from exc


def validate_review(review: Any) -> dict[str, Any]:
    """Validate a stored review object."""
    data = _expect_keys(
        review, "review", ("status", "summary", "checks", "notes")
    )
    status = _string(data["status"], "review.status", 16, allowed=("ok", "warn", "error"))
    summary = _expect_keys(
        data["summary"], "review.summary", ("ok", "warn", "error", "total")
    )
    counts: dict[str, int] = {}
    for key in ("ok", "warn", "error", "total"):
        counts[key] = _integer(summary[key], f"review.summary.{key}", 0, 10000)
    if counts["total"] != counts["ok"] + counts["warn"] + counts["error"]:
        _fail("review.summary.total must equal ok + warn + error.")
    checks = _list(data["checks"], "review.checks", MAX_REVIEW_CHECKS)
    seen: set[str] = set()
    tallied = {"ok": 0, "warn": 0, "error": 0}
    for index, item in enumerate(checks):
        field = f"review.checks[{index}]"
        check = _expect_keys(
            item,
            field,
            ("id", "severity", "title", "message", "suggestion", "subject"),
        )
        check_id = _string(check["id"], f"{field}.id", MAX_ID_LEN)
        if check_id in seen:
            _fail(f"{field}.id is duplicated: {check_id!r}.")
        seen.add(check_id)
        severity = _string(
            check["severity"], f"{field}.severity", 16, allowed=("ok", "warn", "error")
        )
        tallied[severity] += 1
        _string(check["title"], f"{field}.title", 200)
        _string(check["message"], f"{field}.message", MAX_MESSAGE_LEN)
        _string(check["suggestion"], f"{field}.suggestion", MAX_MESSAGE_LEN, allow_empty=True)
        _string(check["subject"], f"{field}.subject", 200, allow_empty=True)
    if counts["total"] != len(checks):
        _fail("review.summary.total must match the number of checks.")
    if (
        counts["ok"] != tallied["ok"]
        or counts["warn"] != tallied["warn"]
        or counts["error"] != tallied["error"]
    ):
        _fail("review.summary counts must match the check severities.")
    expected_status = "error" if tallied["error"] else ("warn" if tallied["warn"] else "ok")
    if status != expected_status:
        _fail(f"review.status must be {expected_status!r} for these checks.")
    notes = _list(data["notes"], "review.notes", MAX_REVIEW_NOTES)
    for index, note in enumerate(notes):
        _string(note, f"review.notes[{index}]", MAX_MESSAGE_LEN)
    return review


def validate_mechanical_record(record: Any) -> dict[str, Any]:
    """Validate project['mechanical'] and return it."""
    data = _expect_keys(
        record,
        "mechanical",
        ("format", "version", "imported_at", "package", "review"),
    )
    if data["format"] != CASING_FORMAT:
        _fail(f"mechanical.format must be {CASING_FORMAT!r}.")
    if isinstance(data["version"], bool) or not isinstance(data["version"], int):
        _fail("mechanical.version must be an integer.")
    if data["version"] != CASING_VERSION:
        _fail(f"mechanical.version must be {CASING_VERSION}.")
    _timestamp(data["imported_at"], "mechanical.imported_at")
    validate_casing_package(data["package"])
    validate_review(data["review"])
    encoded = json.dumps(record, ensure_ascii=False).encode("utf-8")
    if len(encoded) > MAX_CASING_BYTES + 256 * 1024:
        _fail("Stored mechanical record is too large.")
    return record


# ---------------------------------------------------------------------------
# Fit review


def _check(
    check_id: str,
    severity: str,
    title: str,
    message: str,
    suggestion: str,
    subject: str,
) -> dict[str, Any]:
    return {
        "id": check_id,
        "severity": severity,
        "title": title,
        "message": message,
        "suggestion": suggestion,
        "subject": subject,
    }


def _expected_opening_center(
    board: dict[str, Any],
    package: dict[str, Any],
    port: dict[str, Any],
    standoff_height: float,
) -> tuple[float, float]:
    enclosure = package["enclosure"]
    outer = enclosure["outer"]
    face = port["face"]
    if face in ("left", "right"):
        u = float(port["y_mm"]) + float(outer["depth_mm"]) / 2.0
        v = (
            float(enclosure["floor_mm"])
            + standoff_height
            + float(board["thickness_mm"])
            + float(port["center_height_above_board_mm"])
        )
        return u, v
    if face in ("front", "back"):
        u = float(port["x_mm"]) + float(outer["width_mm"]) / 2.0
        v = (
            float(enclosure["floor_mm"])
            + standoff_height
            + float(board["thickness_mm"])
            + float(port["center_height_above_board_mm"])
        )
        return u, v
    u = float(port["x_mm"]) + float(outer["width_mm"]) / 2.0
    v = float(port["y_mm"]) + float(outer["depth_mm"]) / 2.0
    return u, v


def _opening_offset_mm(
    opening: dict[str, Any],
    port: dict[str, Any],
    expected_u: float,
    expected_v: float,
    rim_v: float,
) -> float:
    """Distance from an opening to its port. A slot open to the rim is only
    compared at its lower edge, because its centre sits higher by design."""
    du = float(opening["center_u_mm"]) - expected_u
    dv = float(opening["center_v_mm"]) - expected_v
    if _reaches_rim(opening, rim_v):
        bottom = float(opening["center_v_mm"]) - float(opening["height_mm"]) / 2.0
        dv = max(0.0, bottom - (expected_v - float(port["height_mm"]) / 2.0))
    return math.hypot(du, dv)


def _reaches_rim(opening: dict[str, Any], rim_v: float) -> bool:
    if opening["shape"] != "rect":
        return False
    top = float(opening["center_v_mm"]) + float(opening["height_mm"]) / 2.0
    return top >= rim_v - 0.05


def _opening_matches_port_size(opening: dict[str, Any], port: dict[str, Any]) -> bool:
    port_w = float(port["width_mm"])
    port_h = float(port["height_mm"])
    if opening["shape"] == "circle":
        return float(opening["diameter_mm"]) >= max(port_w, port_h) - 1e-9
    return (
        float(opening["width_mm"]) >= port_w - 1e-9
        and float(opening["height_mm"]) >= port_h - 1e-9
    )


def review_casing(project: dict[str, Any], package: dict[str, Any]) -> dict[str, Any]:
    """Compare an imported casing package with the current board model."""
    board = derive_board(project)
    enclosure = package["enclosure"]
    inner = enclosure["inner"]
    outer = enclosure["outer"]
    standoffs = enclosure["standoffs"]
    openings = enclosure["openings"]
    checks: list[dict[str, Any]] = []

    # Cavity fit.
    clear_x = (float(inner["width_mm"]) - board["width_mm"]) / 2.0
    clear_z = (float(inner["depth_mm"]) - board["depth_mm"]) / 2.0
    min_clear = min(clear_x, clear_z)
    if clear_x < 0 or clear_z < 0 or min_clear < MIN_CAVITY_CLEARANCE_MM:
        checks.append(
            _check(
                "cavity_fit",
                "error",
                "Cavity does not fit the board",
                (
                    f"Cavity is {inner['width_mm']:g} x {inner['depth_mm']:g} mm for a "
                    f"{board['width_mm']:g} x {board['depth_mm']:g} mm board; clearance is "
                    f"{clear_x:.2f} mm on X and {clear_z:.2f} mm on Z per side."
                ),
                "Regenerate the enclosure from Kassiter with at least 1.0 mm clearance around the board.",
                "enclosure.inner",
            )
        )
    elif min_clear < DEFAULT_CLEARANCE_MM - 1e-9:
        checks.append(
            _check(
                "cavity_fit",
                "warn",
                "Cavity clearance is tight",
                (
                    f"Cavity clearance is {min_clear:.2f} mm per side, below the "
                    f"{DEFAULT_CLEARANCE_MM:g} mm default."
                ),
                "Increase clearance_mm if the board binds or the print is oversized.",
                "enclosure.inner",
            )
        )
    else:
        checks.append(
            _check(
                "cavity_fit",
                "ok",
                "Cavity fits the board",
                (
                    f"Cavity {inner['width_mm']:g} x {inner['depth_mm']:g} mm leaves "
                    f"{clear_x:.2f} mm on X and {clear_z:.2f} mm on Z per side around the board."
                ),
                "",
                "enclosure.inner",
            )
        )

    # Interior height.
    max_standoff = max((float(item["height_mm"]) for item in standoffs), default=0.0)
    required_height = (
        max_standoff
        + float(board["thickness_mm"])
        + float(board["part_allowance_mm"])
        + MIN_TOP_CLEARANCE_MM
    )
    if float(inner["height_mm"]) < required_height - 1e-9:
        checks.append(
            _check(
                "interior_height",
                "error",
                "Interior height is too low",
                (
                    f"Interior height is {inner['height_mm']:g} mm; needs at least "
                    f"{required_height:g} mm for {max_standoff:g} mm standoffs, "
                    f"{board['thickness_mm']:g} mm board, {board['part_allowance_mm']:g} mm "
                    f"part allowance and {MIN_TOP_CLEARANCE_MM:g} mm top clearance."
                ),
                "Regenerate the enclosure or lower the standoffs, board parts or part allowance.",
                "enclosure.inner.height",
            )
        )
    else:
        checks.append(
            _check(
                "interior_height",
                "ok",
                "Interior height fits board and parts",
                (
                    f"Interior height {inner['height_mm']:g} mm covers {max_standoff:g} mm "
                    f"standoffs, {board['thickness_mm']:g} mm board, "
                    f"{board['part_allowance_mm']:g} mm part allowance and at least "
                    f"{MIN_TOP_CLEARANCE_MM:g} mm top clearance."
                ),
                "",
                "enclosure.inner.height",
            )
        )

    # Standoff count and positions.
    holes = board["mounting_holes"]
    if len(standoffs) != len(holes):
        checks.append(
            _check(
                "standoff_positions",
                "error",
                "Standoff count does not match the board",
                f"Enclosure has {len(standoffs)} standoffs; the board has {len(holes)} mounting holes.",
                "Regenerate the enclosure so every mounting hole has one standoff.",
                "enclosure.standoffs",
            )
        )
    else:
        remaining = list(standoffs)
        worst: tuple[float, str, str] | None = None
        for hole in holes:
            best_index = -1
            best_distance = math.inf
            for index, standoff in enumerate(remaining):
                distance = math.hypot(
                    float(standoff["x_mm"]) - float(hole["x_mm"]),
                    float(standoff["y_mm"]) - float(hole["y_mm"]),
                )
                if distance < best_distance:
                    best_distance = distance
                    best_index = index
            if best_index >= 0:
                standoff = remaining.pop(best_index)
                if worst is None or best_distance > worst[0]:
                    worst = (best_distance, str(hole["id"]), str(standoff["id"]))
        if worst is not None and worst[0] > FIT_TOLERANCE_MM + 1e-9:
            checks.append(
                _check(
                    "standoff_positions",
                    "error",
                    "Standoff does not line up with a mounting hole",
                    (
                        f"Mounting hole {worst[1]} is {worst[0]:.2f} mm from the nearest "
                        f"standoff {worst[2]}; the tolerance is {FIT_TOLERANCE_MM:g} mm."
                    ),
                    "Regenerate the enclosure standoffs at the board mounting hole coordinates.",
                    "enclosure.standoffs",
                )
            )
        else:
            worst_distance = worst[0] if worst else 0.0
            checks.append(
                _check(
                    "standoff_positions",
                    "ok",
                    "Standoffs line up with mounting holes",
                    (
                        f"{len(standoffs)} standoffs match the board mounting holes; "
                        f"worst offset is {worst_distance:.2f} mm."
                    ),
                    "",
                    "enclosure.standoffs",
                )
            )

    # Standoff dimensions.
    diameter_problems: list[str] = []
    for standoff in standoffs:
        outer_d = float(standoff["outer_diameter_mm"])
        hole_d = float(standoff["hole_diameter_mm"])
        if hole_d < MIN_STANDOFF_HOLE_MM - 1e-9:
            diameter_problems.append(
                f"{standoff['id']} screw hole is {hole_d:g} mm, under {MIN_STANDOFF_HOLE_MM:g} mm for M3 clearance"
            )
        if outer_d < MIN_STANDOFF_OUTER_MM - 1e-9:
            diameter_problems.append(
                f"{standoff['id']} outer diameter is {outer_d:g} mm, under {MIN_STANDOFF_OUTER_MM:g} mm"
            )
        if hole_d >= outer_d:
            diameter_problems.append(
                f"{standoff['id']} screw hole {hole_d:g} mm is not smaller than its outer diameter {outer_d:g} mm"
            )
    if diameter_problems:
        checks.append(
            _check(
                "standoff_dimensions",
                "error",
                "Standoff diameters are too small",
                "; ".join(diameter_problems[:4]) + ("." if len(diameter_problems) <= 4 else "; ..."),
                "Use at least a 2.8 mm screw hole and 4.5 mm outer diameter for M3 standoffs.",
                "enclosure.standoffs",
            )
        )
    else:
        min_hole = min(
            (float(item["hole_diameter_mm"]) for item in standoffs), default=0.0
        )
        min_outer = min(
            (float(item["outer_diameter_mm"]) for item in standoffs), default=0.0
        )
        checks.append(
            _check(
                "standoff_dimensions",
                "ok",
                "Standoff diameters fit M3 screws",
                (
                    f"Smallest standoff is {min_outer:g} mm outside with a "
                    f"{min_hole:g} mm screw hole."
                    if standoffs
                    else "No standoffs are present in the casing package."
                ),
                "",
                "enclosure.standoffs",
            )
        )

    # Required port openings.
    used_openings: set[int] = set()
    rim_v = float(enclosure["floor_mm"]) + float(inner["height_mm"])
    trapped: list[str] = []
    for port in board["ports"]:
        purpose = port["purpose"]
        face = port["face"]
        check_id = f"opening_{purpose}"
        expected_u, expected_v = _expected_opening_center(
            board, package, port, max_standoff
        )
        candidates = [
            (index, opening)
            for index, opening in enumerate(openings)
            if index not in used_openings
            and opening["purpose"] == purpose
            and opening["face"] == face
        ]
        if not candidates:
            wrong_face = [
                opening
                for opening in openings
                if opening["purpose"] == purpose and opening["face"] != face
            ]
            message = (
                f"No {port['label']} opening on the {face} face."
                if not wrong_face
                else f"No {port['label']} opening on the {face} face; found one on the {wrong_face[0]['face']} face."
            )
            checks.append(
                _check(
                    check_id,
                    "error",
                    f"{port['label']} opening is missing",
                    message,
                    (
                        f"Add a {face} face opening for {port['label']} centered at "
                        f"u {expected_u:.2f} mm, v {expected_v:.2f} mm, at least "
                        f"{port['width_mm']:g} x {port['height_mm']:g} mm."
                    ),
                    f"enclosure.openings.{purpose}",
                )
            )
            continue
        best_index = -1
        best_distance = math.inf
        for index, opening in candidates:
            distance = _opening_offset_mm(
                opening, port, expected_u, expected_v, rim_v
            )
            if distance < best_distance:
                best_distance = distance
                best_index = index
        opening = openings[best_index]
        used_openings.add(best_index)
        if float(port["overhang_mm"]) > clear_x and not _reaches_rim(opening, rim_v):
            trapped.append(f"{port['label']} ({port['overhang_mm']:g} mm)")
        problems: list[str] = []
        if best_distance > ALIGN_TOLERANCE_MM + 1e-9:
            problems.append(
                (
                    f"center is {best_distance:.2f} mm from the modeled {port['label']} port "
                    f"(expected u {expected_u:.2f}, v {expected_v:.2f} mm)"
                )
            )
        if not _opening_matches_port_size(opening, port):
            problems.append(
                (
                    f"opening is smaller than the {port['width_mm']:g} x {port['height_mm']:g} mm port"
                )
            )
        if problems:
            checks.append(
                _check(
                    check_id,
                    "error",
                    f"{port['label']} opening does not line up",
                    f"{opening['id']} on the {face} face: {'; '.join(problems)}.",
                    (
                        f"Move and enlarge the opening to at least {port['width_mm']:g} x "
                        f"{port['height_mm']:g} mm centered at u {expected_u:.2f} mm, "
                        f"v {expected_v:.2f} mm."
                    ),
                    f"enclosure.openings.{purpose}",
                )
            )
        else:
            checks.append(
                _check(
                    check_id,
                    "ok",
                    f"{port['label']} opening lines up",
                    (
                        f"{opening['id']} is centered within {best_distance:.2f} mm of the "
                        f"modeled {port['label']} port on the {face} face."
                    ),
                    "",
                    f"enclosure.openings.{purpose}",
                )
            )

    checks.append(
        _check(
            "drop_in",
            "warn",
            "The board may not go into the tray",
            (
                "These sockets stick out past the board edge, and their openings are "
                f"closed at the top: {', '.join(trapped)}."
            ),
            "Run each opening up to the tray rim so the board can drop straight in.",
            "enclosure.openings",
        )
        if trapped
        else _check(
            "drop_in",
            "ok",
            "The board drops straight into the tray",
            "Every socket that sticks out has an opening that runs up to the rim.",
            "",
            "enclosure.openings",
        )
    )

    # Every opening must target a known port or be marked vent/display/other.
    target_problems: list[str] = []
    for opening in openings:
        if opening["purpose"] in NON_PORT_PURPOSES:
            continue
        purpose = opening["purpose"]
        port_match = next(
            (port for port in board["ports"] if port["purpose"] == purpose), None
        )
        if port_match is None:
            target_problems.append(
                f"{opening['id']} is marked {purpose} but the board has no {purpose} port"
            )
            continue
        expected_u, expected_v = _expected_opening_center(
            board, package, port_match, max_standoff
        )
        distance = _opening_offset_mm(
            opening, port_match, expected_u, expected_v, rim_v
        )
        if (
            opening["face"] != port_match["face"]
            or distance > ALIGN_TOLERANCE_MM + 1e-9
            or not _opening_matches_port_size(opening, port_match)
        ):
            target_problems.append(
                (
                    f"{opening['id']} on the {opening['face']} face does not match the "
                    f"modeled {port_match['label']} port"
                )
            )
    if target_problems:
        checks.append(
            _check(
                "opening_targets",
                "error",
                "Opening does not target a known port",
                "; ".join(target_problems[:4]) + ("." if len(target_problems) <= 4 else "; ..."),
                "Align each usb, power or button opening with a modeled port, or mark vents and extra cutouts as vent, display or other.",
                "enclosure.openings",
            )
        )
    else:
        checks.append(
            _check(
                "opening_targets",
                "ok",
                "Every opening targets a port or is marked vent, display or other",
                f"{len(openings)} openings checked against {len(board['ports'])} modeled ports.",
                "",
                "enclosure.openings",
            )
        )

    # Board fingerprint and geometry.
    package_board = package["board"]
    if package_board["fingerprint"] == board["fingerprint"]:
        checks.append(
            _check(
                "fingerprint",
                "ok",
                "Board fingerprint matches",
                f"Package board fingerprint matches {board['fingerprint'][:16]}...",
                "",
                "board.fingerprint",
            )
        )
    else:
        checks.append(
            _check(
                "fingerprint",
                "error",
                "Board fingerprint mismatch",
                (
                    f"Package fingerprint {package_board['fingerprint'][:16]}... does not "
                    f"match the current board {board['fingerprint'][:16]}..."
                ),
                "Download a fresh Replicator case for the current project and import its casing package.",
                "board.fingerprint",
            )
        )

    geom_problems: list[str] = []
    for key in ("width_mm", "depth_mm", "thickness_mm"):
        if abs(float(package_board[key]) - float(board[key])) > 0.01:
            geom_problems.append(
                f"{key} is {package_board[key]:g} mm, current board is {board[key]:g} mm"
            )
    package_holes = package_board["mounting_holes"]
    if len(package_holes) != len(board["mounting_holes"]):
        geom_problems.append(
            f"package lists {len(package_holes)} mounting holes, current board has {len(board['mounting_holes'])}"
        )
    else:
        remaining_holes = list(board["mounting_holes"])
        for hole in package_holes:
            match_index = -1
            for index, candidate in enumerate(remaining_holes):
                if (
                    math.hypot(
                        float(candidate["x_mm"]) - float(hole["x_mm"]),
                        float(candidate["y_mm"]) - float(hole["y_mm"]),
                    )
                    <= FIT_TOLERANCE_MM + 1e-9
                    and abs(
                        float(candidate["diameter_mm"]) - float(hole["diameter_mm"])
                    )
                    <= 0.05
                ):
                    match_index = index
                    break
            if match_index < 0:
                geom_problems.append(f"mounting hole {hole['id']} does not match the board")
                break
            remaining_holes.pop(match_index)
    if geom_problems:
        checks.append(
            _check(
                "board_match",
                "error",
                "Package board does not match the current board",
                "; ".join(geom_problems[:4]) + ".",
                "Regenerate the casing package from the current project board.",
                "board",
            )
        )
    else:
        checks.append(
            _check(
                "board_match",
                "ok",
                "Package board matches the current board",
                (
                    f"{board['width_mm']:g} x {board['depth_mm']:g} x "
                    f"{board['thickness_mm']:g} mm with {len(board['mounting_holes'])} mounting holes."
                ),
                "",
                "board",
            )
        )

    # Print report.
    print_report = package.get("print_report")
    if not isinstance(print_report, dict):
        checks.append(
            _check(
                "print_report",
                "error",
                "Print report is missing",
                "The casing package has no print report.",
                "Run Replicator printcheck on the enclosure and include the report when importing.",
                "print_report",
            )
        )
    else:
        issues = print_report.get("issues", [])
        blocking = [
            issue
            for issue in issues
            if issue.get("severity") in ("error", "fix")
        ]
        warn_issues = [
            issue
            for issue in issues
            if issue.get("severity") in ("warn", "warning")
        ]
        if print_report.get("ok") is not True:
            checks.append(
                _check(
                    "print_report",
                    "error",
                    "Print report is not ok",
                    "The print report is marked ok: false.",
                    "Fix the blocking print issues in Replicator and re-export the report.",
                    "print_report",
                )
            )
        elif blocking:
            checks.append(
                _check(
                    "print_report",
                    "error",
                    "Print report has blocking issues",
                    "; ".join(str(issue.get("message", "issue")) for issue in blocking[:3])[:MAX_MESSAGE_LEN],
                    "Fix the blocking print issues in Replicator and re-export the report.",
                    "print_report",
                )
            )
        else:
            warnings: list[str] = []
            wall_min = print_report.get("wall_min_mm")
            if wall_min is not None and float(wall_min) < MIN_WALL_MM - 1e-9:
                warnings.append(f"minimum wall {float(wall_min):g} mm is under {MIN_WALL_MM:g} mm")
            feature_min = print_report.get("feature_mm")
            if feature_min is not None and float(feature_min) < MIN_FEATURE_MM - 1e-9:
                warnings.append(
                    f"smallest feature {float(feature_min):g} mm is under {MIN_FEATURE_MM:g} mm"
                )
            for issue in warn_issues:
                message = str(issue.get("message", "print warning"))[:300]
                if message not in warnings:
                    warnings.append(message)
            for part in print_report.get("parts") or []:
                fraction = part.get("overhang_fraction")
                if fraction is not None and float(fraction) >= OVERHANG_FLAG_FRACTION - 1e-9:
                    label = part.get("label") or part.get("id") or "part"
                    warnings.append(
                        f"{label} has {float(fraction):.0%} overhang needing support or reorientation"
                    )
                for key in ("wall_p05_mm", "wall_min_mm"):
                    value = part.get(key)
                    if value is not None and float(value) < MIN_WALL_MM - 1e-9:
                        label = part.get("label") or part.get("id") or "part"
                        warnings.append(f"{label} {key} is {float(value):g} mm")
            if warnings:
                unique: list[str] = []
                for warning in warnings:
                    if warning not in unique:
                        unique.append(warning)
                checks.append(
                    _check(
                        "print_report",
                        "warn",
                        "Print report passed with warnings",
                        "; ".join(unique[:4])[:MAX_MESSAGE_LEN],
                        "Review the flagged printability limits and test-print before relying on the fit.",
                        "print_report",
                    )
                )
            else:
                checks.append(
                    _check(
                        "print_report",
                        "ok",
                        "Print report passed",
                        (
                            f"Minimum wall {print_report.get('wall_min_mm')} mm, overhang "
                            f"{print_report.get('overhang_mm2')} mm2, smallest feature "
                            f"{print_report.get('feature_mm')} mm."
                        ),
                        "",
                        "print_report",
                    )
                )

    counts = {"ok": 0, "warn": 0, "error": 0}
    for check in checks:
        counts[check["severity"]] += 1
    status = "error" if counts["error"] else ("warn" if counts["warn"] else "ok")
    summary = {
        "ok": counts["ok"],
        "warn": counts["warn"],
        "error": counts["error"],
        "total": len(checks),
    }
    return {
        "status": status,
        "summary": summary,
        "checks": checks,
        "notes": list(REVIEW_NOTES),
    }
