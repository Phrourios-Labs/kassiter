"""Guided build steps for Kassiter projects.

``build_steps`` returns the contract shape with these keys: ``project_id``,
``project_name``, ``revision``, ``board``, ``counts``, ``checks``, ``steps``
and ``markdown_filename``. No extra keys are added.

Steps list every valid part in saved order, then every wire in saved order.
Malformed parts and wires are skipped. The solver check block comes from
``circuit.analyze_project`` and never mutates the project.

Part detail sentences name the valid pin anchors. Two or more breadboard
holes read "Breadboard holes e18 and e22."; other anchor mixes use the anchor
label sentence. Wire steps carry the saved colour, or "wire" when none is
saved; the title reads "(<colour> wire)" or "(wire)".
"""

from __future__ import annotations

import math
import re
from typing import Any

from . import breadboards
from .boards import BOARD_TEMPLATES, BoardTemplate
from .circuit import LED_VF, analyze_project
from .modules import MODULES, pin_label

_PART_ID_RE = re.compile(r"^[a-z0-9-]+$")

REQUIRED_PINS: dict[str, tuple[str, ...]] = {
    "resistor": ("a", "b"),
    "led": ("anode", "cathode"),
    "button": ("a", "b"),
    "capacitor": ("a", "b"),
    "electrolytic": ("plus", "minus"),
    "diode": ("anode", "cathode"),
    "buzzer": ("plus", "minus"),
}

LED_COLORS: tuple[str, ...] = tuple(LED_VF)

DIODE_MODELS: tuple[str, ...] = ("1N4148", "1N4007")
BUZZER_RATED_V: tuple[float, ...] = (3.3, 5.0, 12.0)

# Part schema shared with the MCP list_parts tool.
PART_CATALOG: list[dict[str, Any]] = [
    {
        "kind": "resistor",
        "pins": ["a", "b"],
        "fields": [
            {
                "name": "value",
                "type": "number",
                "min": 1,
                "max": 10000000,
                "unit": "ohm",
            }
        ],
        "choices": [],
        "defaults": {"value": 220},
    },
    {
        "kind": "led",
        "pins": ["anode", "cathode"],
        "fields": [
            {
                "name": "color",
                "type": "string",
                "choices": list(LED_COLORS),
            }
        ],
        "choices": list(LED_COLORS),
        "defaults": {"color": "red"},
    },
    {
        "kind": "button",
        "pins": ["a", "b"],
        "fields": [
            {"name": "pressed", "type": "boolean", "optional": True}
        ],
        "choices": [],
        "defaults": {"pressed": False},
    },
    {
        "kind": "capacitor",
        "pins": ["a", "b"],
        "fields": [
            {
                "name": "capacitance_nf",
                "type": "number",
                "min": 0.1,
                "max": 10000000,
                "unit": "nF",
            }
        ],
        "choices": [],
        "defaults": {"capacitance_nf": 100},
    },
    {
        "kind": "electrolytic",
        "pins": ["plus", "minus"],
        "fields": [
            {
                "name": "capacitance_uf",
                "type": "number",
                "min": 0.1,
                "max": 100000,
                "unit": "uF",
            },
            {
                "name": "voltage",
                "type": "number",
                "min": 1,
                "max": 100,
                "unit": "V",
            },
        ],
        "choices": [],
        "defaults": {"capacitance_uf": 10, "voltage": 25},
    },
    {
        "kind": "diode",
        "pins": ["anode", "cathode"],
        "fields": [
            {
                "name": "model",
                "type": "string",
                "choices": list(DIODE_MODELS),
            }
        ],
        "choices": list(DIODE_MODELS),
        "defaults": {"model": "1N4007"},
    },
    {
        "kind": "buzzer",
        "pins": ["plus", "minus"],
        "fields": [
            {
                "name": "rated_v",
                "type": "number",
                "choices": [3.3, 5, 12],
                "unit": "V",
            }
        ],
        "choices": [3.3, 5, 12],
        "defaults": {"rated_v": 5},
    },
]

