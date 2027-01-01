"""Validation and default layout for custom carrier board designs.

A carrier board design is stored on the project as ``project["pcb"]``. The
numbers are board-centred millimetres: x grows to the right and y grows up,
matching the PCB spec and tscircuit. When the design is missing, or missing a
part placement, the helpers here fill in deterministic defaults.
"""

from __future__ import annotations

import math
from typing import Any

DESIGN_VERSION = 1

MIN_WIDTH_MM = 15.0
MAX_WIDTH_MM = 300.0
MIN_HEIGHT_MM = 15.0
MAX_HEIGHT_MM = 300.0
MIN_THICKNESS_MM = 0.4
MAX_THICKNESS_MM = 3.2
MIN_CORNER_RADIUS_MM = 0.0
MAX_MOUNTING_HOLES = 16
MAX_PARTS = 200
MIN_HOLE_DIAMETER_MM = 0.5
MAX_HOLE_DIAMETER_MM = 8.0
MAX_COORD_MM = 1000.0
ALLOWED_ROTATIONS = (0, 90, 180, 270)

DESIGN_KEYS = frozenset(
    {
        "version",
        "width_mm",
        "height_mm",
        "thickness_mm",
        "corner_radius_mm",
        "mounting_holes",
        "module",
        "parts",
    }
)
HOLE_KEYS = frozenset({"id", "x_mm", "y_mm", "diameter_mm"})
MODULE_KEYS = frozenset({"x_mm", "y_mm", "rotation_deg"})
PLACEMENT_KEYS = frozenset({"x_mm", "y_mm", "rotation_deg"})

# Courtyard half extents (local x, local y) in millimetres for the through-hole
# parts Kassiter knows. Keep these in step with pcb_checks.py.
PART_COURTYARD_MM: dict[str, tuple[float, float]] = {
    "resistor": (3.6, 1.4),
    "led": (2.6, 2.6),
    "button": (3.3, 3.3),
    "capacitor": (3.2, 1.7),
    "electrolytic": (3.3, 3.3),
    "diode": (6.0, 1.6),
    "buzzer": (6.2, 6.2),
}

# Pad centre offsets from the part centre before rotation, keyed by logical pin.
PART_PAD_OFFSETS_MM: dict[str, dict[str, tuple[float, float]]] = {
    "resistor": {"a": (-1.27, 0.0), "b": (1.27, 0.0)},
    "led": {"anode": (-1.27, 0.0), "cathode": (1.27, 0.0)},
    "button": {"a": (-2.25, 0.0), "b": (2.25, 0.0)},
    "capacitor": {"a": (-2.54, 0.0), "b": (2.54, 0.0)},
    "electrolytic": {"plus": (-1.25, 0.0), "minus": (1.25, 0.0)},
    "diode": {"anode": (-5.08, 0.0), "cathode": (5.08, 0.0)},
    "buzzer": {"plus": (-3.81, 0.0), "minus": (3.81, 0.0)},
}

# The 1N4148 axial body is shorter than the 1N4007, so its pads sit closer.
DIODE_PAD_OFFSETS_MM: dict[str, dict[str, tuple[float, float]]] = {
    "1N4148": {"anode": (-3.81, 0.0), "cathode": (3.81, 0.0)},
    "1N4007": {"anode": (-5.08, 0.0), "cathode": (5.08, 0.0)},
}

PART_HOLE_MM: dict[str, float] = {
    "resistor": 0.8,
    "led": 1.2,
    "button": 1.0,
    "capacitor": 0.8,
    "electrolytic": 0.8,
    "diode": 1.0,
    "buzzer": 1.0,
}

EDGE_MARGIN_MM = 0.5
AUTO_PART_EDGE_MM = 1.0
AUTO_PART_GAP_MM = 0.5
AUTO_MODULE_GAP_MM = 1.0
HOLE_EDGE_INSET_MM = 3.5
DEFAULT_HOLE_DIAMETER_MM = 3.2
DEFAULT_THICKNESS_MM = 1.6
DEFAULT_CORNER_RADIUS_MM = 3.0
BOARD_SIDE_ALLOWANCE_MM = 12.0
BOARD_HEIGHT_ALLOWANCE_MM = 22.0
MODULE_TOP_GAP_MM = 3.0


class PcbDesignValidationError(Exception):
    """A stored board design is malformed."""


def rotate_point(x: float, y: float, rotation_deg: int) -> tuple[float, float]:
    """Rotate a local point counter-clockwise by 0, 90, 180 or 270 degrees."""
    if rotation_deg == 0:
        return (x, y)
    if rotation_deg == 90:
        return (-y, x)
    if rotation_deg == 180:
        return (-x, -y)
    if rotation_deg == 270:
        return (y, -x)
    raise ValueError(f"Unsupported rotation {rotation_deg!r}")


