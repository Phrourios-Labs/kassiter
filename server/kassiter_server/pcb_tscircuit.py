"""Deterministic tscircuit TSX generation and CLI export for Kassiter PCBs."""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .pcb import build_board_spec
from .pcb_design import rotate_point

TSCI_ENV = "KASSITER_TSCI_BIN"
TSCI_TIMEOUT_ENV = "KASSITER_TSCI_TIMEOUT_S"
DEFAULT_EXPORT_TIMEOUT_S = 90.0
MAX_EXPORT_TIMEOUT_S = 300.0
MAX_EXPORT_BYTES = 32 * 1024 * 1024
MAX_OUTPUT_CHARS = 4_000
MAX_STDOUT_CHARS = 1_500

EXPORT_FORMATS: dict[str, dict[str, str]] = {
    "gerbers": {
        "tsci_format": "gerbers",
        "media_type": "application/zip",
        "extension": ".zip",
        "suffix": "gerbers.zip",
    },
    "kicad-zip": {
        "tsci_format": "kicad_zip",
        "media_type": "application/zip",
        "extension": ".zip",
        "suffix": "kicad.zip",
    },
    "pcb-svg": {
        "tsci_format": "pcb-svg",
        "media_type": "image/svg+xml",
        "extension": ".svg",
        "suffix": "pcb.svg",
    },
    "schematic-svg": {
        "tsci_format": "schematic-svg",
        "media_type": "image/svg+xml",
        "extension": ".svg",
        "suffix": "schematic.svg",
    },
    "json": {
        "tsci_format": "json",
        "media_type": "application/json",
        "extension": ".json",
        "suffix": "circuit.json",
    },
    "readable-netlist": {
        "tsci_format": "readable-netlist",
        "media_type": "text/plain",
        "extension": ".txt",
        "suffix": "netlist.txt",
    },
}


class PcbToolchainUnavailable(Exception):
    """tsci is missing or cannot be run."""


class PcbExportFailed(Exception):
    """tsci exited with an error or produced no usable output."""

    def __init__(self, message: str, stderr: str = "") -> None:
        super().__init__(message)
        self.stderr = stderr


class PcbExportTimeout(Exception):
    """tsci export exceeded the fixed time limit."""