_RAIL_LABELS: dict[str, str] = {
    "TR": "top red rail (+) hole",
    "TB": "top blue rail (\u2212) hole",
    "BR": "bottom red rail (+) hole",
    "BN": "bottom blue rail (\u2212) hole",
}


def _is_number(value: Any) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(float(value))
    )


def _trim_number(value: float) -> str:
    if not math.isfinite(value):
        return "0"
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _format_sig(value: float, digits: int = 3) -> str:
    """Format a finite number with at most ``digits`` significant digits."""
    if value == 0:
        return "0"
    magnitude = math.floor(math.log10(abs(value)))
    decimals = digits - 1 - magnitude
    if decimals >= 0:
        rounded = round(value, decimals)
        text = f"{rounded:.{decimals}f}"
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return "0" if text in ("", "-0") else text
    factor = 10 ** (-decimals)
    rounded = round(value / factor) * factor
    return str(int(round(rounded)))


def _format_resistance(value: float) -> str:
    if value >= 1_000_000:
        return f"{_trim_number(value / 1_000_000)} M\u03a9"
    if value >= 1000:
        return f"{_trim_number(value / 1000)} k\u03a9"
    return f"{_trim_number(value)} \u03a9"


def _format_capacitance_nf(value: float) -> str:
    if value < 1000:
        return f"{_trim_number(value)} nF"
    return f"{_format_sig(value / 1000)} \u00b5F"


def _board_context(
    project: dict[str, Any],
) -> tuple[
    dict[str, BoardTemplate],
    dict[str, str],
    dict[str, tuple[str, ...]],
]:
    """Return known board templates, display names and pin lists by instance."""
    board_map: dict[str, BoardTemplate] = {}
    labels: dict[str, str] = {}
    pins_by_instance: dict[str, tuple[str, ...]] = {}
    raw_boards = project.get("boards")
    if not isinstance(raw_boards, list):
        return board_map, labels, pins_by_instance
    for entry in raw_boards:
        if not isinstance(entry, dict):
            continue
        instance = entry.get("id")
        template_id = entry.get("template")
        if (
            not isinstance(instance, str)
            or not isinstance(template_id, str)
            or instance in labels
        ):
            continue
        template = BOARD_TEMPLATES.get(template_id)
        if template is None:
            labels[instance] = template_id
            continue
        board_map[instance] = template
        labels[instance] = template["name"]
        pins_by_instance[instance] = template["pins"]
    return board_map, labels, pins_by_instance


def _board_info(project: dict[str, Any]) -> dict[str, Any]:
    raw_boards = project.get("boards")
    entry: dict[str, Any] | None = None
    if isinstance(raw_boards, list):
        for item in raw_boards:
            if isinstance(item, dict):
                entry = item
                break
    if entry is None:
        return {"template": None, "name": None, "instance": None}
    template_id = entry.get("template")
    if not isinstance(template_id, str):
        template_id = None
    instance = entry.get("id")
    if not isinstance(instance, str):
        instance = None
    if template_id is not None and template_id in BOARD_TEMPLATES:
        name = BOARD_TEMPLATES[template_id]["name"]
    else:
        name = template_id if template_id is not None else instance
    return {"template": template_id, "name": name, "instance": instance}


def _module_context(
    project: dict[str, Any],
) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """Return valid module instances by id and board ids on the project."""
    board_ids: set[str] = set()
    raw_boards = project.get("boards")
    if isinstance(raw_boards, list):
        for entry in raw_boards:
            if isinstance(entry, dict) and isinstance(entry.get("id"), str):
                board_ids.add(entry["id"])
    modules: dict[str, dict[str, Any]] = {}
    raw_modules = project.get("modules")
    if isinstance(raw_modules, list):
        for entry in raw_modules:
            if not isinstance(entry, dict):
                continue
            module_id = entry.get("id")
            template_id = entry.get("template")
            if (
                not isinstance(module_id, str)
                or _PART_ID_RE.fullmatch(module_id) is None
            ):
                continue
            if module_id in board_ids or module_id in modules:
                continue
            if not isinstance(template_id, str) or template_id not in MODULES:
                continue
            template = MODULES[template_id]
            modules[module_id] = {
                "id": module_id,
                "template_id": template_id,
                "template": template,
                "pins": {pin["name"]: pin for pin in template["pins"]},
            }
    return modules, board_ids


