"""Breadboard sizes and tie point geometry for Kassiter.

Two sizes are supported: the 600-point board (60 columns, 50-hole rails) and
the 400-point board (30 columns, 25-hole rails). The 600-point board is the
default when a project has no ``breadboard`` field.
"""

from __future__ import annotations

import re
from typing import Any

DEFAULT_BREADBOARD = "600"

GEOMETRY: dict[str, dict[str, Any]] = {
    "600": {
        "size": "600",
        "cols": 60,
        "rows": 10,
        "rail_holes": 50,
        "tie_points": 600,
        "width_mm": 165.0,
        "depth_mm": 54.3,
    },
    "400": {
        "size": "400",
        "cols": 30,
        "rows": 10,
        "rail_holes": 25,
        "tie_points": 400,
        "width_mm": 84.0,
        "depth_mm": 54.3,
    },
}

_HOLE_PATTERNS: dict[str, re.Pattern[str]] = {
    "600": re.compile(r"^([a-j])([1-9]|[1-5][0-9]|60)$"),
    "400": re.compile(r"^([a-j])([1-9]|[12][0-9]|30)$"),
}

_RAIL_PATTERNS: dict[str, re.Pattern[str]] = {
    "600": re.compile(r"^(TR|TB|BR|BN)([1-9]|[1-4][0-9]|50)$"),
    "400": re.compile(r"^(TR|TB|BR|BN)([1-9]|1[0-9]|2[0-5])$"),
}


def normalize_size(value: Any) -> str:
    """Return a supported size string or raise ValueError."""
    if value is None:
        return DEFAULT_BREADBOARD
    if isinstance(value, str) and value in GEOMETRY:
        return value
    raise ValueError("Breadboard must be '600' or '400'.")


def size_for_project(project: Any) -> str:
    """Return the active breadboard size for a project document."""
    if not isinstance(project, dict):
        return DEFAULT_BREADBOARD
    raw = project.get("breadboard", DEFAULT_BREADBOARD)
    if isinstance(raw, str) and raw in GEOMETRY:
        return raw
    return DEFAULT_BREADBOARD


def geometry(size: str) -> dict[str, Any]:
    return GEOMETRY[size_for_value(size)]


def size_for_value(size: Any) -> str:
    return size if isinstance(size, str) and size in GEOMETRY else DEFAULT_BREADBOARD


def hole_match(anchor: Any, size: str = DEFAULT_BREADBOARD) -> re.Match[str] | None:
    if not isinstance(anchor, str):
        return None
    return _HOLE_PATTERNS[size_for_value(size)].fullmatch(anchor)


def rail_match(anchor: Any, size: str = DEFAULT_BREADBOARD) -> re.Match[str] | None:
    if not isinstance(anchor, str):
        return None
    return _RAIL_PATTERNS[size_for_value(size)].fullmatch(anchor)


def is_hole(anchor: Any, size: str = DEFAULT_BREADBOARD) -> bool:
    return hole_match(anchor, size) is not None


def is_rail(anchor: Any, size: str = DEFAULT_BREADBOARD) -> bool:
    return rail_match(anchor, size) is not None


def is_grid_anchor(anchor: Any, size: str = DEFAULT_BREADBOARD) -> bool:
    return is_hole(anchor, size) or is_rail(anchor, size)