def rotate_size(width: float, height: float, rotation_deg: int) -> tuple[float, float]:
    """Return the axis-aligned width and height of a rotated rectangle."""
    if rotation_deg in (90, 270):
        return (height, width)
    return (width, height)


def part_courtyard(kind: str, rotation_deg: int = 0) -> tuple[float, float]:
    """Return the rotated courtyard half extents of a part."""
    half_x, half_y = PART_COURTYARD_MM.get(kind, (3.6, 1.4))
    return rotate_size(half_x, half_y, rotation_deg)


def round_mm(value: float) -> float:
    return round(float(value), 3)


def _number(value: Any, name: str, *, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PcbDesignValidationError(f"{name} must be a number.")
    number = float(value)
    if not math.isfinite(number):
        raise PcbDesignValidationError(f"{name} must be a finite number.")
    if number < lo or number > hi:
        raise PcbDesignValidationError(f"{name} must be between {lo:g} and {hi:g} mm.")
    return number


def _rotation(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PcbDesignValidationError(f"{name} must be 0, 90, 180 or 270.")
    number = float(value)
    if not number.is_integer() or int(number) not in ALLOWED_ROTATIONS:
        raise PcbDesignValidationError(f"{name} must be 0, 90, 180 or 270.")
    return int(number)


def _check_keys(value: dict[str, Any], expected: frozenset[str], name: str) -> None:
    missing = sorted(expected - set(value))
    if missing:
        raise PcbDesignValidationError(f"{name} is missing {', '.join(missing)}.")
    extra = sorted(set(value) - expected)
    if extra:
        raise PcbDesignValidationError(f"{name} has unknown keys: {', '.join(extra)}.")


def _hole_id_ok(value: Any) -> bool:
    if not isinstance(value, str) or not 1 <= len(value) <= 16:
        return False
    return all(char.isalnum() or char in "_-" for char in value)


def validate_pcb_design(value: Any) -> None:
    """Raise PcbDesignValidationError when the stored design is malformed."""
    if not isinstance(value, dict):
        raise PcbDesignValidationError("Project pcb must be an object.")
    _check_keys(value, DESIGN_KEYS, "Project pcb")
    version = value.get("version")
    if isinstance(version, bool) or version != DESIGN_VERSION:
        raise PcbDesignValidationError("Project pcb version must be 1.")
    width = _number(value["width_mm"], "pcb.width_mm", lo=MIN_WIDTH_MM, hi=MAX_WIDTH_MM)
    height = _number(value["height_mm"], "pcb.height_mm", lo=MIN_HEIGHT_MM, hi=MAX_HEIGHT_MM)
    _number(
        value["thickness_mm"],
        "pcb.thickness_mm",
        lo=MIN_THICKNESS_MM,
        hi=MAX_THICKNESS_MM,
    )
    _number(
        value["corner_radius_mm"],
        "pcb.corner_radius_mm",
        lo=MIN_CORNER_RADIUS_MM,
        hi=min(width, height) / 2.0,
    )

    holes = value["mounting_holes"]
    if not isinstance(holes, list):
        raise PcbDesignValidationError("pcb.mounting_holes must be a list.")
    if len(holes) > MAX_MOUNTING_HOLES:
        raise PcbDesignValidationError(
            f"pcb.mounting_holes can hold at most {MAX_MOUNTING_HOLES} holes."
        )
    seen_ids: set[str] = set()
    for index, hole in enumerate(holes):
        name = f"pcb.mounting_holes[{index}]"
        if not isinstance(hole, dict):
            raise PcbDesignValidationError(f"{name} must be an object.")
        _check_keys(hole, HOLE_KEYS, name)
        hole_id = hole["id"]
        if not _hole_id_ok(hole_id):
            raise PcbDesignValidationError(
                f"{name}.id must be 1 to 16 letters, digits, '_' or '-'."
            )
        if hole_id in seen_ids:
            raise PcbDesignValidationError(f"{name}.id {hole_id!r} is used twice.")
        seen_ids.add(hole_id)
        _number(hole["x_mm"], f"{name}.x_mm", lo=-MAX_COORD_MM, hi=MAX_COORD_MM)
        _number(hole["y_mm"], f"{name}.y_mm", lo=-MAX_COORD_MM, hi=MAX_COORD_MM)
        _number(
            hole["diameter_mm"],
            f"{name}.diameter_mm",
            lo=MIN_HOLE_DIAMETER_MM,
            hi=MAX_HOLE_DIAMETER_MM,
        )

    module = value["module"]
    if not isinstance(module, dict):
        raise PcbDesignValidationError("pcb.module must be an object.")
    _check_keys(module, MODULE_KEYS, "pcb.module")
    _number(module["x_mm"], "pcb.module.x_mm", lo=-MAX_COORD_MM, hi=MAX_COORD_MM)
    _number(module["y_mm"], "pcb.module.y_mm", lo=-MAX_COORD_MM, hi=MAX_COORD_MM)
    _rotation(module["rotation_deg"], "pcb.module.rotation_deg")

    parts = value["parts"]
    if not isinstance(parts, dict):
        raise PcbDesignValidationError("pcb.parts must be an object.")
    if len(parts) > MAX_PARTS:
        raise PcbDesignValidationError(f"pcb.parts can hold at most {MAX_PARTS} parts.")
    for part_id, placement in parts.items():
        name = f"pcb.parts[{part_id!r}]"
        if not isinstance(part_id, str) or not part_id:
            raise PcbDesignValidationError("pcb.parts keys must be part ids.")
        if not isinstance(placement, dict):
            raise PcbDesignValidationError(f"{name} must be an object.")
        _check_keys(placement, PLACEMENT_KEYS, name)
        _number(placement["x_mm"], f"{name}.x_mm", lo=-MAX_COORD_MM, hi=MAX_COORD_MM)
        _number(placement["y_mm"], f"{name}.y_mm", lo=-MAX_COORD_MM, hi=MAX_COORD_MM)
        _rotation(placement["rotation_deg"], f"{name}.rotation_deg")


def _rect(
    x_mm: float, y_mm: float, half_x: float, half_y: float
) -> tuple[float, float, float, float]:
    return (x_mm - half_x, x_mm + half_x, y_mm - half_y, y_mm + half_y)


def _overlaps(
    first: tuple[float, float, float, float],
    second: tuple[float, float, float, float],
) -> bool:
    return not (
        first[1] <= second[0]
        or first[0] >= second[1]
        or first[3] <= second[2]
        or first[2] >= second[3]
    )


def _default_board_size(module_width: float, module_height: float) -> tuple[float, float]:
    return (
        float(math.ceil(module_width + BOARD_SIDE_ALLOWANCE_MM)),
        float(math.ceil(module_height + BOARD_HEIGHT_ALLOWANCE_MM)),
    )


def _default_holes(width: float, height: float) -> list[dict[str, Any]]:
    x = round_mm(width / 2.0 - HOLE_EDGE_INSET_MM)
    y = round_mm(height / 2.0 - HOLE_EDGE_INSET_MM)
    corners = (
        ("H1", -x, y),
        ("H2", x, y),
        ("H3", -x, -y),
        ("H4", x, -y),
    )
    return [
        {"id": hole_id, "x_mm": x_mm, "y_mm": y_mm, "diameter_mm": DEFAULT_HOLE_DIAMETER_MM}
        for hole_id, x_mm, y_mm in corners
    ]


def _default_module_position(
    board_height: float, module_height: float
) -> dict[str, Any]:
    return {
        "x_mm": 0.0,
        "y_mm": round_mm(board_height / 2.0 - module_height / 2.0 - MODULE_TOP_GAP_MM),
        "rotation_deg": 0,
    }


def _auto_place(
    *,
    width: float,
    height: float,
    module: dict[str, Any],
    module_size: tuple[float, float],
    holes: list[dict[str, Any]],
    parts_meta: list[dict[str, str]],
    existing: dict[str, dict[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Place parts that have no placement yet, one millimetre grid, no overlap."""
    placed: dict[str, dict[str, Any]] = {
        part_id: dict(placement) for part_id, placement in (existing or {}).items()
    }
    if not parts_meta:
        return placed

    kinds = {str(item["id"]): str(item["kind"]) for item in parts_meta}

    module_half_x, module_half_y = rotate_size(
        module_size[0] / 2.0, module_size[1] / 2.0, int(module["rotation_deg"])
    )
    obstacles: list[tuple[float, float, float, float]] = [
        (
            module["x_mm"] - module_half_x - AUTO_MODULE_GAP_MM,
            module["x_mm"] + module_half_x + AUTO_MODULE_GAP_MM,
            module["y_mm"] - module_half_y - AUTO_MODULE_GAP_MM,
            module["y_mm"] + module_half_y + AUTO_MODULE_GAP_MM,
        )
    ]
    for hole in holes:
        radius = float(hole["diameter_mm"]) / 2.0 + AUTO_PART_GAP_MM
        obstacles.append(
            _rect(hole["x_mm"], hole["y_mm"], radius, radius)
        )
    for part_id, placement in placed.items():
        kind = kinds.get(part_id, "resistor")
        half_x, half_y = part_courtyard(kind, int(placement["rotation_deg"]))
        obstacles.append(
            _rect(
                placement["x_mm"],
                placement["y_mm"],
                half_x + AUTO_PART_GAP_MM,
                half_y + AUTO_PART_GAP_MM,
            )
        )

    for item in parts_meta:
        part_id = str(item["id"])
        if part_id in placed:
            continue
        kind = str(item["kind"])
        half_x, half_y = part_courtyard(kind, 0)
        limit_x = width / 2.0 - AUTO_PART_EDGE_MM - half_x
        limit_y = height / 2.0 - AUTO_PART_EDGE_MM - half_y
        best: tuple[float, float] | None = None
        if limit_x >= 0 and limit_y >= 0:
            max_x = int(math.floor(limit_x))
            max_y = int(math.floor(limit_y))
            for y_index in range(max_y, -max_y - 1, -1):
                for x_index in range(-max_x, max_x + 1):
                    candidate = _rect(
                        float(x_index), float(y_index), half_x, half_y
                    )
                    if not any(_overlaps(candidate, obstacle) for obstacle in obstacles):
                        best = (float(x_index), float(y_index))
                        break
                if best is not None:
                    break
        if best is None:
            # Nothing fits. Keep the part on the board; the checks will warn.
            best = (0.0, round_mm(-height / 2.0 + 5.0))
        placed[part_id] = {
            "x_mm": round_mm(best[0]),
            "y_mm": round_mm(best[1]),
            "rotation_deg": 0,
        }
        obstacles.append(
            _rect(best[0], best[1], half_x + AUTO_PART_GAP_MM, half_y + AUTO_PART_GAP_MM)
        )
    return placed


def default_design(
    *,
    module_width: float,
    module_height: float,
    parts_meta: list[dict[str, str]],
) -> dict[str, Any]:
    """Return a complete, deterministic default carrier design."""
    width, height = _default_board_size(module_width, module_height)
    module = _default_module_position(height, module_height)
    holes = _default_holes(width, height)
    parts = _auto_place(
        width=width,
        height=height,
        module=module,
        module_size=(module_width, module_height),
        holes=holes,
        parts_meta=parts_meta,
    )
    return {
        "version": DESIGN_VERSION,
        "width_mm": width,
        "height_mm": height,
        "thickness_mm": DEFAULT_THICKNESS_MM,
        "corner_radius_mm": DEFAULT_CORNER_RADIUS_MM,
        "mounting_holes": holes,
        "module": module,
        "parts": parts,
    }


def resolve_design(
    saved: Any,
    *,
    module_width: float,
    module_height: float,
    parts_meta: list[dict[str, str]],
) -> dict[str, Any]:
    """Merge a saved design with defaults and fill in missing part placements."""
    if saved is None:
        return default_design(
            module_width=module_width,
            module_height=module_height,
            parts_meta=parts_meta,
        )
    validate_pcb_design(saved)
    assert isinstance(saved, dict)
    want_ids = [str(item["id"]) for item in parts_meta]
    existing = {
        part_id: {
            "x_mm": round_mm(float(saved["parts"][part_id]["x_mm"])),
            "y_mm": round_mm(float(saved["parts"][part_id]["y_mm"])),
            "rotation_deg": int(float(saved["parts"][part_id]["rotation_deg"])),
        }
        for part_id in want_ids
        if part_id in saved["parts"]
    }
    module = {
        "x_mm": round_mm(float(saved["module"]["x_mm"])),
        "y_mm": round_mm(float(saved["module"]["y_mm"])),
        "rotation_deg": int(float(saved["module"]["rotation_deg"])),
    }
    holes = [
        {
            "id": str(hole["id"]),
            "x_mm": round_mm(float(hole["x_mm"])),
            "y_mm": round_mm(float(hole["y_mm"])),
            "diameter_mm": round_mm(float(hole["diameter_mm"])),
        }
        for hole in saved["mounting_holes"]
    ]
    width = round_mm(float(saved["width_mm"]))
    height = round_mm(float(saved["height_mm"]))
    parts = _auto_place(
        width=width,
        height=height,
        module=module,
        module_size=(module_width, module_height),
        holes=holes,
        parts_meta=parts_meta,
        existing=existing,
    )
    # Keep the project's part order for deterministic output.
    ordered_parts = {
        part_id: parts[part_id] for part_id in want_ids if part_id in parts
    }
    return {
        "version": DESIGN_VERSION,
        "width_mm": width,
        "height_mm": height,
        "thickness_mm": round_mm(float(saved["thickness_mm"])),
        "corner_radius_mm": round_mm(float(saved["corner_radius_mm"])),
        "mounting_holes": holes,
        "module": module,
        "parts": ordered_parts,
    }
