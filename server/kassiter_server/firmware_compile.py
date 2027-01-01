"""Compile a Kassiter sketch with a local arduino-cli toolchain."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from .boards import (
    ARDUINO_NANO,
    ARDUINO_UNO_R3,
    ESP32_S3_N16R8,
    LILYGO_T_DISPLAY_S3_AMOLED,
    XIAO_ESP32S3,
    ESP32_DEVKITC_V4,
    ESP32_DEVKIT_V1,
    RASPBERRY_PI_PICO,
    BoardNotSupported,
    project_board,
)
from .store import MAX_FIRMWARE_PATH, ProjectValidationError, _validate_firmware

FQBN = "arduino:avr:uno"
S3_FQBN = (
    "esp32:esp32:esp32s3:CDCOnBoot=cdc,FlashMode=qio,FlashSize=16M,"
    "PartitionScheme=app3M_fat9M_16MB,PSRAM=opi"
)
ARDUINO_CLI_ENV = "KASSITER_ARDUINO_CLI"
COMPILE_TIMEOUT_S = 60.0
TOOLCHAIN_TIMEOUT_S = 15.0
MAX_SOURCE_FILE_BYTES = 64 * 1024
MAX_SOURCE_TOTAL_BYTES = 256 * 1024
MAX_HEX_BYTES = 512 * 1024
MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_ARTIFACT_FILES = 40
MAX_ARTIFACT_TOTAL_BYTES = 16 * 1024 * 1024
BUILD_FILE_NAME = "build.json"
MAX_OUTPUT_CHARS = 16_000
MAX_DIAGNOSTIC_CHARS = 4_000
MAX_DIAGNOSTIC_LINES = 20
MAX_WARNINGS = 20
MAX_WARNING_CHARS = 500

ALLOWED_EXTENSIONS = (".ino", ".h", ".hpp", ".c", ".cpp", ".S")
_SKETCH_STEM = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
_SAFE_SEGMENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}")
_SKETCH_USES = re.compile(r"Sketch uses (\d+) bytes")
_VERSION = re.compile(r"Version:\s*(\S+)")
_WARNING_LINE = re.compile(r"\bwarning:", re.IGNORECASE)
_DIAGNOSTIC_LINE = re.compile(
    r"(?i)(\berror:|fatal error|undefined reference|collect2:|compilation terminated|"
    r"error during build|compilation error|no such file|exit status)"
)


class FirmwareValidationError(Exception):
    """The saved firmware is not a valid sketch for compilation."""


class ToolchainUnavailable(Exception):
    """arduino-cli or the board core cannot be used."""


@dataclass(frozen=True)
class BoardTarget:
    """How one board compiles: core, FQBN, output files and limits.

    ``outputs`` lists the suffixes of the files kept for upload, after
    ``<sketch>.ino``. The first one is the main image.
    """

    board_id: str
    core: str
    fqbn: str
    outputs: tuple[str, ...]
    text: bool
    max_bytes: int
    timeout_s: float

    @property
    def extension(self) -> str:
        return self.outputs[0]


BOARD_TARGETS: dict[str, BoardTarget] = {
    ARDUINO_UNO_R3["id"]: BoardTarget(
        ARDUINO_UNO_R3["id"],
        "arduino:avr",
        FQBN,
        (".hex",),
        True,
        MAX_HEX_BYTES,
        COMPILE_TIMEOUT_S,
    ),
    ESP32_DEVKITC_V4["id"]: BoardTarget(
        ESP32_DEVKITC_V4["id"],
        "esp32:esp32",
        "esp32:esp32:esp32",
        (".bin", ".bootloader.bin", ".partitions.bin"),
        False,
        MAX_IMAGE_BYTES,
        240.0,
    ),
    RASPBERRY_PI_PICO["id"]: BoardTarget(
        RASPBERRY_PI_PICO["id"],
        "rp2040:rp2040",
        "rp2040:rp2040:rpipico",
        (".uf2",),
        False,
        MAX_IMAGE_BYTES,
        240.0,
    ),
    ESP32_DEVKIT_V1["id"]: BoardTarget(
        ESP32_DEVKIT_V1["id"],
        "esp32:esp32",
        "esp32:esp32:esp32doit-devkit-v1",
        (".bin", ".bootloader.bin", ".partitions.bin"),
        False,
        MAX_IMAGE_BYTES,
        240.0,
    ),
    ARDUINO_NANO["id"]: BoardTarget(
        ARDUINO_NANO["id"],
        "arduino:avr",
        "arduino:avr:nano",
        (".hex",),
        True,
        MAX_HEX_BYTES,
        COMPILE_TIMEOUT_S,
    ),
    XIAO_ESP32S3["id"]: BoardTarget(
        XIAO_ESP32S3["id"],
        "esp32:esp32",
        "esp32:esp32:XIAO_ESP32S3",
        (".bin", ".bootloader.bin", ".partitions.bin"),
        False,
        MAX_IMAGE_BYTES,
        240.0,
    ),
    LILYGO_T_DISPLAY_S3_AMOLED["id"]: BoardTarget(
        LILYGO_T_DISPLAY_S3_AMOLED["id"],
        "esp32:esp32",
        S3_FQBN,
        (".bin", ".bootloader.bin", ".partitions.bin"),
        False,
        MAX_IMAGE_BYTES,
        240.0,
    ),
    ESP32_S3_N16R8["id"]: BoardTarget(
        ESP32_S3_N16R8["id"],
        "esp32:esp32",
        S3_FQBN,
        (".bin", ".bootloader.bin", ".partitions.bin"),
        False,
        MAX_IMAGE_BYTES,
        240.0,
    ),
}
DEFAULT_TARGET = BOARD_TARGETS[ARDUINO_UNO_R3["id"]]

_artifact_lock = threading.Lock()


def board_target(source: Any, fqbn: str | None = None) -> BoardTarget:
    """Return the compile target of a project's board (the Uno when none)."""
    board = project_board(source) if isinstance(source, dict) else None
    if board is None:
        target = DEFAULT_TARGET
    else:
        target = BOARD_TARGETS.get(board["id"])
        if target is None:
            raise BoardNotSupported(
                f"Compile does not support the {board['name']} yet."
            )
    if fqbn and fqbn != target.fqbn:
        target = replace(target, fqbn=fqbn)
    return target


