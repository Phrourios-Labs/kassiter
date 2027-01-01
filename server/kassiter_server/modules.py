"""Module catalog loader, validator and project module helpers.

Each module is one JSON file in ``server/kassiter_server/modules/<id>.json``.
The catalog loads at import time and raises ``ModuleCatalogError`` when a file
is missing a field or breaks a schema rule, so a bad catalog stops the server
instead of reaching the bench.

Project ``modules`` entries reference a catalog id with ``template`` and carry
an instance id, a mat position and a rotation. ``validate_module_instances``
checks saved documents; ``parse_module_instances`` returns the valid entries
that resolve to a catalog template for the solver and build steps.
"""

from __future__ import annotations

import copy
import json
import math
import re
from pathlib import Path
from typing import Any

MODULES_DIR = Path(__file__).resolve().parent / "modules"

CATEGORIES: tuple[str, ...] = (
    "Radio",
    "NFC/RFID",
    "Wireless",
    "Sensors",
    "Displays",
    "Actuators",
    "Storage & time",
    "Analog & IO",
)

PIN_USES: tuple[str, ...] = (
    "gnd",
    "supply",
    "input",
    "output",
    "bidirectional",
    "other",
)

ROTATIONS: tuple[int, ...] = (0, 90, 180, 270)

_ID_RE = re.compile(r"^[a-z0-9-]+$")
_PIN_NAME_RE = re.compile(r"^[A-Za-z0-9_+-]+$")
_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

_REQUIRED_KEYS: tuple[str, ...] = (
    "id",
    "name",
    "short_name",
    "prefix",
    "category",
    "summary",
    "interface",
    "width_mm",
    "height_mm",
    "thickness_mm",
    "pcb_color",
    "logic_v",
    "inputs_5v_tolerant",
    "supply",
    "pins",
    "source",
    "source_urls",
)

class ModuleCatalogError(ValueError):
    """A module catalog file failed schema validation."""


class ModuleValidationError(ValueError):
    """A project module entry failed validation."""


def _is_number(value: Any) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
    )


def _check_number(value: Any, where: str, *, positive: bool = False) -> float:
    if not _is_number(value):
        raise ModuleCatalogError(f"{where} must be a finite number.")
    number = float(value)
    if positive and number <= 0:
        raise ModuleCatalogError(f"{where} must be greater than 0.")
    return number


