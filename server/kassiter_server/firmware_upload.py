"""Upload a compiled Kassiter sketch to a board with arduino-cli."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .boards import project_board
from .firmware_compile import (
    BUILD_FILE_NAME,
    MAX_OUTPUT_CHARS,
    ToolchainUnavailable,
    _bound,
    _combined_output,
    _diagnostics,
    _extract_firmware,
    _prepare_sources,
    _run_cli,
    _strip_temp,
    _tool_env,
    board_target,
    firmware_digest,
    resolve_arduino_cli,
)
from .hardware import InvalidPortError, PortNotFoundError, validate_port

UPLOAD_TIMEOUT_S = 120.0


class BuildMissing(Exception):
    """The project has no compiled sketch to upload."""


class BuildStale(Exception):
    """The compiled sketch does not match the saved sketch or board."""


class UploadTimeout(Exception):
    """The upload exceeded the time limit."""


class UploadFailed(Exception):
    """arduino-cli rejected the upload."""

    def __init__(self, message: str, diagnostics: str, output: str) -> None:
        super().__init__(message)
        self.diagnostics = diagnostics
        self.output = output


def build_dir_for(store_data_dir: Any, project_id: str) -> Path:
    """Return the build folder that belongs to one project."""
    return Path(store_data_dir) / "builds" / project_id


def _read_build(artifact_dir: Path) -> dict[str, Any] | None:
    path = artifact_dir / BUILD_FILE_NAME
    if path.is_symlink() or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _checked_inputs(artifact_dir: Path, build: dict[str, Any]) -> list[str]:
    """The artifact file names, checked to sit inside the build folder."""
    files = build.get("files")
    if not isinstance(files, list) or not files:
        raise BuildMissing("The compiled sketch is incomplete. Compile it again.")
    names: list[str] = []
    for name in files:
        if (
            not isinstance(name, str)
            or not name
            or "/" in name
            or "\\" in name
            or name in (".", "..")
            or name == BUILD_FILE_NAME
        ):
            raise BuildMissing("The compiled sketch is not safe to upload. Compile it again.")
        path = artifact_dir / name
        try:
            info = path.lstat()
        except OSError as exc:
            raise BuildMissing(
                f"The compiled file {name} is missing. Compile the sketch again."
            ) from exc
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            raise BuildMissing(
                f"The compiled file {name} is not a regular file. Compile again."
            )
        names.append(name)
    return names


def upload_firmware(
    project: Any,
    port: Any,
    *,
    artifact_dir: str | os.PathLike[str],
    cli_path: str | os.PathLike[str] | None = None,
    timeout_s: float = UPLOAD_TIMEOUT_S,
) -> dict[str, Any]:
    """Upload the last compiled sketch of a project to a serial port."""
    if not isinstance(project, dict):
        raise BuildMissing("Project has no sketch to upload.")
    target = board_target(project)
    firmware = _extract_firmware(project)
    stem, _sources = _prepare_sources(firmware)
    valid_port = validate_port(port)
    directory = Path(artifact_dir)
    build = _read_build(directory)
    if build is None:
        raise BuildMissing("No compiled sketch yet. Compile the sketch before uploading.")
    board = project_board(project)
    if build.get("fqbn") != target.fqbn or build.get("sketch") != stem:
        raise BuildStale(
            "The compiled sketch is for a different board or sketch name. "
            "Compile the sketch again."
        )
    if board is not None and build.get("board") != board["id"]:
        raise BuildStale("The compiled sketch is for a different board. Compile it again.")
    if build.get("firmware_sha256") != firmware_digest(firmware):
        raise BuildStale(
            "The sketch changed since the last compile. Compile it again before uploading."
        )
    expected = _checked_inputs(directory, build)
    cli = resolve_arduino_cli(cli_path)
    with tempfile.TemporaryDirectory(prefix="kassiter-upload-") as tmp:
        temp_root = Path(tmp).resolve()
        env = _tool_env(temp_root)
        try:
            proc = _run_cli(
                cli,
                [
                    "upload",
                    "--fqbn",
                    target.fqbn,
                    "--port",
                    valid_port,
                    "--input-dir",
                    str(directory),
                    "--no-color",
                ],
                env,
                timeout_s,
            )
        except subprocess.TimeoutExpired as exc:
            raise UploadTimeout(
                f"Upload timed out after {timeout_s:g} seconds."
            ) from exc
        except OSError as exc:
            raise ToolchainUnavailable(f"Could not run arduino-cli: {exc}") from exc
        output = _strip_temp(
            _combined_output(proc.stdout or "", proc.stderr or ""), temp_root, temp_root
        )
        bounded = _bound(output, MAX_OUTPUT_CHARS, "\n[output truncated]")
        if proc.returncode != 0:
            raise UploadFailed("Upload failed.", _diagnostics(output), bounded)
    return {
        "ok": True,
        "port": valid_port,
        "board": target.board_id,
        "fqbn": target.fqbn,
        "file": build.get("file"),
        "files": expected,
        "bytes": build.get("bytes"),
        "output": bounded,
    }