def _is_valid_anchor(
    anchor: Any,
    board_map: dict[str, BoardTemplate],
    modules: dict[str, dict[str, Any]],
    size: str,
) -> bool:
    if not isinstance(anchor, str):
        return False
    if breadboards.is_grid_anchor(anchor, size):
        return True
    if ":" in anchor:
        board_id, _, pin = anchor.partition(":")
        template = board_map.get(board_id)
        if template is not None and pin in template["pins"]:
            return True
        module = modules.get(board_id)
        if module is not None and pin in module["pins"]:
            return True
    return False


def _anchor_label(
    anchor: str,
    labels: dict[str, str],
    pins_by_instance: dict[str, tuple[str, ...]],
    modules: dict[str, dict[str, Any]],
    size: str,
) -> str:
    if breadboards.is_hole(anchor, size):
        return f"breadboard hole {anchor}"
    rail = breadboards.rail_match(anchor, size)
    if rail is not None:
        return f"{_RAIL_LABELS[rail.group(1)]} {rail.group(2)}"
    if ":" in anchor:
        instance, _, pin = anchor.partition(":")
        if instance in labels:
            known_pins = pins_by_instance.get(instance)
            if known_pins is None or pin in known_pins:
                return f"{labels[instance]} pin {pin}"
        module = modules.get(instance)
        if module is not None and pin in module["pins"]:
            template = module["template"]
            return f"{template['short_name']} {pin_label(module['pins'][pin])}"
    return anchor


def _part_label(part: dict[str, Any]) -> tuple[str, str] | None:
    """Validate one part and return its title label and kind."""
    kind = part.get("kind")
    if kind not in REQUIRED_PINS:
        return None
    if kind == "resistor":
        value = part.get("value")
        if not _is_number(value) or not (1 <= float(value) <= 10_000_000):
            return None
        return f"{_format_resistance(float(value))}", kind
    if kind == "led":
        color = part.get("color")
        if color not in LED_VF:
            return None
        return f"{color} LED", kind
    if kind == "button":
        pressed = part.get("pressed", False)
        if not isinstance(pressed, bool):
            return None
        return "pushbutton", kind
    if kind == "capacitor":
        value = part.get("capacitance_nf")
        if not _is_number(value) or not (0.1 <= float(value) <= 10_000_000):
            return None
        return f"{_format_capacitance_nf(float(value))} capacitor", kind
    if kind == "electrolytic":
        capacitance = part.get("capacitance_uf")
        voltage = part.get("voltage")
        if not _is_number(capacitance) or not (
            0.1 <= float(capacitance) <= 100_000
        ):
            return None
        if not _is_number(voltage) or not (1 <= float(voltage) <= 100):
            return None
        label = (
            f"{_format_sig(float(capacitance))} \u00b5F "
            f"{_trim_number(float(voltage))} V electrolytic capacitor"
        )
        return label, kind
    if kind == "diode":
        model = part.get("model")
        if model not in DIODE_MODELS:
            return None
        return f"{model} diode", kind
    # buzzer
    rated = part.get("rated_v")
    if not _is_number(rated):
        return None
    rated_value = float(rated)
    if not any(abs(rated_value - allowed) < 1e-9 for allowed in BUZZER_RATED_V):
        return None
    return f"{_trim_number(rated_value)} V buzzer", kind


def _part_detail(
    anchors: list[str],
    labels: dict[str, str],
    pins_by_instance: dict[str, tuple[str, ...]],
    modules: dict[str, dict[str, Any]],
    size: str,
) -> str:
    if all(breadboards.is_hole(anchor, size) for anchor in anchors):
        word = "hole" if len(anchors) == 1 else "holes"
        return f"Breadboard {word} {' and '.join(anchors)}."
    text = " and ".join(
        _anchor_label(anchor, labels, pins_by_instance, modules, size)
        for anchor in anchors
    )
    return f"{text[0].upper()}{text[1:]}."