def _check_text(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ModuleCatalogError(f"{where} must be a non-empty string.")
    return value


def validate_module_definition(
    data: Any, expected_id: str | None = None
) -> dict[str, Any]:
    """Validate one module catalog entry and return it."""
    if not isinstance(data, dict):
        raise ModuleCatalogError("Module file must contain a JSON object.")
    for key in _REQUIRED_KEYS:
        if key not in data:
            raise ModuleCatalogError(f"Missing required field {key!r}.")
    module_id = data["id"]
    if not isinstance(module_id, str) or _ID_RE.fullmatch(module_id) is None:
        raise ModuleCatalogError("id must match [a-z0-9-]+.")
    if expected_id is not None and module_id != expected_id:
        raise ModuleCatalogError(
            f"id {module_id!r} must equal the file stem {expected_id!r}."
        )
    for key in ("name", "short_name", "summary", "interface"):
        _check_text(data[key], f"{module_id}.{key}")
    prefix = data["prefix"]
    if not isinstance(prefix, str) or _ID_RE.fullmatch(prefix) is None:
        raise ModuleCatalogError(f"{module_id}.prefix must match [a-z0-9-]+.")
    if data["category"] not in CATEGORIES:
        raise ModuleCatalogError(
            f"{module_id}.category must be one of {', '.join(CATEGORIES)}."
        )
    width = _check_number(data["width_mm"], f"{module_id}.width_mm", positive=True)
    height = _check_number(data["height_mm"], f"{module_id}.height_mm", positive=True)
    _check_number(data["thickness_mm"], f"{module_id}.thickness_mm", positive=True)
    color = data["pcb_color"]
    if not isinstance(color, str) or _COLOR_RE.fullmatch(color) is None:
        raise ModuleCatalogError(f"{module_id}.pcb_color must be a hex colour.")
    logic_v = data["logic_v"]
    if not _is_number(logic_v) or not (
        abs(float(logic_v) - 3.3) < 1e-9 or abs(float(logic_v) - 5.0) < 1e-9
    ):
        raise ModuleCatalogError(f"{module_id}.logic_v must be 3.3 or 5.0.")
    if not isinstance(data["inputs_5v_tolerant"], bool):
        raise ModuleCatalogError(f"{module_id}.inputs_5v_tolerant must be a boolean.")
    supply = data["supply"]
    if not isinstance(supply, dict):
        raise ModuleCatalogError(f"{module_id}.supply must be an object.")
    for key in ("min_v", "max_v", "nominal_v"):
        if key not in supply:
            raise ModuleCatalogError(f"{module_id}.supply is missing {key!r}.")
    min_v = _check_number(supply["min_v"], f"{module_id}.supply.min_v", positive=True)
    max_v = _check_number(supply["max_v"], f"{module_id}.supply.max_v", positive=True)
    nominal_v = _check_number(
        supply["nominal_v"], f"{module_id}.supply.nominal_v", positive=True
    )
    if not (min_v <= nominal_v <= max_v):
        raise ModuleCatalogError(
            f"{module_id}.supply must satisfy min_v <= nominal_v <= max_v."
        )
    if "current_ma" in data and data["current_ma"] is not None:
        current = _check_number(data["current_ma"], f"{module_id}.current_ma")
        if current < 0:
            raise ModuleCatalogError(f"{module_id}.current_ma must be 0 or more.")
    pins = data["pins"]
    if not isinstance(pins, list) or len(pins) < 2:
        raise ModuleCatalogError(f"{module_id}.pins must list at least 2 pins.")
    seen_pins: set[str] = set()
    for index, pin in enumerate(pins):
        where = f"{module_id}.pins[{index}]"
        if not isinstance(pin, dict):
            raise ModuleCatalogError(f"{where} must be an object.")
        for key in ("name", "x_mm", "y_mm", "use", "role"):
            if key not in pin:
                raise ModuleCatalogError(f"{where} is missing {key!r}.")
        name = pin["name"]
        if not isinstance(name, str) or _PIN_NAME_RE.fullmatch(name) is None:
            raise ModuleCatalogError(f"{where}.name must match [A-Za-z0-9_+-]+.")
        if name in seen_pins:
            raise ModuleCatalogError(f"{module_id} pin name {name!r} is repeated.")
        seen_pins.add(name)
        if "label" in pin and pin["label"] is not None:
            _check_text(pin["label"], f"{where}.label")
        x = _check_number(pin["x_mm"], f"{where}.x_mm")
        y = _check_number(pin["y_mm"], f"{where}.y_mm")
        if x < -1e-9 or x > width + 1e-9 or y < -1e-9 or y > height + 1e-9:
            raise ModuleCatalogError(
                f"{where} lies outside the {width:g} x {height:g} mm outline."
            )
        if pin["use"] not in PIN_USES:
            raise ModuleCatalogError(
                f"{where}.use must be one of {', '.join(PIN_USES)}."
            )
        _check_text(pin["role"], f"{where}.role")
    _check_text(data["source"], f"{module_id}.source")
    urls = data["source_urls"]
    if not isinstance(urls, list) or not urls:
        raise ModuleCatalogError(f"{module_id}.source_urls must be a non-empty list.")
    for index, url in enumerate(urls):
        if not isinstance(url, str) or not (
            url.startswith("http://") or url.startswith("https://")
        ):
            raise ModuleCatalogError(
                f"{module_id}.source_urls[{index}] must start with http:// or https://."
            )
    if "notes" in data and data["notes"] is not None:
        notes = data["notes"]
        if not isinstance(notes, list):
            raise ModuleCatalogError(f"{module_id}.notes must be a list.")
        for index, note in enumerate(notes):
            _check_text(note, f"{module_id}.notes[{index}]")
    return data


def load_modules(directory: Path | str = MODULES_DIR) -> dict[str, dict[str, Any]]:
    """Load and validate every catalog JSON file in ``directory``."""
    root = Path(directory)
    if not root.is_dir():
        raise ModuleCatalogError(f"Module catalog folder is missing: {root}")
    files = sorted(root.glob("*.json"))
    if not files:
        raise ModuleCatalogError(f"Module catalog folder has no JSON files: {root}")
    modules: dict[str, dict[str, Any]] = {}
    for path in files:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ModuleCatalogError(f"{path.name} is not valid JSON: {exc}") from exc
        try:
            validated = validate_module_definition(raw, expected_id=path.stem)
        except ModuleCatalogError as exc:
            raise ModuleCatalogError(f"{path.name}: {exc}") from exc
        module_id = validated["id"]
        if module_id in modules:
            raise ModuleCatalogError(f"Duplicate module id {module_id!r}.")
        modules[module_id] = validated
    return modules


def pin_label(pin: dict[str, Any]) -> str:
    label = pin.get("label")
    return label if isinstance(label, str) and label else str(pin["name"])


def pin_names(template: dict[str, Any]) -> tuple[str, ...]:
    return tuple(pin["name"] for pin in template["pins"])


def get_module(template_id: Any) -> dict[str, Any] | None:
    if not isinstance(template_id, str):
        return None
    return MODULES.get(template_id)


def module_list() -> list[dict[str, Any]]:
    """Return the catalog entries in id order as copies."""
    return [copy.deepcopy(module) for module in MODULES.values()]


def _board_ids(project: Any) -> set[str]:
    ids: set[str] = set()
    if not isinstance(project, dict):
        return ids
    raw_boards = project.get("boards")
    if isinstance(raw_boards, list):
        for board in raw_boards:
            if isinstance(board, dict) and isinstance(board.get("id"), str):
                ids.add(board["id"])
    return ids


def validate_module_instances(
    raw_modules: Any, *, board_ids: set[str]
) -> None:
    """Validate a project ``modules`` list, raising ModuleValidationError."""
    if not isinstance(raw_modules, list):
        raise ModuleValidationError("Project modules must be a list.")
    seen: set[str] = set()
    for index, entry in enumerate(raw_modules):
        prefix = f"modules[{index}]"
        if not isinstance(entry, dict):
            raise ModuleValidationError(f"{prefix} must be an object.")
        module_id = entry.get("id")
        if not isinstance(module_id, str) or _ID_RE.fullmatch(module_id) is None:
            raise ModuleValidationError(
                f"{prefix}.id must match [a-z0-9-]+."
            )
        if module_id in seen:
            raise ModuleValidationError(
                f"{prefix}.id is duplicated: {module_id!r}."
            )
        if module_id in board_ids:
            raise ModuleValidationError(
                f"{prefix}.id collides with a board id: {module_id!r}."
            )
        seen.add(module_id)
        template_id = entry.get("template")
        if not isinstance(template_id, str) or template_id not in MODULES:
            raise ModuleValidationError(
                f"{prefix}.template is unknown: {template_id!r}."
            )
        position = entry.get("position")
        if (
            not isinstance(position, (list, tuple))
            or len(position) != 3
            or any(not _is_number(value) for value in position)
        ):
            raise ModuleValidationError(
                f"{prefix}.position must hold 3 finite numbers."
            )
        rotation = entry.get("rotation")
        if (
            isinstance(rotation, bool)
            or not isinstance(rotation, (int, float))
            or not math.isfinite(float(rotation))
            or float(rotation) not in ROTATIONS
        ):
            raise ModuleValidationError(
                f"{prefix}.rotation must be 0, 90, 180 or 270."
            )


def parse_module_instances(project: Any) -> list[dict[str, Any]]:
    """Return valid module instances resolved against the catalog.

    Invalid entries and entries whose template is unknown are skipped, the
    same way the solver skips malformed parts. Board ids win on collision.
    """
    parsed: list[dict[str, Any]] = []
    if not isinstance(project, dict):
        return parsed
    raw_modules = project.get("modules")
    if not isinstance(raw_modules, list):
        return parsed
    board_ids = _board_ids(project)
    seen: set[str] = set()
    for entry in raw_modules:
        if not isinstance(entry, dict):
            continue
        module_id = entry.get("id")
        template_id = entry.get("template")
        if not isinstance(module_id, str) or _ID_RE.fullmatch(module_id) is None:
            continue
        if module_id in seen or module_id in board_ids:
            continue
        template = get_module(template_id)
        if template is None:
            continue
        seen.add(module_id)
        parsed.append(
            {
                "module_id": module_id,
                "template_id": template_id,
                "template": template,
                "pins": {pin["name"]: pin for pin in template["pins"]},
                "pin_order": [pin["name"] for pin in template["pins"]],
                "position": list(entry.get("position", []))
                if isinstance(entry.get("position"), (list, tuple))
                else [],
                "rotation": entry.get("rotation", 0),
            }
        )
    return parsed


MODULES: dict[str, dict[str, Any]] = load_modules()

__all__ = [
    "CATEGORIES",
    "MODULES",
    "MODULES_DIR",
    "ModuleCatalogError",
    "ModuleValidationError",
    "PIN_USES",
    "ROTATIONS",
    "get_module",
    "load_modules",
    "module_list",
    "parse_module_instances",
    "pin_label",
    "pin_names",
    "validate_module_definition",
    "validate_module_instances",
]
