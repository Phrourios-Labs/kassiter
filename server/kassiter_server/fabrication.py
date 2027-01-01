"""Fabrication handoff exports for Kassiter projects.

The exports reuse the circuit solver for nets, net ids and analysis so a
download always matches what the bench view shows.
"""

from __future__ import annotations

import csv
import io
from typing import Any

from . import breadboards
from .boards import BoardTemplate, pin_anchor
from .circuit import (
    PART_KINDS,
    analyze_project,
    build_nets_full,
    format_buzzer_voltage,
    format_capacitance_nf,
    format_electrolytic_value,
)
from .modules import pin_label

NETLIST_VERSION = 1


def _format_ohms(value: float) -> str:
    if value >= 1_000_000:
        number = f"{value / 1_000_000:.3f}".rstrip("0").rstrip(".")
        return f"{number} M ohm"
    if value >= 1000:
        number = f"{value / 1000:.3f}".rstrip("0").rstrip(".")
        return f"{number} k ohm"
    number = f"{value:.3f}".rstrip("0").rstrip(".")
    return f"{number} ohm"


def _plain_value(value: float) -> int | float:
    return int(value) if value.is_integer() else value


def _ordered_parsed_parts(
    project: dict[str, Any], parsed: dict[str, list[dict[str, Any]]]
) -> list[tuple[str, dict[str, Any]]]:
    by_id: dict[str, tuple[str, dict[str, Any]]] = {}
    for kind in PART_KINDS:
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
    for kind in PART_KINDS:
        for entry in parsed[kind]:
            if entry["part_id"] not in seen:
                seen.add(entry["part_id"])
                ordered.append((kind, entry))
    return ordered


def _is_board_pin(anchor: str, board_map: dict[str, BoardTemplate]) -> bool:
    if ":" not in anchor:
        return False
    board_id, _, pin = anchor.partition(":")
    template = board_map.get(board_id)
    return template is not None and pin in template["pins"]