def _part_steps(
    project: dict[str, Any],
    board_map: dict[str, BoardTemplate],
    labels: dict[str, str],
    pins_by_instance: dict[str, tuple[str, ...]],
    modules: dict[str, dict[str, Any]],
    size: str,
) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    raw_parts = project.get("parts")
    if not isinstance(raw_parts, list):
        return steps
    seen_ids: set[str] = set()
    for part in raw_parts:
        if not isinstance(part, dict):
            continue
        part_id = part.get("id")
        if not isinstance(part_id, str) or _PART_ID_RE.fullmatch(part_id) is None:
            continue
        if part_id in seen_ids:
            continue
        seen_ids.add(part_id)
        parsed = _part_label(part)
        if parsed is None:
            continue
        label, _kind = parsed
        pins = part.get("pins")
        if not isinstance(pins, dict):
            continue
        anchors: list[str] = []
        for pin_name in REQUIRED_PINS[part["kind"]]:
            anchor = pins.get(pin_name)
            if _is_valid_anchor(anchor, board_map, modules, size):
                anchors.append(anchor)
        if not anchors:
            continue
        raw_name = part.get("name")
        ref = raw_name if isinstance(raw_name, str) and raw_name else part_id
        steps.append(
            {
                "number": 0,
                "kind": "part",
                "part_id": part_id,
                "ref": ref,
                "title": f"Place {ref} ({label})",
                "detail": _part_detail(
                    anchors, labels, pins_by_instance, modules, size
                ),
                "anchors": anchors,
            }
        )
    return steps