def _is_executable_file(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def resolve_tsci(explicit: str | os.PathLike[str] | None = None) -> Path:
    install_hint = "Install the tscircuit CLI with: npm install -g tscircuit."
    if explicit:
        path = Path(explicit).expanduser()
        if _is_executable_file(path):
            return path
        raise PcbToolchainUnavailable(
            f"tsci was not found at {path}. {install_hint}"
        )
    configured = os.environ.get(TSCI_ENV, "").strip()
    if configured:
        path = Path(configured).expanduser()
        if _is_executable_file(path):
            return path
        raise PcbToolchainUnavailable(
            f"{TSCI_ENV} points to a missing tsci binary: {path}. {install_hint}"
        )
    found = shutil.which("tsci")
    if found:
        return Path(found)
    for fallback in (
        Path.home() / ".local" / "bin" / "tsci",
        Path.home() / ".npm-global" / "bin" / "tsci",
    ):
        if _is_executable_file(fallback):
            return fallback
    raise PcbToolchainUnavailable(
        "tsci is not installed. Install the tscircuit CLI with: "
        "npm install -g tscircuit. Or set KASSITER_TSCI_BIN to the tsci path."
    )


def _format_number(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Expected a number, got {value!r}.")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"Expected a finite number, got {value!r}.")
    if number == 0:
        return "0"
    if number.is_integer():
        return str(int(number))
    return f"{number:.3f}".rstrip("0").rstrip(".")


def _js_string(value: Any) -> str:
    text = " ".join(str(value).splitlines())
    return json.dumps(text, ensure_ascii=False)


_SAFE_ATTR_RE = re.compile(r"^[A-Za-z0-9 _.:/+\-()>,;=*#%!?\[\]@~^|]+$")


def _attr(name: str, value: Any) -> str:
    text = str(value)
    if text and _SAFE_ATTR_RE.fullmatch(text):
        return f'{name}="{text}"'
    return f"{name}={{{_js_string(text)}}}"


def _one_line(value: Any) -> str:
    return " ".join(str(value).split())


def _pin_labels_attr(labels: dict[str, str]) -> str:
    return "pinLabels={" + json.dumps(labels, ensure_ascii=False) + "}"


def _node_selector(node: dict[str, Any]) -> str:
    ref = _one_line(node.get("ref", ""))
    if node.get("kind") == "header":
        pin = _one_line(node.get("pin", ""))
    else:
        pin = _one_line(node.get("pcb_pin", ""))
    return f".{ref} > .{pin}"


def _title_for(spec: dict[str, Any]) -> str:
    project = spec.get("project")
    name = project.get("name") if isinstance(project, dict) else None
    clean = _one_line(name) if isinstance(name, str) and name.strip() else "Kassiter"
    if len(clean) > 40:
        clean = clean[:40].rstrip()
    if spec.get("template") == "esp32-carrier":
        return clean
    if clean.lower().endswith("shield"):
        return clean
    return f"{clean} shield"


def _warning_comments(spec: dict[str, Any]) -> list[str]:
    warnings = spec.get("warnings")
    if not isinstance(warnings, list) or not warnings:
        return ["// Warnings: none."]
    lines = [f"// Warnings ({len(warnings)}):"]
    for warning in warnings:
        if not isinstance(warning, dict):
            continue
        severity = _one_line(warning.get("severity", "warning"))
        code = _one_line(warning.get("code", "warning"))
        message = _one_line(warning.get("message", ""))
        lines.append(f"// - [{severity}] {code}: {message}")
    return lines


def render_spec_tsx(spec: dict[str, Any]) -> str:
    """Render a deterministic self-contained tscircuit TSX component."""
    project = spec.get("project") if isinstance(spec.get("project"), dict) else {}
    project_id = _one_line(project.get("id") or "")
    project_name = _one_line(project.get("name") or "")
    title = _title_for(spec)
    corner_radius = spec.get("corner_radius_mm", 0)
    radius_attr = ""
    if (
        isinstance(corner_radius, (int, float))
        and not isinstance(corner_radius, bool)
        and float(corner_radius) > 0
    ):
        radius_attr = f' borderRadius="{_format_number(corner_radius)}mm"'
    lines: list[str] = [
        f"// Generated by Kassiter for project {_one_line(project_name or 'Untitled')} ({project_id}).",
        f"// Template: {_one_line(spec.get('template', 'uno-r3-shield'))}. "
        f"Board: {_format_number(spec.get('width_mm', 0))} x "
        f"{_format_number(spec.get('height_mm', 0))} mm, "
        f"thickness {_format_number(spec.get('thickness_mm', 0))} mm.",
        *_warning_comments(spec),
        "export default () => (",
        f'  <board width="{_format_number(spec.get("width_mm", 0))}mm" '
        f'height="{_format_number(spec.get("height_mm", 0))}mm" '
        f'thickness="{_format_number(spec.get("thickness_mm", 0))}mm"'
        f"{radius_attr} "
        f"{_attr('title', title)} placementDrcChecksDisabled>",
    ]

    module = spec.get("module")
    if isinstance(module, dict) and spec.get("template") == "esp32-carrier":
        module_w = float(module.get("width_mm", 0))
        module_h = float(module.get("height_mm", 0))
        if int(module.get("rotation_deg", 0)) in (90, 270):
            module_w, module_h = module_h, module_w
        lines.append(
            "    <silkscreenrect "
            f'pcbX="{_format_number(module.get("x_mm", 0))}mm" '
            f'pcbY="{_format_number(module.get("y_mm", 0))}mm" '
            f'width="{_format_number(module_w)}mm" '
            f'height="{_format_number(module_h)}mm" strokeWidth="0.15mm" />'
        )

    for hole in spec.get("mounting_holes", []) or []:
        if not isinstance(hole, dict):
            continue
        lines.append(
            f"    <hole {_attr('name', hole.get('id', 'H'))} "
            f'pcbX="{_format_number(hole.get("x_mm", 0))}mm" '
            f'pcbY="{_format_number(hole.get("y_mm", 0))}mm" '
            f'diameter="{_format_number(hole.get("diameter_mm", 3.2))}mm" />'
        )

    for header in spec.get("headers", []) or []:
        if not isinstance(header, dict):
            continue
        labels = [
            str(pin.get("name", ""))
            for pin in header.get("pins", []) or []
            if isinstance(pin, dict)
        ]
        labels_json = json.dumps(labels, ensure_ascii=False)
        rotation = header.get("rotation_deg", 0)
        rotation_attr = ""
        if isinstance(rotation, (int, float)) and float(rotation) != 0:
            rotation_attr = f" pcbRotation={{{_format_number(rotation)}}}"
        gender_attr = ' gender="female"' if header.get("gender") == "female" else ""
        lines.append(
            f"    <pinheader {_attr('name', header.get('name', 'J'))} "
            f"pinCount={{{len(labels)}}}{gender_attr} "
            f'pitch="{_format_number(header.get("pitch_mm", 2.54))}mm" '
            f"pinLabels={{{labels_json}}}"
            f"{'' if rotation_attr else ' showSilkscreenPinLabels'}"
            f'{rotation_attr} pcbX="{_format_number(header.get("x_mm", 0))}mm" '
            f'pcbY="{_format_number(header.get("y_mm", 0))}mm" />'
        )
        if not rotation_attr:
            continue
        # tscircuit turns the labels of a rotated header upside down, so these
        # are placed one by one. Module rows print their labels on the outside
        # of the module outline; other rotated headers keep the label below.
        if header.get("role") == "module":
            local_offset = (0.0, 1.6) if header.get("side") == "top" else (0.0, -1.6)
            module_rotation = (int(rotation) - 180) % 360
            offset_x, offset_y = rotate_point(
                local_offset[0], local_offset[1], module_rotation
            )
        else:
            offset_x, offset_y = 0.0, -1.6
        for pin in header.get("pins", []) or []:
            if isinstance(pin, dict):
                lines.append(
                    f"    <silkscreentext {_attr('text', pin.get('name', ''))} "
                    f'pcbX="{_format_number(float(pin.get("x_mm", 0)) + offset_x)}mm" '
                    f'pcbY="{_format_number(float(pin.get("y_mm", 0)) + offset_y)}mm" '
                    'fontSize="0.6mm" />'
                )

    for part in spec.get("parts", []) or []:
        if not isinstance(part, dict):
            continue
        kind = part.get("kind")
        name_attr = _attr("name", part.get("name", ""))
        footprint_attr = _attr("footprint", part.get("footprint", ""))
        rotation = part.get("rotation_deg", 0)
        rotation_attr = ""
        if isinstance(rotation, (int, float)) and float(rotation) != 0:
            rotation_attr = f" pcbRotation={{{_format_number(rotation)}}}"
        position = (
            f'pcbX="{_format_number(part.get("x_mm", 0))}mm" '
            f'pcbY="{_format_number(part.get("y_mm", 0))}mm"'
            f"{rotation_attr}"
        )
        if kind == "resistor":
            value = part.get("value", 0)
            resistance = (
                f"{{{_format_number(value)}}}"
                if isinstance(value, (int, float)) and not isinstance(value, bool)
                else f"{{{_js_string(value)}}}"
            )
            lines.append(
                f"    <resistor {name_attr} resistance={resistance} "
                f"{footprint_attr} {position} />"
            )
        elif kind == "led":
            color = part.get("color") or part.get("value") or "red"
            lines.append(
                f"    <led {name_attr} {_attr('color', color)} "
                f"cadModel={{null}} {footprint_attr} {position} />"
            )
        elif kind == "button":
            lines.append(
                f"    <pushbutton {name_attr} "
                f"{footprint_attr} {position} />"
            )
        elif kind == "diode":
            lines.append(
                f"    <diode {name_attr} {footprint_attr} {position} />"
            )
        elif kind == "capacitor":
            labels = _pin_labels_attr({"pin1": "a", "pin2": "b"})
            lines.append(
                f"    <chip {name_attr} {labels} "
                f"{footprint_attr} {position} />"
            )
        elif kind == "electrolytic":
            labels = _pin_labels_attr({"pin1": "plus", "pin2": "minus"})
            lines.append(
                f"    <chip {name_attr} {labels} "
                f"{footprint_attr} {position} />"
            )
        elif kind == "buzzer":
            labels = _pin_labels_attr({"pin1": "plus", "pin2": "minus"})
            lines.append(
                f"    <chip {name_attr} {labels} "
                f"{footprint_attr} {position} />"
            )
        else:
            lines.append(
                f"    // Unsupported part {_one_line(part.get('ref') or part.get('id'))} "
                f"kind {_one_line(kind)} was not emitted."
            )

    for net in spec.get("nets", []) or []:
        if not isinstance(net, dict):
            continue
        nodes = [node for node in net.get("nodes", []) or [] if isinstance(node, dict)]
        if len(nodes) < 2:
            continue
        net_id = _one_line(net.get("id", "net"))
        for index in range(len(nodes) - 1):
            from_selector = _node_selector(nodes[index])
            to_selector = _node_selector(nodes[index + 1])
            if from_selector == to_selector:
                continue
            trace_name = f"{net_id}_{index + 1}"
            lines.append(
                f"    <trace {_attr('name', trace_name)} "
                f"{_attr('from', from_selector)} "
                f"{_attr('to', to_selector)} />"
            )

    for part in spec.get("parts", []) or []:
        if not isinstance(part, dict):
            continue
        label_y = float(part.get("y_mm", 0)) - 3.2
        lines.append(
            f"    <silkscreentext {_attr('text', part.get('ref', ''))} "
            f'pcbX="{_format_number(part.get("x_mm", 0))}mm" '
            f'pcbY="{_format_number(label_y)}mm" fontSize="1mm" />'
        )

    for connector in spec.get("connectors", []) or []:
        if not isinstance(connector, dict):
            continue
        label = connector.get("silkscreen_label")
        if not label:
            continue
        x_mm = float(connector.get("x_mm", 0)) + 4.0
        y_mm = float(connector.get("y_mm", 0))
        lines.append(
            f"    <silkscreentext {_attr('text', label)} "
            f'pcbX="{_format_number(x_mm)}mm" '
            f'pcbY="{_format_number(y_mm)}mm" fontSize="0.9mm" />'
        )

    if spec.get("template") == "esp32-carrier":
        title_y = -float(spec.get("height_mm", 0)) / 2.0 + 2.2
        lines.append(
            f"    <silkscreentext {_attr('text', title)} "
            f'pcbX="0mm" pcbY="{_format_number(title_y)}mm" fontSize="1.2mm" />'
        )
    else:
        lines.append(
            f"    <silkscreentext {_attr('text', title)} "
            'pcbX="0mm" pcbY="-18.5mm" fontSize="1.4mm" />'
        )
    lines.append("  </board>")
    lines.append(")")
    return "\n".join(lines) + "\n"


def generate_tsx(project: dict[str, Any]) -> str:
    """Build the project board spec and render its tscircuit TSX."""
    return render_spec_tsx(build_board_spec(project))


def _configured_timeout() -> float:
    raw = os.environ.get(TSCI_TIMEOUT_ENV, "").strip()
    if raw:
        try:
            value = float(raw)
        except ValueError:
            value = 0.0
        if math.isfinite(value) and value > 0:
            return min(value, MAX_EXPORT_TIMEOUT_S)
    return DEFAULT_EXPORT_TIMEOUT_S


def _tool_env(temp_root: Path) -> dict[str, str]:
    env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": str(temp_root),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "TMPDIR": str(temp_root),
        "TEMP": str(temp_root),
        "TMP": str(temp_root),
    }
    user = os.environ.get("USER")
    if user:
        env["USER"] = user
    return env


def _bound(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n[output truncated]"


def _read_bounded(path: Path, limit: int) -> str:
    if not path.is_file():
        return ""
    try:
        raw = path.read_bytes()
    except OSError:
        return ""
    text = raw[: limit * 4].decode("utf-8", errors="replace")
    return _bound(text.strip(), limit)


def _strip_temp(text: str, temp_root: Path) -> str:
    return text.replace(str(temp_root) + os.sep, "").replace(str(temp_root), "")


def export_pcb_with_tsci(
    project: dict[str, Any],
    export_format: str,
    *,
    cli_path: str | os.PathLike[str] | None = None,
    timeout_s: float | None = None,
    temp_parent: str | os.PathLike[str] | None = None,
) -> bytes:
    """Run tsci export for one whitelisted format in an isolated temp dir."""
    spec = EXPORT_FORMATS.get(export_format)
    if spec is None:
        raise ValueError(f"Unknown PCB export format: {export_format!r}.")
    tsx = generate_tsx(project)
    cli = resolve_tsci(cli_path)
    if timeout_s is None:
        timeout_s = _configured_timeout()
    parent = str(temp_parent) if temp_parent is not None else None
    with tempfile.TemporaryDirectory(prefix="kassiter-pcb-", dir=parent) as tmp:
        temp_root = Path(tmp).resolve()
        input_path = temp_root / "shield.tsx"
        input_path.write_text(tsx, encoding="utf-8")
        output_path = temp_root / f"output{spec['extension']}"
        stdout_path = temp_root / "stdout.txt"
        stderr_path = temp_root / "stderr.txt"
        env = _tool_env(temp_root)
        args = [
            str(cli),
            "export",
            str(input_path),
            "-f",
            spec["tsci_format"],
            "-o",
            str(output_path),
            "--disable-parts-engine",
        ]
        try:
            with stdout_path.open("wb") as stdout_file, stderr_path.open(
                "wb"
            ) as stderr_file:
                try:
                    proc = subprocess.Popen(
                        args,
                        cwd=str(temp_root),
                        env=env,
                        stdin=subprocess.DEVNULL,
                        stdout=stdout_file,
                        stderr=stderr_file,
                        shell=False,
                        close_fds=True,
                    )
                except OSError as exc:
                    raise PcbToolchainUnavailable(
                        f"Could not run tsci: {exc}"
                    ) from exc
                try:
                    returncode = proc.wait(timeout=timeout_s)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    try:
                        proc.wait(timeout=5.0)
                    except subprocess.TimeoutExpired:
                        pass
                    raise PcbExportTimeout(
                        f"tsci export timed out after {timeout_s:g} seconds."
                    ) from None
        except OSError as exc:
            raise PcbToolchainUnavailable(f"Could not run tsci: {exc}") from exc

        stdout = _bound(
            _strip_temp(_read_bounded(stdout_path, MAX_STDOUT_CHARS), temp_root),
            MAX_STDOUT_CHARS,
        )
        stderr = _bound(
            _strip_temp(_read_bounded(stderr_path, MAX_OUTPUT_CHARS), temp_root),
            MAX_OUTPUT_CHARS,
        )
        if returncode != 0:
            detail = stderr or stdout or f"tsci exited with status {returncode}."
            raise PcbExportFailed("tsci export failed.", detail)
        if output_path.is_symlink() or not output_path.is_file():
            detail = stderr or stdout or "tsci finished without writing an output file."
            raise PcbExportFailed("tsci export produced no output.", detail)
        size = output_path.stat().st_size
        if size <= 0:
            detail = stderr or stdout or "tsci wrote an empty output file."
            raise PcbExportFailed("tsci export produced empty output.", detail)
        if size > MAX_EXPORT_BYTES:
            raise PcbExportFailed(
                f"tsci export output is too large ({size} bytes).",
                f"Output exceeds {MAX_EXPORT_BYTES} bytes.",
            )
        try:
            data = output_path.read_bytes()
        except OSError as exc:
            raise PcbExportFailed(
                "Could not read the tsci export output.", str(exc)
            ) from exc
        if not data:
            raise PcbExportFailed(
                "tsci export produced empty output.", "Output file was empty."
            )
        return data