def firmware_digest(firmware: Any) -> str:
    """Stable hash of a firmware sketch, to detect edits after a compile."""
    payload = json.dumps(firmware, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class CompileFailed(Exception):
    """arduino-cli rejected the sketch or produced no usable output."""

    def __init__(self, message: str, diagnostics: str, output: str) -> None:
        super().__init__(message)
        self.diagnostics = diagnostics
        self.output = output


class CompileTimeout(Exception):
    """Compilation exceeded the fixed time limit."""


def _is_executable_file(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def resolve_arduino_cli(explicit: str | os.PathLike[str] | None = None) -> Path:
    if explicit:
        path = Path(explicit).expanduser()
        if _is_executable_file(path):
            return path
        raise ToolchainUnavailable(f"arduino-cli was not found at {path}.")
    configured = os.environ.get(ARDUINO_CLI_ENV, "").strip()
    if configured:
        path = Path(configured).expanduser()
        if _is_executable_file(path):
            return path
        raise ToolchainUnavailable(
            f"{ARDUINO_CLI_ENV} points to a missing arduino-cli: {path}."
        )
    found = shutil.which("arduino-cli")
    if found:
        return Path(found)
    fallback = Path.home() / ".local" / "bin" / "arduino-cli"
    if _is_executable_file(fallback):
        return fallback
    raise ToolchainUnavailable(
        "arduino-cli is not installed. Install arduino-cli and the arduino:avr core on the server."
    )


def _extract_firmware(data: Any) -> Any:
    if not isinstance(data, dict):
        raise FirmwareValidationError("Firmware must be an object.")
    if "files" in data or "entry" in data:
        return data
    if "firmware" not in data or data["firmware"] is None:
        raise FirmwareValidationError("Project has no firmware sketch to compile.")
    return data["firmware"]


def _validate_safe_path(path: str) -> None:
    if "\\" in path or "\x00" in path:
        raise FirmwareValidationError(f"Firmware file path is not allowed: {path!r}.")
    if len(path) > MAX_FIRMWARE_PATH:
        raise FirmwareValidationError(
            f"Firmware path must be at most {MAX_FIRMWARE_PATH} characters."
        )
    if path.startswith("/") or path.endswith("/") or "//" in path:
        raise FirmwareValidationError(f"Firmware file path must be relative: {path!r}.")
    parts = path.split("/")
    for part in parts:
        if not _SAFE_SEGMENT.fullmatch(part):
            raise FirmwareValidationError(
                f"Firmware file path is not allowed: {path!r}."
            )
    name = parts[-1]
    if Path(name).suffix not in ALLOWED_EXTENSIONS or not Path(name).stem:
        allowed = ", ".join(ALLOWED_EXTENSIONS)
        raise FirmwareValidationError(
            f"Firmware file {path!r} must use one of these extensions: {allowed}."
        )


def _entry_stem(entry: str) -> str:
    if "/" in entry or "\\" in entry or not entry.endswith(".ino"):
        raise FirmwareValidationError(
            "Firmware entry must be a .ino file in the sketch root."
        )
    stem = entry[: -len(".ino")]
    if not _SKETCH_STEM.fullmatch(stem):
        raise FirmwareValidationError(
            "Firmware entry name must be a safe identifier: a letter or underscore "
            "followed by letters, digits or underscores."
        )
    return stem


def _prepare_sources(firmware: Any) -> tuple[str, list[tuple[str, bytes]]]:
    try:
        _validate_firmware(firmware)
    except ProjectValidationError as exc:
        raise FirmwareValidationError(str(exc)) from exc
    entry = firmware["entry"]
    _validate_safe_path(entry)
    stem = _entry_stem(entry)
    seen: set[str] = set()
    total = 0
    sources: list[tuple[str, bytes]] = []
    for item in firmware["files"]:
        path = item["path"]
        _validate_safe_path(path)
        folded = path.casefold()
        if folded in seen:
            raise FirmwareValidationError(
                f"Firmware file path is duplicated: {path!r}."
            )
        seen.add(folded)
        try:
            raw = item["content"].encode("utf-8")
        except UnicodeEncodeError as exc:
            raise FirmwareValidationError(
                f"Firmware file {path!r} is not valid UTF-8 text."
            ) from exc
        if b"\x00" in raw:
            raise FirmwareValidationError(
                f"Firmware file {path!r} contains a NUL byte."
            )
        if len(raw) > MAX_SOURCE_FILE_BYTES:
            raise FirmwareValidationError(
                f"Firmware file {path!r} is {len(raw)} bytes; "
                f"the compile limit is {MAX_SOURCE_FILE_BYTES} bytes."
            )
        total += len(raw)
        if total > MAX_SOURCE_TOTAL_BYTES:
            raise FirmwareValidationError(
                f"Firmware sources total more than {MAX_SOURCE_TOTAL_BYTES} bytes."
            )
        sources.append((path, raw))
    return stem, sources


def _write_sources(sketch_dir: Path, sources: list[tuple[str, bytes]]) -> None:
    root = sketch_dir.resolve()
    for rel_path, raw in sources:
        dest = (root / rel_path).resolve()
        if not dest.is_relative_to(root) or dest == root:
            raise FirmwareValidationError(
                f"Firmware file path escapes the sketch folder: {rel_path!r}."
            )
        parent = root
        for part in Path(rel_path).parts[:-1]:
            parent = parent / part
            if parent.is_symlink():
                raise FirmwareValidationError(
                    f"Firmware path uses a symlink: {rel_path!r}."
                )
            parent.mkdir(exist_ok=True)
            if (
                parent.is_symlink()
                or not parent.is_dir()
                or not parent.resolve().is_relative_to(root)
            ):
                raise FirmwareValidationError(
                    f"Firmware path is not a safe folder: {rel_path!r}."
                )
        target = parent / Path(rel_path).name
        if target.exists() or target.is_symlink():
            raise FirmwareValidationError(
                f"Firmware file collides with another file: {rel_path!r}."
            )
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(target, flags, 0o644)
        with os.fdopen(fd, "wb") as handle:
            handle.write(raw)


def _tool_env(temp_root: Path) -> dict[str, str]:
    env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": str(Path.home()),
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


def _run_cli(
    cli: Path,
    args: list[str],
    env: Mapping[str, str],
    timeout_s: float,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(cli), *args],
        cwd=env["TMPDIR"],
        env=dict(env),
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout_s,
        shell=False,
        check=False,
    )


def _probe_toolchain(cli: Path, env: Mapping[str, str], target: BoardTarget) -> str:
    try:
        version_proc = _run_cli(cli, ["version"], env, TOOLCHAIN_TIMEOUT_S)
    except subprocess.TimeoutExpired as exc:
        raise ToolchainUnavailable("arduino-cli did not respond.") from exc
    except OSError as exc:
        raise ToolchainUnavailable(f"Could not run arduino-cli: {exc}") from exc
    if version_proc.returncode != 0:
        raise ToolchainUnavailable("arduino-cli version check failed.")
    try:
        core_proc = _run_cli(cli, ["core", "list"], env, TOOLCHAIN_TIMEOUT_S)
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise ToolchainUnavailable("arduino-cli core check failed.") from exc
    if core_proc.returncode != 0 or not re.search(
        rf"(?m)^{re.escape(target.core)}\s", core_proc.stdout
    ):
        raise ToolchainUnavailable(
            f"The {target.core} core is not installed. "
            f"Run: arduino-cli core install {target.core}"
        )
    version = "arduino-cli"
    match = _VERSION.search(version_proc.stdout + version_proc.stderr)
    if match:
        version = f"arduino-cli {match.group(1)}"
    return version


def _strip_temp(text: str, sketch_dir: Path, temp_root: Path) -> str:
    for prefix in (str(sketch_dir) + os.sep, str(temp_root) + os.sep):
        text = text.replace(prefix, "")
    return text


def _combined_output(stdout: str, stderr: str) -> str:
    parts = []
    if stderr.strip():
        parts.append(stderr.strip())
    if stdout.strip():
        parts.append(stdout.strip())
    return "\n".join(parts)


def _bound(text: str, limit: int, marker: str) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + marker


def _diagnostics(output: str) -> str:
    lines = [line.rstrip() for line in output.splitlines()]
    matched = [line for line in lines if _DIAGNOSTIC_LINE.search(line)]
    if not matched:
        matched = [line for line in lines if line.strip()][-12:]
    if not matched:
        return "Compiler exited with an error without output."
    text = "\n".join(matched[:MAX_DIAGNOSTIC_LINES])
    return _bound(text, MAX_DIAGNOSTIC_CHARS, "\n[diagnostics truncated]")


def _warnings(output: str) -> list[str]:
    warnings: list[str] = []
    for line in output.splitlines():
        stripped = line.strip()
        if _WARNING_LINE.search(stripped):
            warnings.append(stripped[:MAX_WARNING_CHARS])
            if len(warnings) >= MAX_WARNINGS:
                break
    return warnings


def _hex_data_bytes(hex_text: str) -> int:
    total = 0
    for line in hex_text.splitlines():
        line = line.strip()
        if not line.startswith(":") or len(line) < 11:
            continue
        try:
            length = int(line[1:3], 16)
            record_type = int(line[7:9], 16)
        except ValueError:
            continue
        if record_type == 0:
            total += length
    return total


def _save_artifacts(
    artifact_dir: Path,
    out_dir: Path,
    names: list[str],
    metadata: dict[str, Any],
) -> None:
    """Copy the files an upload needs into the project's build folder."""
    files = [out_dir / name for name in names]
    total = sum(entry.stat().st_size for entry in files)
    if not files or len(files) > MAX_ARTIFACT_FILES or total > MAX_ARTIFACT_TOTAL_BYTES:
        raise CompileFailed(
            "Compilation output is too large to keep for upload.",
            "Compilation output is too large to keep for upload.",
            "",
        )
    parent = artifact_dir.parent
    parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".build-", dir=parent))
    try:
        for entry in files:
            shutil.copyfile(entry, staging / entry.name)
        (staging / BUILD_FILE_NAME).write_text(
            json.dumps({**metadata, "files": names}, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        retired: Path | None = None
        with _artifact_lock:
            if artifact_dir.is_symlink() or artifact_dir.is_file():
                artifact_dir.unlink()
            elif artifact_dir.exists():
                retired = artifact_dir.with_name(f".old-{os.getpid()}-{id(staging)}")
                os.replace(artifact_dir, retired)
            os.replace(staging, artifact_dir)
        if retired is not None:
            shutil.rmtree(retired, ignore_errors=True)
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def compile_firmware(
    source: Any,
    *,
    cli_path: str | os.PathLike[str] | None = None,
    timeout_s: float | None = None,
    fqbn: str | None = None,
    temp_parent: str | os.PathLike[str] | None = None,
    artifact_dir: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Compile a project or firmware dict for its board and return the report."""
    target = board_target(source, fqbn)
    firmware = _extract_firmware(source)
    stem, sources = _prepare_sources(firmware)
    cli = resolve_arduino_cli(cli_path)
    limit_s = timeout_s if timeout_s is not None else target.timeout_s
    parent = str(temp_parent) if temp_parent is not None else None
    with tempfile.TemporaryDirectory(prefix="kassiter-compile-", dir=parent) as tmp:
        temp_root = Path(tmp).resolve()
        sketch_dir = temp_root / stem
        sketch_dir.mkdir()
        out_dir = temp_root / "out"
        out_dir.mkdir()
        build_dir = temp_root / "build"
        build_dir.mkdir()
        _write_sources(sketch_dir, sources)
        env = _tool_env(temp_root)
        compiler = _probe_toolchain(cli, env, target)
        try:
            proc = _run_cli(
                cli,
                [
                    "compile",
                    "--fqbn",
                    target.fqbn,
                    "--warnings",
                    "default",
                    "--no-color",
                    "--output-dir",
                    str(out_dir),
                    "--build-path",
                    str(build_dir),
                    str(sketch_dir),
                ],
                env,
                limit_s,
            )
        except subprocess.TimeoutExpired as exc:
            raise CompileTimeout(
                f"Compilation timed out after {limit_s:g} seconds."
            ) from exc
        except OSError as exc:
            raise ToolchainUnavailable(f"Could not run arduino-cli: {exc}") from exc
        output = _strip_temp(
            _combined_output(proc.stdout or "", proc.stderr or ""),
            sketch_dir,
            temp_root,
        )
        bounded_output = _bound(output, MAX_OUTPUT_CHARS, "\n[output truncated]")
        if proc.returncode != 0:
            raise CompileFailed(
                "Compilation failed.",
                _diagnostics(output),
                bounded_output,
            )
        out_name = f"{stem}.ino{target.extension}"
        artifact_path = out_dir / out_name
        if artifact_path.is_symlink() or not artifact_path.is_file():
            raise CompileFailed(
                f"Compilation finished but no {target.extension} output was produced.",
                f"No {target.extension} output was produced.",
                bounded_output,
            )
        size = artifact_path.stat().st_size
        if size > target.max_bytes:
            raise CompileFailed(
                f"Compiled output is too large ({size} bytes).",
                f"Compiled output is too large ({size} bytes).",
                bounded_output,
            )
        hex_text = ""
        if target.text:
            try:
                hex_text = artifact_path.read_text(encoding="ascii")
            except UnicodeDecodeError as exc:
                raise CompileFailed(
                    "Compiled output is not ASCII text.",
                    "Compiled output is not ASCII text.",
                    bounded_output,
                ) from exc
            if not hex_text.strip():
                raise CompileFailed(
                    "Compiled output is empty.",
                    "Compiled output is empty.",
                    bounded_output,
                )
        match = _SKETCH_USES.search(proc.stdout or "")
        if match:
            code_bytes = int(match.group(1))
        elif target.text:
            code_bytes = _hex_data_bytes(hex_text)
        else:
            code_bytes = size
        result: dict[str, Any] = {
            "ok": True,
            "board": target.board_id,
            "fqbn": target.fqbn,
            "format": target.extension.lstrip("."),
            "file": out_name,
            "size": size,
            "bytes": code_bytes,
            "compiler": compiler,
            "warnings": _warnings(output),
            "output": bounded_output,
        }
        if target.text:
            result["hex"] = hex_text
        if artifact_dir is not None:
            keep = [
                f"{stem}.ino{suffix}"
                for suffix in target.outputs
                if (out_dir / f"{stem}.ino{suffix}").is_file()
            ]
            metadata: dict[str, Any] = {
                "board": target.board_id,
                "fqbn": target.fqbn,
                "format": result["format"],
                "file": out_name,
                "size": size,
                "bytes": code_bytes,
                "sketch": stem,
                "firmware_sha256": firmware_digest(firmware),
                "compiled_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "compiler": compiler,
            }
            if isinstance(source, dict) and isinstance(source.get("revision"), int):
                metadata["revision"] = source["revision"]
            _save_artifacts(Path(artifact_dir), out_dir, keep, metadata)
        return result