def _module_steps(
    modules: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    for module in modules.values():
        template = module["template"]
        ref = template["short_name"]
        supply = template["supply"]
        steps.append(
            {
                "number": 0,
                "kind": "module",
                "module_id": module["id"],
                "ref": ref,
                "title": f"Place module {ref} beside the breadboard.",
                "detail": (
                    f"{template['name']} ({module['template_id']}); "
                    f"{template['interface']}; "
                    f"{supply['min_v']:g} to {supply['max_v']:g} V supply, "
                    f"{template['logic_v']:g} V logic."
                ),
                "anchors": [],
            }
        )
    return steps


def _wire_steps(
    project: dict[str, Any],
    labels: dict[str, str],
    pins_by_instance: dict[str, tuple[str, ...]],
    modules: dict[str, dict[str, Any]],
    size: str,
) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    raw_wires = project.get("wires")
    if not isinstance(raw_wires, list):
        return steps
    for wire in raw_wires:
        if not isinstance(wire, dict):
            continue
        start = wire.get("from")
        end = wire.get("to")
        if not isinstance(start, str) or not isinstance(end, str):
            continue
        wire_id = wire.get("id")
        if not isinstance(wire_id, str):
            wire_id = None
        raw_color = wire.get("color")
        saved_color = (
            raw_color if isinstance(raw_color, str) and raw_color else None
        )
        color = saved_color if saved_color is not None else "wire"
        from_label = _anchor_label(start, labels, pins_by_instance, modules, size)
        to_label = _anchor_label(end, labels, pins_by_instance, modules, size)
        if saved_color is not None:
            suffix = f"{saved_color} wire"
        else:
            suffix = "wire"
        steps.append(
            {
                "number": 0,
                "kind": "wire",
                "wire_id": wire_id,
                "color": color,
                "title": f"Wire {from_label} to {to_label} ({suffix})",
                "detail": f"From {from_label} to {to_label}.",
                "from": {"anchor": start, "label": from_label},
                "to": {"anchor": end, "label": to_label},
            }
        )
    return steps


def _checks(project: dict[str, Any]) -> dict[str, Any]:
    analysis = analyze_project(project)
    if not isinstance(analysis, dict):
        return {"status": "off", "warnings": []}
    warnings: list[dict[str, str]] = []
    raw_warnings = analysis.get("warnings")
    if isinstance(raw_warnings, list):
        for warning in raw_warnings:
            if not isinstance(warning, dict):
                continue
            warnings.append(
                {
                    "code": str(warning.get("code", "")),
                    "severity": str(warning.get("severity", "")),
                    "title": str(warning.get("title", "")),
                    "message": str(warning.get("message", "")),
                }
            )
    status = analysis.get("status", "off")
    return {"status": status if isinstance(status, str) else "off", "warnings": warnings}


def build_steps(project: dict) -> dict:
    """Build the guided build steps for one project document."""
    if not isinstance(project, dict):
        project = {}
    size = breadboards.size_for_project(project)
    board_map, labels, pins_by_instance = _board_context(project)
    modules, _board_ids = _module_context(project)
    part_steps = _part_steps(
        project, board_map, labels, pins_by_instance, modules, size
    )
    module_steps = _module_steps(modules)
    wire_steps = _wire_steps(
        project, labels, pins_by_instance, modules, size
    )
    steps = part_steps + module_steps + wire_steps
    for index, step in enumerate(steps, start=1):
        step["number"] = index
    return {
        "project_id": project.get("id"),
        "project_name": project.get("name"),
        "revision": project.get("revision"),
        "board": _board_info(project),
        "counts": {
            "parts": len(part_steps),
            "wires": len(wire_steps),
            "steps": len(steps),
        },
        "checks": _checks(project),
        "steps": steps,
        "markdown_filename": "build-steps.md",
    }


def _one_line(value: Any) -> str:
    return " ".join(str(value).split())


def build_steps_markdown(project: dict) -> str:
    """Render a deterministic printable Markdown build guide."""
    data = build_steps(project)
    name = _one_line(data.get("project_name") or "Untitled project")
    project_id = data.get("project_id")
    revision = data.get("revision")
    board = data.get("board") or {}
    counts = data.get("counts") or {}
    checks = data.get("checks") or {}
    steps = data.get("steps") or []

    lines: list[str] = [f"# Build steps: {name}", ""]
    if project_id is not None and str(project_id):
        lines.append(f"Project: {name} ({_one_line(project_id)})")
    else:
        lines.append(f"Project: {name}")
    lines.append(
        f"Revision: {_one_line(revision) if revision is not None else 'unknown'}"
    )
    board_name = board.get("name")
    if isinstance(board_name, str) and board_name:
        parts = [board_name]
        if board.get("template"):
            parts.append(_one_line(board["template"]))
        if board.get("instance"):
            parts.append(f"instance {_one_line(board['instance'])}")
        lines.append(f"Board: {', '.join(parts)}")
    else:
        lines.append("Board: none")
    lines.append(
        f"Counts: {counts.get('parts', 0)} parts, "
        f"{counts.get('wires', 0)} wires, {counts.get('steps', 0)} steps"
    )
    lines.append("")

    lines.append("## Checks")
    lines.append("")
    lines.append(f"Status: {_one_line(checks.get('status', 'off'))}")
    warnings = checks.get("warnings") or []
    if warnings:
        for warning in warnings:
            lines.append(
                f"- [{_one_line(warning.get('severity', ''))}] "
                f"{_one_line(warning.get('code', ''))} "
                f"({_one_line(warning.get('title', ''))}): "
                f"{_one_line(warning.get('message', ''))}"
            )
    else:
        lines.append("No check problems.")
    lines.append("")

    lines.append("## Steps")
    lines.append("")
    if steps:
        for step in steps:
            lines.append(f"- [ ] {step['number']}. {_one_line(step['title'])}")
            lines.append(f"  {_one_line(step['detail'])}")
    else:
        lines.append("No steps.")
    lines.append("")

    lines.append("## Before you build")
    lines.append("")
    lines.append(
        "Turn the bench power off while you build. Kassiter did not run "
        "electrical sign-off. Check the wiring and the board before you "
        "apply power."
    )
    lines.append("")
    return "\n".join(lines)
