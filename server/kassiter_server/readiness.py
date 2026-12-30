"""Build readiness review for a Kassiter project.

The review is pure: it reads the saved project, runs the existing circuit,
mechanical and fabrication helpers, and optionally compiles the sketch in the
existing temporary build directory. It never mutates the project or writes
files into the project folder.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Callable

from . import fabrication, mechanical
from .boards import ARDUINO_UNO_R3, project_board
from .circuit import analyze_project
from .firmware_compile import (
    BOARD_TARGETS,
    CompileFailed,
    CompileTimeout,
    FirmwareValidationError,
    ToolchainUnavailable,
    compile_firmware,
)

MAX_DETAIL_CHARS = 2000
MAX_MESSAGE_CHARS = 600
MAX_ISSUE_LINES = 8

NOTES = [
    "Model checks cannot replace a live firmware simulation, a hardware probe or a test print."
]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", "Z"
    )


def _bound(text: str, limit: int = MAX_DETAIL_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n[truncated]"


def _check(
    check_id: str,
    severity: str,
    title: str,
    message: str,
    *,
    suggestion: str | None = None,
    detail: str | None = None,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": check_id,
        "severity": severity,
        "title": title,
        "message": _bound(message, MAX_MESSAGE_CHARS),
    }
    if suggestion:
        item["suggestion"] = suggestion
    if detail:
        item["detail"] = _bound(detail, MAX_DETAIL_CHARS)
    return item


def _fmt(value: Any, digits: int = 2) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "n/a"
    rounded = f"{float(value):.{digits}f}"
    if "." in rounded:
        rounded = rounded.rstrip("0").rstrip(".")
    return "0" if rounded == "-0" else rounded


def _count(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _counts_phrase(errors: int, warns: int) -> str:
    parts: list[str] = []
    if errors:
        parts.append(_count(errors, "error"))
    if warns:
        parts.append(_count(warns, "warning"))
    if not parts:
        return "No errors or warnings"
    return ", ".join(parts)


def _format_ma(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "0 mA"
    number = float(value)
    if abs(number) < 0.0005:
        return "0 mA"
    if abs(number) < 1:
        return f"{number * 1000:.1f} uA"
    if abs(number) < 100:
        return f"{number:.2f} mA"
    return f"{number:.1f} mA"


# ---------------------------------------------------------------------------
# Checks


def _check_circuit(project: dict[str, Any]) -> dict[str, Any]:
    analysis = analyze_project(project)
    warnings = [item for item in analysis.get("warnings", []) if isinstance(item, dict)]
    errors = [item for item in warnings if item.get("severity") == "error"]
    warns = [item for item in warnings if item.get("severity") == "warning"]
    status = analysis.get("status")
    powered = bool(analysis.get("powered"))

    readings: list[str] = []
    for led in analysis.get("leds", []):
        if not isinstance(led, dict):
            continue
        state = "lit" if led.get("on") else "off"
        readings.append(
            f"{led.get('name', 'LED')} {state} at {_format_ma(led.get('current_ma'))}"
        )
    for resistor in analysis.get("resistors", []):
        if not isinstance(resistor, dict):
            continue
        readings.append(
            f"{resistor.get('name', 'Resistor')} {_format_ma(resistor.get('current_ma'))}"
        )
    reading_text = (
        "Readings: " + "; ".join(readings) + "."
        if readings
        else "No LED or resistor readings."
    )

    detail_lines: list[str] = []
    for item in warnings:
        if item.get("severity") not in ("error", "warning"):
            continue
        label = item.get("title") or item.get("code") or item.get("severity")
        detail_lines.append(
            f"[{item.get('severity')}] {label}: {item.get('message', '')}"
        )
    detail = "\n".join(detail_lines) if detail_lines else None
    suffix = "."

    if status == "error" or errors:
        first = errors[0] if errors else warnings[0]
        message = (
            f"{_counts_phrase(len(errors), len(warns))}{suffix} "
            f"{reading_text} {first.get('message', '')}"
        )
        suggestion = next(
            (str(item.get("suggestion")) for item in errors if item.get("suggestion")),
            "Open Diagnostics and fix the circuit errors before building.",
        )
        return _check(
            "circuit",
            "error",
            "Circuit has errors",
            message,
            suggestion=suggestion,
            detail=detail,
        )
    if status == "warning" or warns:
        first = warns[0] if warns else warnings[0]
        message = (
            f"{_counts_phrase(0, len(warns))}{suffix} "
            f"{reading_text} {first.get('message', '')}"
        )
        suggestion = next(
            (str(item.get("suggestion")) for item in warns if item.get("suggestion")),
            "Open Diagnostics and review the circuit warnings before building.",
        )
        return _check(
            "circuit",
            "warn",
            "Circuit has warnings",
            message,
            suggestion=suggestion,
            detail=detail,
        )
    if not powered:
        return _check(
            "circuit",
            "warn",
            "Bench power is off",
            f"No errors or warnings. Bench power is off, so readings are zero. {reading_text}",
            suggestion="Turn bench power on and run the review again.",
        )
    return _check(
        "circuit",
        "ok",
        "Circuit checks passed",
        f"No errors or warnings. {reading_text}",
    )


def _check_firmware(
    project: dict[str, Any],
    compile_fn: Callable[[dict[str, Any]], Any],
    skip_compile: bool,
) -> dict[str, Any]:
    firmware = project.get("firmware")
    if not isinstance(firmware, dict):
        return _check(
            "firmware",
            "warn",
            "Sketch source missing",
            "The project has no firmware sketch files.",
            suggestion="Open Firmware and restore the Blink sketch, or add a sketch source before building.",
        )
    files = firmware.get("files")
    if not isinstance(files, list) or not files:
        return _check(
            "firmware",
            "warn",
            "Sketch source missing",
            "The project firmware has no sketch files.",
            suggestion="Open Firmware and restore the Blink sketch, or add a sketch source before building.",
        )
    paths = {
        item.get("path")
        for item in files
        if isinstance(item, dict) and isinstance(item.get("path"), str)
    }
    entry = firmware.get("entry")
    if entry != "main.ino" or "main.ino" not in paths:
        return _check(
            "firmware",
            "error",
            "Sketch entry missing",
            "The firmware entry must be main.ino and that file must exist in the sketch files.",
            suggestion="Set the sketch entry to main.ino and keep the main.ino file in Firmware.",
        )
    board = project_board(project)
    if board is not None and board["id"] not in BOARD_TARGETS:
        return _check(
            "firmware",
            "warn",
            "Sketch was not compiled",
            f"Kassiter cannot compile for the {board['name']} yet.",
            suggestion=f"Compile the sketch for the {board['name']} in the Arduino IDE before you build.",
        )
    if skip_compile:
        return _check(
            "firmware",
            "info",
            "Compile skipped",
            "Firmware compile was skipped for this review.",
            suggestion="Run the full build review to compile the sketch.",
        )
    try:
        result = compile_fn(project)
    except CompileFailed as exc:
        diagnostics = str(exc.diagnostics or str(exc))
        bounded = _bound(diagnostics, MAX_DETAIL_CHARS)
        first_line = bounded.splitlines()[0] if bounded else "Compilation failed."
        return _check(
            "firmware",
            "error",
            "Sketch does not compile",
            f"Compilation failed. {first_line}",
            suggestion="Fix the compiler errors in the sketch and run the review again.",
            detail=bounded,
        )
    except ToolchainUnavailable as exc:
        return _check(
            "firmware",
            "warn",
            "Toolchain unavailable",
            str(exc),
            suggestion="Install arduino-cli and the board core on the server, then run the review again.",
        )
    except CompileTimeout as exc:
        return _check(
            "firmware",
            "warn",
            "Compile timed out",
            str(exc),
            suggestion="Run the build review again. If it times out again, check server load and the toolchain.",
        )
    except FirmwareValidationError as exc:
        return _check(
            "firmware",
            "error",
            "Sketch source is not valid",
            str(exc),
            suggestion="Fix the firmware files in Firmware and run the review again.",
        )
    except Exception as exc:  # noqa: BLE001 - keep the review working on compiler faults
        detail = _bound(f"{type(exc).__name__}: {exc}", MAX_DETAIL_CHARS)
        return _check(
            "firmware",
            "error",
            "Compile check failed",
            f"Compilation could not run. {_bound(str(exc), 300)}",
            suggestion="Check the server toolchain and sketch files, then run the review again.",
            detail=detail,
        )

    if not isinstance(result, dict) or result.get("ok") is not True:
        message = "The compiler reported a failure."
        diagnostics = ""
        if isinstance(result, dict):
            raw = result.get("diagnostics") or result.get("message") or result.get("output")
            if isinstance(raw, str) and raw:
                diagnostics = _bound(raw, MAX_DETAIL_CHARS)
        return _check(
            "firmware",
            "error",
            "Sketch does not compile",
            message,
            suggestion="Fix the compiler errors in the sketch and run the review again.",
            detail=diagnostics or None,
        )
    raw_bytes = result.get("bytes")
    code_bytes = (
        raw_bytes
        if isinstance(raw_bytes, int) and not isinstance(raw_bytes, bool)
        else 0
    )
    compiler = result.get("compiler")
    if not isinstance(compiler, str) or not compiler.strip():
        compiler = "arduino-cli"
    warnings = result.get("warnings")
    warning_lines = (
        [str(item) for item in warnings if item] if isinstance(warnings, list) else []
    )
    detail = None
    if warning_lines:
        detail = _bound("\n".join(warning_lines[:MAX_ISSUE_LINES]), MAX_DETAIL_CHARS)
    return _check(
        "firmware",
        "ok",
        "Sketch compiles",
        f"Compiles: {code_bytes} bytes with {compiler}",
        detail=detail,
    )


def _check_bench(project: dict[str, Any]) -> dict[str, Any]:
    raw_parts = project.get("parts")
    raw_wires = project.get("wires")
    parts = len(raw_parts) if isinstance(raw_parts, list) else 0
    wires = len(raw_wires) if isinstance(raw_wires, list) else 0
    if parts == 0 and wires == 0:
        return _check(
            "bench",
            "warn",
            "No parts placed",
            "No parts or wires are placed on the bench.",
            suggestion="Place parts and wires on the breadboard before building.",
        )
    if parts == 0:
        return _check(
            "bench",
            "warn",
            "No parts placed",
            f"No parts are placed on the bench. {_count(wires, 'wire')} present without parts.",
            suggestion="Place parts and wires on the breadboard before building.",
        )
    if wires == 0:
        return _check(
            "bench",
            "warn",
            "No wires placed",
            f"{_count(parts, 'part')} placed on the bench, but no wires connect them.",
            suggestion="Wire the parts to the board before building.",
        )
    return _check(
        "bench",
        "info",
        "Bench has parts and wires",
        f"{_count(parts, 'part')} and {_count(wires, 'wire')} are placed.",
    )


def _stored_casing(project: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    record = project.get("mechanical")
    if not isinstance(record, dict):
        return None, None
    package = record.get("package")
    if not isinstance(package, dict):
        return record, None
    return record, package


def _review_detail(review: dict[str, Any]) -> str | None:
    lines: list[str] = []
    for item in review.get("checks", []):
        if not isinstance(item, dict):
            continue
        if item.get("severity") not in ("warn", "error"):
            continue
        line = f"[{item.get('severity')}] {item.get('title', 'Casing check')}: {item.get('message', '')}"
        if item.get("suggestion"):
            line += f" {item.get('suggestion')}"
        lines.append(line)
    return _bound("\n".join(lines), MAX_DETAIL_CHARS) if lines else None


def _case_not_supported(project: dict[str, Any], check_id: str) -> dict[str, Any] | None:
    board = project_board(project)
    if board is None or board["id"] == ARDUINO_UNO_R3["id"]:
        return None
    return _check(
        check_id,
        "info",
        "No case for this board yet",
        f"The case tool covers the Arduino Uno R3 only. This project uses the {board['name']}.",
    )


def _check_casing(project: dict[str, Any]) -> dict[str, Any]:
    unsupported = _case_not_supported(project, "casing")
    if unsupported is not None:
        return unsupported
    record, package_raw = _stored_casing(project)
    if record is None or package_raw is None:
        return _check(
            "casing",
            "warn",
            "No casing package imported",
            "Download the Replicator case in Mechanical, build and check it in Replicator, then import the casing package.",
            suggestion="In Mechanical, download the Replicator case, run Replicator check and printcheck, and import the returned casing package.",
        )
    try:
        package = mechanical.validate_casing_package(package_raw)
    except mechanical.CasingValidationError as exc:
        return _check(
            "casing",
            "error",
            "Casing package is invalid",
            str(exc),
            suggestion="Import a fresh casing package from Replicator.",
        )
    review = mechanical.review_casing(project, package)
    status = review.get("status")
    checks = [item for item in review.get("checks", []) if isinstance(item, dict)]
    errors = [item for item in checks if item.get("severity") == "error"]
    warns = [item for item in checks if item.get("severity") == "warn"]
    enclosure = package["enclosure"]
    outer = enclosure["outer"]
    standoffs = len(enclosure["standoffs"])
    openings = len(enclosure["openings"])
    dimensions = (
        f"Outer {_fmt(outer['width_mm'])} x {_fmt(outer['depth_mm'])} x "
        f"{_fmt(outer['height_mm'])} mm, {_count(standoffs, 'standoff')}."
    )
    detail = _review_detail(review)
    if status == "error":
        first = errors[0] if errors else {}
        message = (
            f"{_counts_phrase(len(errors), len(warns))}. "
            f"{first.get('title', 'Casing review failed')}: {first.get('message', '')}"
        )
        suggestion = (
            str(first.get("suggestion"))
            if first.get("suggestion")
            else "Fix the casing issues in Replicator and import an updated casing package."
        )
        return _check(
            "casing",
            "error",
            "Casing review has errors",
            message,
            suggestion=suggestion,
            detail=detail,
        )
    if status == "warn":
        first = warns[0] if warns else {}
        message = (
            f"{_counts_phrase(0, len(warns))}. "
            f"{first.get('title', 'Casing review has warnings')}: {first.get('message', '')} "
            f"{dimensions}"
        )
        suggestion = (
            str(first.get("suggestion"))
            if first.get("suggestion")
            else "Review the casing warnings and test print before relying on the fit."
        )
        return _check(
            "casing",
            "warn",
            "Casing review has warnings",
            message,
            suggestion=suggestion,
            detail=detail,
        )
    summary = review.get("summary", {})
    total = summary.get("total", len(checks))
    passed = summary.get("ok", len(checks))
    return _check(
        "casing",
        "ok",
        "Casing fits the board",
        f"{dimensions} {passed} of {total} fit checks passed.",
        detail=f"{_count(openings, 'opening')} checked against the board model.",
    )


def _print_wall_text(report: dict[str, Any]) -> str:
    wall = report.get("wall_min_mm")
    wall_text = (
        f"{_fmt(wall, 3)} mm"
        if isinstance(wall, (int, float)) and not isinstance(wall, bool)
        else "not reported"
    )
    return f"Minimum wall {wall_text}"


def _print_overhang_text(report: dict[str, Any]) -> str:
    overhang = report.get("overhang_mm2")
    overhang_text = (
        f"{_fmt(overhang, 1)} mm2"
        if isinstance(overhang, (int, float)) and not isinstance(overhang, bool)
        else "not reported"
    )
    feature = report.get("feature_mm")
    feature_text = (
        f"{_fmt(feature, 3)} mm"
        if isinstance(feature, (int, float)) and not isinstance(feature, bool)
        else "not reported"
    )
    return f"Overhang {overhang_text}, smallest feature {feature_text}"


def _check_print(project: dict[str, Any]) -> dict[str, Any]:
    unsupported = _case_not_supported(project, "print")
    if unsupported is not None:
        return unsupported
    _record, package = _stored_casing(project)
    report = package.get("print_report") if isinstance(package, dict) else None
    if not isinstance(report, dict):
        message = (
            "No casing package is stored, so there is no print report."
            if package is None
            else "The casing package has no print report."
        )
        return _check(
            "print",
            "warn",
            "Print report missing",
            message,
            suggestion="Run Replicator printcheck on the enclosure and import a casing package that includes the report.",
        )
    issues = [item for item in report.get("issues", []) if isinstance(item, dict)]
    blocking = [
        item for item in issues if item.get("severity") in ("error", "fix")
    ]
    warn_issues = [
        item for item in issues if item.get("severity") in ("warn", "warning")
    ]
    measurements = f"{_print_wall_text(report)}. {_print_overhang_text(report)}."
    detail_lines: list[str] = []
    for item in issues:
        kind = item.get("kind") or item.get("severity") or "print"
        detail_lines.append(
            f"[{item.get('severity', 'info')}] {kind}: {item.get('message', '')}"
        )
    detail = _bound("\n".join(detail_lines[:MAX_ISSUE_LINES]), MAX_DETAIL_CHARS) if detail_lines else None

    if report.get("ok") is not True or blocking:
        parts: list[str] = []
        if report.get("ok") is not True:
            parts.append("The print report is marked ok: false.")
        for issue in blocking:
            parts.append(str(issue.get("message") or issue.get("kind") or "Blocking print issue."))
        message = " ".join(parts) + f" {measurements}"
        return _check(
            "print",
            "error",
            "Print report has blocking issues",
            message,
            suggestion="Fix the blocking print issues in Replicator and import an updated casing package.",
            detail=detail,
        )

    warnings: list[str] = []
    wall = report.get("wall_min_mm")
    if (
        isinstance(wall, (int, float))
        and not isinstance(wall, bool)
        and float(wall) < mechanical.MIN_WALL_MM - 1e-9
    ):
        warnings.append(
            f"Minimum wall {_fmt(wall, 3)} mm is under {_fmt(mechanical.MIN_WALL_MM, 2)} mm."
        )
    feature = report.get("feature_mm")
    if (
        isinstance(feature, (int, float))
        and not isinstance(feature, bool)
        and float(feature) < mechanical.MIN_FEATURE_MM - 1e-9
    ):
        warnings.append(
            f"Smallest feature {_fmt(feature, 3)} mm is under {_fmt(mechanical.MIN_FEATURE_MM, 2)} mm."
        )
    for issue in warn_issues:
        text = str(issue.get("message") or issue.get("kind") or "Print warning.")
        if text not in warnings:
            warnings.append(text)
    for part in report.get("parts") or []:
        if not isinstance(part, dict):
            continue
        label = part.get("label") or part.get("id") or "Part"
        fraction = part.get("overhang_fraction")
        if (
            isinstance(fraction, (int, float))
            and not isinstance(fraction, bool)
            and float(fraction) >= mechanical.OVERHANG_FLAG_FRACTION - 1e-9
        ):
            warnings.append(
                f"{label} has {float(fraction) * 100:.0f} percent overhang needing support or reorientation."
            )
        for key in ("wall_p05_mm", "wall_min_mm"):
            value = part.get(key)
            if (
                isinstance(value, (int, float))
                and not isinstance(value, bool)
                and float(value) < mechanical.MIN_WALL_MM - 1e-9
            ):
                warnings.append(f"{label} {key} is {_fmt(value, 3)} mm.")
    if warnings:
        unique: list[str] = []
        for warning in warnings:
            if warning not in unique:
                unique.append(warning)
        message = " ".join(unique[:4]) + f" {measurements}"
        return _check(
            "print",
            "warn",
            "Print report has warnings",
            message,
            suggestion="Review the flagged printability limits and test print before relying on the fit.",
            detail=detail,
        )
    return _check(
        "print",
        "ok",
        "Print report passed",
        f"Print report passed. {measurements}",
    )


def _check_hardware(project: dict[str, Any]) -> dict[str, Any]:
    del project
    return _check(
        "hardware",
        "info",
        "Hardware probe is optional",
        "Live hardware readings are optional and are not recorded in the project.",
        suggestion="Use Hardware probe after assembly to compare measured voltages with the model.",
    )


def _check_exports(project: dict[str, Any]) -> dict[str, Any]:
    project_id = project.get("id")
    revision = project.get("revision")
    if (
        not isinstance(project_id, str)
        or not project_id.strip()
        or isinstance(revision, bool)
        or not isinstance(revision, int)
    ):
        return _check(
            "exports",
            "error",
            "Project is not saved",
            "A saved project id and revision are required before fabrication exports can be generated.",
            suggestion="Save the project, then run the build review again.",
        )
    try:
        netlist = fabrication.build_netlist(project)
        json.dumps(netlist, allow_nan=False)
        rows = fabrication.build_bom_rows(project)
        csv_text = fabrication.render_bom_csv(project)
        sheet = fabrication.render_build_sheet(project)
    except Exception as exc:  # noqa: BLE001 - surface any export failure as an error check
        return _check(
            "exports",
            "error",
            "Fabrication exports failed",
            f"Could not generate netlist, BOM and build sheet inputs. {_bound(str(exc), 300)}",
            suggestion="Check the project parts and wires, then run the review again.",
            detail=_bound(f"{type(exc).__name__}: {exc}", MAX_DETAIL_CHARS),
        )
    if not csv_text.strip() or not sheet.strip():
        return _check(
            "exports",
            "error",
            "Fabrication exports are empty",
            "The BOM or build sheet came back empty.",
            suggestion="Check the project parts and wires, then run the review again.",
        )
    components = len(netlist.get("components", [])) if isinstance(netlist, dict) else 0
    nets = len(netlist.get("nets", [])) if isinstance(netlist, dict) else 0
    return _check(
        "exports",
        "ok",
        "Fabrication inputs are valid",
        "Netlist, BOM and build sheet inputs are valid.",
        detail=f"{_count(components, 'component')}, {_count(nets, 'net')}, {_count(len(rows), 'BOM row')}.",
    )


# ---------------------------------------------------------------------------
# Public entry point


def assess_project(
    project: dict[str, Any],
    *,
    compile_fn: Callable[[dict[str, Any]], Any] = compile_firmware,
    check_replicator: Callable[[dict[str, Any]], Any] | None = None,
    skip_compile: bool = False,
) -> dict[str, Any]:
    """Return a build readiness report for a saved project without mutating it.

    ``check_replicator`` is accepted as an optional hook for callers that may
    add a live Replicator check. This pure review reads the stored casing
    package and does not run Replicator tools.
    """
    del check_replicator
    if not isinstance(project, dict):
        raise ValueError("Project must be an object.")
    checks = [
        _check_circuit(project),
        _check_firmware(project, compile_fn, skip_compile),
        _check_bench(project),
        _check_casing(project),
        _check_print(project),
        _check_hardware(project),
        _check_exports(project),
    ]
    counts = {"ok": 0, "warn": 0, "error": 0, "info": 0}
    for item in checks:
        counts[item["severity"]] += 1
    status = "error" if counts["error"] else "warn" if counts["warn"] else "ok"
    project_id = project.get("id") if isinstance(project.get("id"), str) else None
    project_name = project.get("name") if isinstance(project.get("name"), str) else None
    revision = project.get("revision")
    if isinstance(revision, bool) or not isinstance(revision, int):
        revision = None
    return {
        "project_id": project_id,
        "project_name": project_name,
        "revision": revision,
        "generated_at": _utc_now(),
        "status": status,
        "counts": counts,
        "checks": checks,
        "notes": list(NOTES),
    }
