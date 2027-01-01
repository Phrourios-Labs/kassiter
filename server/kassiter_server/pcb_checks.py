"""Board checks for the ESP32 carrier PCB design.

The checks are pure and deterministic: they read the board spec built by
``pcb.py`` and return a list of issue dictionaries, errors first. Positions
use board-centered millimetres, matching the rest of the PCB code.
"""

from __future__ import annotations

from typing import Any

EDGE_MARGIN_MM = 0.5
HOLE_CLEARANCE_MM = 0.5
PART_GAP_MM = 0.5
_EPSILON = 1e-9

# Courtyard half extents (local x, y) in millimetres.
PART_COURTYARD_MM: dict[str, tuple[float, float]] = {
    "resistor": (3.6, 1.4),
    "led": (2.6, 2.6),
    "button": (3.3, 3.3),
    "capacitor": (3.2, 1.7),
    "electrolytic": (3.3, 3.3),
    "diode": (6.0, 1.6),
    "buzzer": (6.2, 6.2),
}

BBox = tuple[float, float, float, float]


def _issue(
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


def _plain_number(value: float) -> int | float:
    return int(value) if float(value).is_integer() else float(value)


def _rotation_deg(value: Any) -> int:
    try:
        return int(value) % 360
    except (TypeError, ValueError):
        return 0


def _rotated_half_extents(
    half_x: float, half_y: float, rotation_deg: Any
) -> tuple[float, float]:
    if _rotation_deg(rotation_deg) in (90, 270):
        return half_y, half_x
    return half_x, half_y


def _bbox(x_mm: float, y_mm: float, half_x: float, half_y: float) -> BBox:
    return (x_mm - half_x, y_mm - half_y, x_mm + half_x, y_mm + half_y)


def _inside_board(
    bbox: BBox, width_mm: float, height_mm: float, margin_mm: float
) -> bool:
    half_w = width_mm / 2.0
    half_h = height_mm / 2.0
    x_min, y_min, x_max, y_max = bbox
    return (
        x_min >= -half_w + margin_mm - _EPSILON
        and x_max <= half_w - margin_mm + _EPSILON
        and y_min >= -half_h + margin_mm - _EPSILON
        and y_max <= half_h - margin_mm + _EPSILON
    )


def _boxes_intersect(a: BBox, b: BBox) -> bool:
    return (
        a[0] < b[2] - _EPSILON
        and a[2] > b[0] + _EPSILON
        and a[1] < b[3] - _EPSILON
        and a[3] > b[1] + _EPSILON
    )


def _boxes_within_gap(a: BBox, b: BBox, gap_mm: float) -> bool:
    gap_x = max(a[0] - b[2], b[0] - a[2])
    gap_y = max(a[1] - b[3], b[1] - a[3])
    return gap_x < gap_mm - _EPSILON and gap_y < gap_mm - _EPSILON


def _circle_meets_bbox(
    cx: float, cy: float, radius_mm: float, bbox: BBox
) -> bool:
    dx = max(bbox[0] - cx, 0.0, cx - bbox[2])
    dy = max(bbox[1] - cy, 0.0, cy - bbox[3])
    return dx * dx + dy * dy < (radius_mm - _EPSILON) ** 2


def _parse_holes(spec: dict[str, Any]) -> list[dict[str, Any]]:
    holes: list[dict[str, Any]] = []
    for index, raw in enumerate(spec.get("mounting_holes", [])):
        if not isinstance(raw, dict):
            continue
        try:
            x_mm = float(raw["x_mm"])
            y_mm = float(raw["y_mm"])
            diameter_mm = float(raw["diameter_mm"])
        except (KeyError, TypeError, ValueError):
            continue
        holes.append(
            {
                "id": str(raw.get("id", f"H{index + 1}")),
                "x_mm": x_mm,
                "y_mm": y_mm,
                "radius_mm": diameter_mm / 2.0,
            }
        )
    return holes


def _parse_parts(spec: dict[str, Any]) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = []
    for raw in spec.get("parts", []):
        if not isinstance(raw, dict):
            continue
        try:
            x_mm = float(raw["x_mm"])
            y_mm = float(raw["y_mm"])
        except (KeyError, TypeError, ValueError):
            continue
        kind = str(raw.get("kind", ""))
        half_x, half_y = PART_COURTYARD_MM.get(kind, (0.0, 0.0))
        half_x, half_y = _rotated_half_extents(
            half_x, half_y, raw.get("rotation_deg", 0)
        )
        part_id = raw.get("id")
        ref = raw.get("ref")
        parts.append(
            {
                "id": str(part_id) if part_id is not None else None,
                "ref": str(ref) if ref is not None else str(part_id or "?"),
                "bbox": _bbox(x_mm, y_mm, half_x, half_y),
            }
        )
    return parts


def _size_issues(
    width_mm: float,
    height_mm: float,
    thickness_mm: float,
    corner_radius_mm: float,
) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    if not 15.0 <= width_mm <= 300.0:
        issues.append(
            _issue(
                "board_size",
                "error",
                f"Board width {_plain_number(width_mm)} mm is outside 15 to "
                "300 mm.",
            )
        )
    if not 15.0 <= height_mm <= 300.0:
        issues.append(
            _issue(
                "board_size",
                "error",
                f"Board height {_plain_number(height_mm)} mm is outside 15 to "
                "300 mm.",
            )
        )
    if not 0.4 <= thickness_mm <= 3.2:
        issues.append(
            _issue(
                "board_size",
                "error",
                f"Board thickness {_plain_number(thickness_mm)} mm is outside "
                "0.4 to 3.2 mm.",
            )
        )
    radius_limit = min(width_mm, height_mm) / 2.0
    if not 0.0 <= corner_radius_mm <= radius_limit + _EPSILON:
        issues.append(
            _issue(
                "board_size",
                "error",
                f"Board corner radius {_plain_number(corner_radius_mm)} mm is "
                f"outside 0 to {_plain_number(radius_limit)} mm.",
            )
        )
    return issues


def check_carrier(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Check a carrier board spec and return errors first, then warnings."""
    width_mm = float(spec["width_mm"])
    height_mm = float(spec["height_mm"])
    thickness_mm = float(spec["thickness_mm"])
    corner_radius_mm = float(spec["corner_radius_mm"])
    module = spec.get("module")
    if not isinstance(module, dict):
        module = {}
    holes = _parse_holes(spec)
    parts = _parse_parts(spec)

    size_issues = _size_issues(
        width_mm, height_mm, thickness_mm, corner_radius_mm
    )

    module_x = float(module.get("x_mm", 0.0))
    module_y = float(module.get("y_mm", 0.0))
    module_half_x, module_half_y = _rotated_half_extents(
        float(module.get("width_mm", 0.0)) / 2.0,
        float(module.get("height_mm", 0.0)) / 2.0,
        module.get("rotation_deg", 0),
    )
    module_bbox = _bbox(module_x, module_y, module_half_x, module_half_y)

    module_issues: list[dict[str, Any]] = []
    if not _inside_board(module_bbox, width_mm, height_mm, EDGE_MARGIN_MM):
        module_issues.append(
            _issue(
                "module_outside_board",
                "error",
                "The ESP32 module extends past the board edge.",
            )
        )

    half_w = width_mm / 2.0
    half_h = height_mm / 2.0
    hole_outside_issues: list[dict[str, Any]] = []
    hole_overlap_issues: list[dict[str, Any]] = []
    hole_under_module_issues: list[dict[str, Any]] = []
    for hole in holes:
        edge_distance = min(
            hole["x_mm"] + half_w,
            half_w - hole["x_mm"],
            hole["y_mm"] + half_h,
            half_h - hole["y_mm"],
        )
        if edge_distance < hole["radius_mm"] + HOLE_CLEARANCE_MM - _EPSILON:
            hole_outside_issues.append(
                _issue(
                    "hole_outside_board",
                    "error",
                    f"{hole['id']} is too close to the board edge.",
                )
            )
    for index, first in enumerate(holes):
        for second in holes[index + 1 :]:
            dx = first["x_mm"] - second["x_mm"]
            dy = first["y_mm"] - second["y_mm"]
            minimum = first["radius_mm"] + second["radius_mm"] + HOLE_CLEARANCE_MM
            if dx * dx + dy * dy < (minimum - _EPSILON) ** 2:
                hole_overlap_issues.append(
                    _issue(
                        "hole_overlap",
                        "error",
                        f"{first['id']} and {second['id']} overlap.",
                    )
                )
    for hole in holes:
        if _circle_meets_bbox(
            hole["x_mm"], hole["y_mm"], hole["radius_mm"], module_bbox
        ):
            hole_under_module_issues.append(
                _issue(
                    "hole_under_module",
                    "error",
                    f"{hole['id']} sits under the module.",
                )
            )

    part_outside_issues: list[dict[str, Any]] = []
    part_overlap_issues: list[dict[str, Any]] = []
    part_over_hole_issues: list[dict[str, Any]] = []
    warning_issues: list[dict[str, Any]] = []
    for part in parts:
        if not _inside_board(
            part["bbox"], width_mm, height_mm, EDGE_MARGIN_MM
        ):
            part_outside_issues.append(
                _issue(
                    "part_outside_board",
                    "error",
                    f"{part['ref']} extends past the board edge.",
                    part_id=part["id"],
                )
            )
        if _boxes_intersect(part["bbox"], module_bbox):
            warning_issues.append(
                _issue(
                    "part_under_module",
                    "warning",
                    f"{part['ref']} sits under the ESP32 module.",
                    part_id=part["id"],
                )
            )
        for hole in holes:
            if _circle_meets_bbox(
                hole["x_mm"],
                hole["y_mm"],
                hole["radius_mm"] + HOLE_CLEARANCE_MM,
                part["bbox"],
            ):
                part_over_hole_issues.append(
                    _issue(
                        "part_over_hole",
                        "error",
                        f"{part['ref']} is too close to {hole['id']}.",
                        part_id=part["id"],
                    )
                )
    for index, first in enumerate(parts):
        for second in parts[index + 1 :]:
            if _boxes_within_gap(first["bbox"], second["bbox"], PART_GAP_MM):
                part_overlap_issues.append(
                    _issue(
                        "part_overlap",
                        "error",
                        f"{first['ref']} and {second['ref']} overlap.",
                        part_id=first["id"],
                    )
                )

    return [
        *size_issues,
        *module_issues,
        *hole_outside_issues,
        *hole_overlap_issues,
        *part_outside_issues,
        *part_overlap_issues,
        *part_over_hole_issues,
        *hole_under_module_issues,
        *warning_issues,
    ]