def _net_label(
    anchors: list[str],
    board_map: dict[str, BoardTemplate],
    modules: dict[str, dict[str, Any]],
    size: str,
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
        match = breadboards.rail_match(anchor, size)
        if match is not None:
            return f"{match.group(1)} rail"
    module_labels: list[str] = []
    for anchor in anchors:
        if ":" not in anchor:
            continue
        instance, _, pin = anchor.partition(":")
        module = modules.get(instance)
        if module is None:
            continue
        pin_def = module["pins"].get(pin)
        if pin_def is None:
            continue
        label = f"{module['template']['short_name']} {pin_label(pin_def)}"
        if label not in module_labels:
            module_labels.append(label)
    if module_labels:
        return " / ".join(module_labels)
    return None


def _components(
    project: dict[str, Any],
    parsed: dict[str, list[dict[str, Any]]],
    net_of: dict[str, str],
) -> list[dict[str, Any]]:
    components: list[dict[str, Any]] = []
    for kind, entry in _ordered_parsed_parts(project, parsed):
        component: dict[str, Any] = {
            "ref": entry["name"],
            "id": entry["part_id"],
            "kind": kind,
        }
        if kind == "resistor":
            component["value"] = _plain_value(float(entry["value"]))
        elif kind == "led":
            component["color"] = entry["color"]
        elif kind == "button":
            component["pressed"] = bool(entry["pressed"])
        elif kind == "capacitor":
            component["capacitance_nf"] = _plain_value(
                float(entry["capacitance_nf"])
            )
        elif kind == "electrolytic":
            component["capacitance_uf"] = _plain_value(
                float(entry["capacitance_uf"])
            )
            component["voltage"] = _plain_value(float(entry["voltage"]))
        elif kind == "diode":
            component["model"] = entry["model"]
        else:
            component["rated_v"] = _plain_value(float(entry["rated_v"]))
        component["pins"] = {
            pin_name: net_of[anchor]
            for pin_name, anchor in entry["pins"].items()
        }
        components.append(component)
    return components


def build_netlist(project: dict[str, Any]) -> dict[str, Any]:
    """Build a deterministic JSON-ready netlist for a project."""
    (
        built_nets,
        net_of,
        board_map,
        board_order,
        parsed,
        _build_warnings,
    ) = build_nets_full(project)
    analysis = analyze_project(project)
    size = breadboards.size_for_project(project)
    parsed_modules = parsed.get("modules", [])
    module_by_id = {module["module_id"]: module for module in parsed_modules}

    boards = [
        {
            "id": board_id,
            "template": board_map[board_id]["id"],
            "name": board_map[board_id]["name"],
            "pins": [
                pin_anchor(board_id, pin) for pin in board_map[board_id]["pins"]
            ],
        }
        for board_id in board_order
    ]
    modules = []
    for module in parsed_modules:
        template = module["template"]
        module_id = module["module_id"]
        modules.append(
            {
                "id": module_id,
                "template": module["template_id"],
                "name": template["name"],
                "category": template["category"],
                "interface": template["interface"],
                "logic_v": template["logic_v"],
                "supply": dict(template["supply"]),
                "pins": {
                    pin["name"]: net_of.get(f"{module_id}:{pin['name']}")
                    for pin in template["pins"]
                },
            }
        )
    module_anchors = {
        f"{module['module_id']}:{pin['name']}"
        for module in parsed_modules
        for pin in module["template"]["pins"]
    }
    nets = [
        {
            "id": net["id"],
            "anchors": list(net["anchors"]),
            "label": _net_label(
                net["anchors"], board_map, module_by_id, size
            ),
            "board_pins": [
                anchor
                for anchor in net["anchors"]
                if _is_board_pin(anchor, board_map)
            ],
            "module_pins": [
                anchor
                for anchor in net["anchors"]
                if anchor in module_anchors
            ],
        }
        for net in built_nets
    ]
    project_info = {
        "id": project.get("id"),
        "name": project.get("name"),
        "revision": project.get("revision"),
    }
    return {
        "version": NETLIST_VERSION,
        "project": project_info,
        "boards": boards,
        "modules": modules,
        "components": _components(project, parsed, net_of),
        "nets": nets,
        "analysis": {
            "status": analysis["status"],
            "powered": analysis["powered"],
            "warnings": analysis["warnings"],
        },
    }


def build_bom_rows(project: dict[str, Any]) -> list[dict[str, str]]:
    """Build BOM rows with one row per board or component."""
    (
        _nets,
        _net_of,
        board_map,
        board_order,
        parsed,
        _warnings,
    ) = build_nets_full(project)
    rows: list[dict[str, str]] = []
    for board_id in board_order:
        template = board_map[board_id]
        rows.append(
            {
                "Reference": board_id,
                "Kind": "Board",
                "Value": template["name"],
                "Notes": f"template {template['id']}",
            }
        )
    for module in parsed.get("modules", []):
        template = module["template"]
        supply = template["supply"]
        rows.append(
            {
                "Reference": module["module_id"],
                "Kind": "Module",
                "Value": template["name"],
                "Notes": (
                    f"template {module['template_id']}; "
                    f"interface {template['interface']}; "
                    f"supply {supply['min_v']:g} to {supply['max_v']:g} V; "
                    f"logic {template['logic_v']:g} V"
                ),
            }
        )
    for kind, entry in _ordered_parsed_parts(project, parsed):
        pins = entry["pins"]
        if kind == "resistor":
            value = _format_ohms(float(entry["value"]))
            notes = f"part {entry['part_id']}; {pins['a']} to {pins['b']}"
            row_kind = "Resistor"
        elif kind == "led":
            value = str(entry["color"]).capitalize()
            notes = (
                f"part {entry['part_id']}; "
                f"anode {pins['anode']}, cathode {pins['cathode']}"
            )
            row_kind = "LED"
        elif kind == "button":
            value = "Pushbutton"
            state = "pressed" if entry["pressed"] else "released"
            notes = f"part {entry['part_id']}; {state}; {pins['a']} to {pins['b']}"
            row_kind = "Button"
        elif kind == "capacitor":
            value = format_capacitance_nf(float(entry["capacitance_nf"]))
            notes = f"part {entry['part_id']}; {pins['a']} to {pins['b']}"
            row_kind = "Capacitor"
        elif kind == "electrolytic":
            value = format_electrolytic_value(
                float(entry["capacitance_uf"]), float(entry["voltage"])
            )
            notes = (
                f"part {entry['part_id']}; "
                f"plus {pins['plus']}, minus {pins['minus']}"
            )
            row_kind = "Electrolytic capacitor"
        elif kind == "diode":
            value = str(entry["model"])
            notes = (
                f"part {entry['part_id']}; "
                f"anode {pins['anode']}, cathode {pins['cathode']}"
            )
            row_kind = "Diode"
        else:
            value = format_buzzer_voltage(float(entry["rated_v"]))
            notes = (
                f"part {entry['part_id']}; "
                f"plus {pins['plus']}, minus {pins['minus']}"
            )
            row_kind = "Buzzer"
        rows.append(
            {
                "Reference": str(entry["name"]),
                "Kind": row_kind,
                "Value": value,
                "Notes": notes,
            }
        )
    return rows


def render_bom_csv(project: dict[str, Any]) -> str:
    """Render BOM rows as CSV with LF line endings."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["Reference", "Kind", "Value", "Notes"])
    for row in build_bom_rows(project):
        writer.writerow(
            [row["Reference"], row["Kind"], row["Value"], row["Notes"]]
        )
    return buffer.getvalue()


def _one_line(value: Any) -> str:
    return " ".join(str(value).split())


def _table_cell(value: Any) -> str:
    return _one_line(value).replace("|", "\\|")


def _power_lines(project: dict[str, Any], powered: bool) -> list[str]:
    lines = ["Power is on." if powered else "Power is off."]
    bench = project.get("bench")
    outputs = bench.get("outputs") if isinstance(bench, dict) else None
    if isinstance(outputs, dict) and outputs:
        lines.append("")
        lines.append("Bench outputs:")
        for pin in sorted(outputs):
            lines.append(f"- {_one_line(pin)}: {_one_line(outputs[pin])}")
    return lines


def render_build_sheet(project: dict[str, Any]) -> str:
    """Render a deterministic Markdown build sheet for a project."""
    netlist = build_netlist(project)
    rows = build_bom_rows(project)
    project_info = netlist["project"]
    name = _one_line(project_info.get("name") or "Untitled project")
    project_id = _one_line(project_info.get("id") or "")
    revision = _one_line(project_info.get("revision") or "")
    analysis = netlist["analysis"]

    lines: list[str] = ["# Build sheet", ""]
    lines.append(f"Project: {name} ({project_id})")
    lines.append(f"Revision: {revision}")
    lines.append("")

    lines.append("## Boards")
    lines.append("")
    if netlist["boards"]:
        for board in netlist["boards"]:
            lines.append(
                f"- {_one_line(board['id'])}: {_one_line(board['name'])} "
                f"({_one_line(board['template'])}, "
                f"{len(board['pins'])} pins)"
            )
    else:
        lines.append("No boards.")
    lines.append("")

    lines.append("## Modules")
    lines.append("")
    if netlist["modules"]:
        for module in netlist["modules"]:
            supply = module["supply"]
            lines.append(
                f"- {_one_line(module['id'])}: {_one_line(module['name'])} "
                f"({_one_line(module['template'])}, "
                f"{_one_line(module['interface'])}, "
                f"{supply['min_v']:g} to {supply['max_v']:g} V supply, "
                f"{module['logic_v']:g} V logic)"
            )
    else:
        lines.append("No modules.")
    lines.append("")

    lines.append("## Power state")
    lines.append("")
    lines.extend(_power_lines(project, bool(analysis["powered"])))
    lines.append("")

    lines.append("## Parts and BOM")
    lines.append("")
    if rows:
        lines.append("| Reference | Kind | Value | Notes |")
        lines.append("| --- | --- | --- | --- |")
        for row in rows:
            lines.append(
                "| "
                + " | ".join(
                    _table_cell(row[column])
                    for column in ("Reference", "Kind", "Value", "Notes")
                )
                + " |"
            )
    else:
        lines.append("No parts.")
    lines.append("")

    lines.append("## Nets and connections")
    lines.append("")
    if netlist["nets"]:
        for net in netlist["nets"]:
            label = f" {net['label']}" if net["label"] else ""
            anchors = ", ".join(net["anchors"])
            board_pins = (
                ", ".join(net["board_pins"]) if net["board_pins"] else "none"
            )
            lines.append(
                f"- {net['id']}{label}: anchors {anchors}. "
                f"Board pins: {board_pins}."
            )
    else:
        lines.append("No nets.")
    lines.append("")

    lines.append("## Solver warnings")
    lines.append("")
    lines.append(f"Status: {_one_line(analysis['status'])}")
    warnings = analysis["warnings"]
    if warnings:
        for warning in warnings:
            severity = _one_line(warning.get("severity", ""))
            code = _one_line(warning.get("code", ""))
            message = _one_line(warning.get("message", ""))
            part_id = warning.get("part_id")
            suffix = (
                f" (part {_one_line(part_id)})" if part_id is not None else ""
            )
            lines.append(f"- [{severity}] {code}: {message}{suffix}")
    else:
        lines.append("No solver warnings.")
    lines.append("")

    lines.append("## Sign-off")
    lines.append("")
    lines.append(
        "Kassiter did not run electrical sign-off. This build sheet is a "
        "planning aid only. Check the wiring and the board before applying "
        "power."
    )
    lines.append("")
    return "\n".join(lines)
