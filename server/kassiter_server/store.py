"""Persistent project store for Kassiter.

Projects live under ``data_dir/projects/<project_id>/`` with ``project.json``,
``assets/`` and ``chat.json``. Writes are atomic and guarded by a re-entrant
lock.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import secrets
import shutil
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import archive, breadboards, lessons, mechanical, modules, pcb_design
from .boards import BOARD_INSTANCES, BOARD_TEMPLATES

__all__ = [
    "MAX_ATTACHMENT_BYTES",
    "AttachmentTooLarge",
    "ProjectConflict",
    "ProjectNotFound",
    "ProjectStore",
    "ProjectValidationError",
    "UnsupportedMediaType",
]

MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024
MAX_CHAT_MESSAGES = 200
MAX_CHAT_CONTENT = 8000
MAX_LABEL_LENGTH = 200
MAX_COLOR_LENGTH = 32
MAX_PIN_RADIUS = 0.2
MAX_FIRMWARE_FILES = 64
MAX_FIRMWARE_PATH = 200
MAX_FIRMWARE_CONTENT = 200_000

DEFAULT_BLINK_SKETCH = """// Blink on Uno: toggle the built-in LED on D13 once per second.
const int LED_PIN = 13;

void setup() {
  pinMode(LED_PIN, OUTPUT);
}

void loop() {
  digitalWrite(LED_PIN, HIGH);
  delay(1000);
  digitalWrite(LED_PIN, LOW);
  delay(1000);
}
"""

# Same text as blinkSketch() in web/src/firmware.ts.
_BLINK_BY_BOARD = {
    "arduino-uno-r3": DEFAULT_BLINK_SKETCH,
    "arduino-nano": DEFAULT_BLINK_SKETCH.replace(
        "Blink on Uno: toggle the built-in LED on D13",
        "Blink on Nano: toggle the built-in LED on D13",
    ),
    "xiao-esp32s3": DEFAULT_BLINK_SKETCH.replace(
        "Blink on Uno: toggle the built-in LED on D13",
        "Blink on XIAO: toggle an LED wired to D0",
    ).replace("LED_PIN = 13", "LED_PIN = 0"),
    "lilygo-t-display-s3-amoled": DEFAULT_BLINK_SKETCH.replace(
        "Blink on Uno: toggle the built-in LED on D13",
        "Blink on T-Display: toggle an LED wired to GPIO1",
    ).replace("LED_PIN = 13", "LED_PIN = 1"),
    "esp32-s3-n16r8": DEFAULT_BLINK_SKETCH.replace(
        "Blink on Uno: toggle the built-in LED on D13",
        "Blink on ESP32-S3: toggle an LED wired to GPIO4",
    ).replace("LED_PIN = 13", "LED_PIN = 4"),
    "raspberry-pi-pico": DEFAULT_BLINK_SKETCH.replace(
        "Blink on Uno: toggle the built-in LED on D13",
        "Blink on Pico: toggle an LED wired to GP15",
    ).replace("LED_PIN = 13", "LED_PIN = 15"),
    "esp32-devkitc-v4": DEFAULT_BLINK_SKETCH.replace(
        "Blink on Uno: toggle the built-in LED on D13",
        "Blink on ESP32: toggle an LED wired to IO23",
    ).replace("LED_PIN = 13", "LED_PIN = 23"),
    "esp32-devkit-v1": DEFAULT_BLINK_SKETCH.replace(
        "Blink on Uno: toggle the built-in LED on D13",
        "Blink on ESP32 V1: toggle an LED wired to D23",
    ).replace("LED_PIN = 13", "LED_PIN = 23"),
}


def _default_firmware(board: str) -> dict[str, Any]:
    return {
        "entry": "main.ino",
        "files": [{"path": "main.ino", "content": _BLINK_BY_BOARD[board]}],
    }


_SAFE_PROJECT_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
_SAFE_ASSET_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")

DEFAULT_BOARD = "arduino-uno-r3"


def _board_entry(board: str) -> dict[str, Any]:
    return {
        "id": BOARD_INSTANCES[board],
        "template": board,
        "position": [-8.6, 0, 1.3],
        "rotation": [0, 0.28, 0],
    }


_TEMPLATES: dict[str, dict[str, Any]] = {
    "blink-uno": {
        "name": "Blink on Uno",
        "mode": "learn",
        "lesson": "blink-uno",
        "bench": {"power": False, "outputs": {"D13": "high"}},
    },
    "blank": {
        "name": "Lab bench",
        "mode": "lab",
        "lesson": None,
        "bench": {"power": False, "outputs": {}},
    },
}

# Extension -> (stored extension, mime type).
_MEDIA_BY_EXT: dict[str, tuple[str, str]] = {
    "png": ("png", "image/png"),
    "jpg": ("jpg", "image/jpeg"),
    "jpeg": ("jpg", "image/jpeg"),
    "webp": ("webp", "image/webp"),
    "gif": ("gif", "image/gif"),
}

_ANNOTATION_KINDS = frozenset({"box", "pin", "arrow", "text"})
_ANNOTATION_SOURCES = frozenset({"user", "agent"})
_ANNOTATION_CERTAINTIES = frozenset({"observed", "inferred", "unknown"})
_EPSILON = 1e-9


class ProjectNotFound(Exception):
    """Raised when a project, attachment or asset cannot be found."""


class ProjectConflict(Exception):
    """Raised when expected_revision does not match the stored revision."""

    def __init__(
        self,
        current: dict[str, Any],
        message: str = "Project was modified by another change.",
    ) -> None:
        super().__init__(message)
        self.current = current


class ProjectValidationError(Exception):
    """Raised when project data or an API payload fails validation."""


class AttachmentTooLarge(Exception):
    """Raised when an uploaded attachment exceeds the size limit."""


class UnsupportedMediaType(Exception):
    """Raised when an attachment extension is not an accepted image type."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace(
        "+00:00", "Z"
    )


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    slug = slug[:48].strip("-")
    return slug or "project"


def _is_safe_project_id(project_id: Any) -> bool:
    return isinstance(project_id, str) and bool(_SAFE_PROJECT_ID.fullmatch(project_id))


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _atomic_write_json(path: Path, value: Any) -> None:
    text = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    _atomic_write(path, text.encode("utf-8"))


def _sanitize_imported_chat(messages: Any) -> list[dict[str, Any]]:
    if messages is None:
        return []
    if not isinstance(messages, list):
        raise ProjectValidationError("chat.json must be a list.")
    cleaned: list[dict[str, Any]] = []
    for message in messages:
        if not isinstance(message, dict):
            continue
        role = message.get("role")
        if role not in ("user", "assistant"):
            continue
        content = message.get("content")
        if not isinstance(content, str):
            continue
        created_at = message.get("created_at")
        if not isinstance(created_at, str) or not created_at:
            created_at = _utc_now()
        cleaned.append(
            {
                "role": role,
                "content": content[:MAX_CHAT_CONTENT],
                "created_at": created_at,
            }
        )
    return cleaned[-MAX_CHAT_MESSAGES:]


def _validate_project_shape(project: dict[str, Any]) -> None:
    version = project.get("version")
    if type(version) is not int or version != 1:
        raise ProjectValidationError("Project version must be 1.")
    mode = project.get("mode")
    if mode not in ("learn", "lab"):
        raise ProjectValidationError("Project mode must be 'learn' or 'lab'.")
    if "lesson" not in project or project["lesson"] not in (
        None,
        *lessons.LESSON_IDS,
    ):
        allowed = ", ".join(repr(item) for item in lessons.LESSON_IDS)
        raise ProjectValidationError(
            f"Project lesson must be one of {allowed} or null."
        )
    if not isinstance(project.get("name"), str):
        raise ProjectValidationError("Project name must be a string.")
    for key in ("boards", "parts", "wires", "attachments", "notes"):
        if key not in project or not isinstance(project[key], list):
            raise ProjectValidationError(f"Project {key} must be a list.")
    breadboard = project.get("breadboard", breadboards.DEFAULT_BREADBOARD)
    if not isinstance(breadboard, str) or breadboard not in breadboards.GEOMETRY:
        raise ProjectValidationError("Project breadboard must be '600' or '400'.")
    project["breadboard"] = breadboard
    board_ids = {
        board["id"]
        for board in project["boards"]
        if isinstance(board, dict) and isinstance(board.get("id"), str)
    }
    if "modules" in project:
        try:
            modules.validate_module_instances(
                project["modules"], board_ids=board_ids
            )
        except modules.ModuleValidationError as exc:
            raise ProjectValidationError(str(exc)) from exc
    else:
        project["modules"] = []
    if not isinstance(project.get("bench"), dict):
        raise ProjectValidationError("Project bench must be an object.")
    if "firmware" in project:
        _validate_firmware(project["firmware"])
    if "mechanical" in project and project["mechanical"] is not None:
        try:
            mechanical.validate_mechanical_record(project["mechanical"])
        except mechanical.CasingValidationError as exc:
            raise ProjectValidationError(str(exc)) from exc
    if "pcb" in project and project["pcb"] is not None:
        try:
            pcb_design.validate_pcb_design(project["pcb"])
        except pcb_design.PcbDesignValidationError as exc:
            raise ProjectValidationError(str(exc)) from exc


def _validate_firmware(firmware: Any) -> None:
    if not isinstance(firmware, dict):
        raise ProjectValidationError("Project firmware must be an object.")
    entry = firmware.get("entry")
    if not isinstance(entry, str) or not entry.strip():
        raise ProjectValidationError(
            "Project firmware entry must be a non-empty string."
        )
    if len(entry) > MAX_FIRMWARE_PATH:
        raise ProjectValidationError(
            f"Project firmware entry must be at most {MAX_FIRMWARE_PATH} characters."
        )
    files = firmware.get("files")
    if not isinstance(files, list) or not files:
        raise ProjectValidationError("Project firmware files must be a non-empty list.")
    if len(files) > MAX_FIRMWARE_FILES:
        raise ProjectValidationError(
            f"Project firmware can have at most {MAX_FIRMWARE_FILES} files."
        )
    seen_paths: set[str] = set()
    for index, item in enumerate(files):
        prefix = f"firmware.files[{index}]"
        if not isinstance(item, dict):
            raise ProjectValidationError(f"{prefix} must be an object.")
        path = item.get("path")
        if not isinstance(path, str) or not path.strip():
            raise ProjectValidationError(f"{prefix}.path must be a non-empty string.")
        if len(path) > MAX_FIRMWARE_PATH:
            raise ProjectValidationError(
                f"{prefix}.path must be at most {MAX_FIRMWARE_PATH} characters."
            )
        content = item.get("content")
        if not isinstance(content, str):
            raise ProjectValidationError(f"{prefix}.content must be a string.")
        if len(content) > MAX_FIRMWARE_CONTENT:
            raise ProjectValidationError(
                f"{prefix}.content must be at most {MAX_FIRMWARE_CONTENT} characters."
            )
        if path in seen_paths:
            raise ProjectValidationError(f"{prefix}.path is duplicated: {path!r}.")
        seen_paths.add(path)
    if entry not in seen_paths:
        raise ProjectValidationError(
            "Project firmware entry must match one of the firmware files."
        )


def _check_number(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ProjectValidationError(f"{field} must be a number.")
    number = float(value)
    if not math.isfinite(number):
        raise ProjectValidationError(f"{field} must be a finite number.")
    return number


def _check_unit_coord(value: Any, field: str) -> float:
    number = _check_number(value, field)
    if number < 0 or number > 1:
        raise ProjectValidationError(f"{field} must be between 0 and 1.")
    return number


def _validate_annotation(mark: Any, index: int) -> dict[str, Any]:
    prefix = f"annotations[{index}]"
    if not isinstance(mark, dict):
        raise ProjectValidationError(f"{prefix} must be an object.")
    mark_id = mark.get("id")
    if not isinstance(mark_id, str) or not mark_id.strip():
        raise ProjectValidationError(f"{prefix}.id must be a non-empty string.")
    kind = mark.get("kind")
    if not isinstance(kind, str) or kind not in _ANNOTATION_KINDS:
        raise ProjectValidationError(
            f"{prefix}.kind must be 'box', 'pin', 'arrow' or 'text'."
        )

    if kind == "box":
        x = _check_unit_coord(mark.get("x"), f"{prefix}.x")
        y = _check_unit_coord(mark.get("y"), f"{prefix}.y")
        w = _check_number(mark.get("w"), f"{prefix}.w")
        h = _check_number(mark.get("h"), f"{prefix}.h")
        if w <= 0 or h <= 0:
            raise ProjectValidationError(f"{prefix}.w and {prefix}.h must be positive.")
        if x + w > 1 + _EPSILON:
            raise ProjectValidationError(f"{prefix}: x + w must be at most 1.")
        if y + h > 1 + _EPSILON:
            raise ProjectValidationError(f"{prefix}: y + h must be at most 1.")
    elif kind == "pin":
        _check_unit_coord(mark.get("x"), f"{prefix}.x")
        _check_unit_coord(mark.get("y"), f"{prefix}.y")
        if "r" in mark and mark["r"] is not None:
            r = _check_number(mark["r"], f"{prefix}.r")
            if r <= 0 or r > MAX_PIN_RADIUS:
                raise ProjectValidationError(
                    f"{prefix}.r must be greater than 0 and at most {MAX_PIN_RADIUS}."
                )
    elif kind == "arrow":
        for key in ("x", "y", "x2", "y2"):
            _check_unit_coord(mark.get(key), f"{prefix}.{key}")
    elif kind == "text":
        _check_unit_coord(mark.get("x"), f"{prefix}.x")
        _check_unit_coord(mark.get("y"), f"{prefix}.y")
        label = mark.get("label")
        if not isinstance(label, str) or not label.strip():
            raise ProjectValidationError(f"{prefix}.label is required for text marks.")

    if "label" in mark:
        label = mark["label"]
        if not isinstance(label, str):
            raise ProjectValidationError(f"{prefix}.label must be a string.")
        if len(label) > MAX_LABEL_LENGTH:
            raise ProjectValidationError(
                f"{prefix}.label must be at most {MAX_LABEL_LENGTH} characters."
            )
    if "color" in mark and mark["color"] is not None:
        color = mark["color"]
        if not isinstance(color, str):
            raise ProjectValidationError(f"{prefix}.color must be a string.")
        if len(color) > MAX_COLOR_LENGTH:
            raise ProjectValidationError(
                f"{prefix}.color must be at most {MAX_COLOR_LENGTH} characters."
            )

    source = mark.get("source", "user")
    if source is None:
        source = "user"
    if not isinstance(source, str) or source not in _ANNOTATION_SOURCES:
        raise ProjectValidationError(f"{prefix}.source must be 'user' or 'agent'.")

    certainty = mark.get("certainty", "unknown")
    if certainty is None:
        certainty = "unknown"
    if not isinstance(certainty, str) or certainty not in _ANNOTATION_CERTAINTIES:
        raise ProjectValidationError(
            f"{prefix}.certainty must be 'observed', 'inferred' or 'unknown'."
        )

    cleaned = copy.deepcopy(mark)
    cleaned["source"] = source
    cleaned["certainty"] = certainty
    return cleaned


class ProjectStore:
    """File-backed store for Kassiter projects."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.projects_dir = self.data_dir / "projects"
        self._lock = threading.RLock()

    def _read_project(self, project_id: str) -> dict[str, Any]:
        if not _is_safe_project_id(project_id):
            raise ProjectNotFound(f"Project not found: {project_id}")
        path = self.projects_dir / project_id / "project.json"
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise ProjectNotFound(f"Project not found: {project_id}") from exc
        try:
            project = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ProjectValidationError(
                f"Project data is not valid JSON: {project_id}"
            ) from exc
        if not isinstance(project, dict):
            raise ProjectValidationError(f"Project data is not an object: {project_id}")
        return project

    def list_projects(self) -> list[dict[str, Any]]:
        with self._lock:
            if not self.projects_dir.is_dir():
                return []
            summaries: list[dict[str, Any]] = []
            for entry in self.projects_dir.iterdir():
                if not entry.is_dir() or not _is_safe_project_id(entry.name):
                    continue
                try:
                    project = self._read_project(entry.name)
                    summary = {
                        "id": project["id"],
                        "name": project["name"],
                        "mode": project["mode"],
                        "lesson": project["lesson"],
                        "updated_at": project["updated_at"],
                        "revision": project["revision"],
                    }
                except (ProjectNotFound, ProjectValidationError, KeyError):
                    continue
                summaries.append(summary)
            summaries.sort(
                key=lambda item: (str(item["updated_at"]), str(item["id"])),
                reverse=True,
            )
            return summaries

    def create_project(
        self,
        name: str | None = None,
        template: str = "blink-uno",
        board: str = DEFAULT_BOARD,
        breadboard: str = breadboards.DEFAULT_BREADBOARD,
    ) -> dict[str, Any]:
        if not isinstance(template, str) or template not in _TEMPLATES:
            raise ProjectValidationError(f"Unknown template: {template!r}")
        if not isinstance(board, str) or board not in BOARD_INSTANCES:
            raise ProjectValidationError(f"Unknown board: {board!r}")
        if template == "blink-uno" and board != DEFAULT_BOARD:
            raise ProjectValidationError("The Blink lesson uses the Arduino Uno R3.")
        try:
            breadboard = breadboards.normalize_size(breadboard)
        except ValueError as exc:
            raise ProjectValidationError(str(exc)) from exc
        if template == "blink-uno" and breadboard != breadboards.DEFAULT_BREADBOARD:
            raise ProjectValidationError(
                "The Blink lesson uses the 600-point breadboard."
            )
        if name is not None and not isinstance(name, str):
            raise ProjectValidationError("Project name must be a string.")
        spec = _TEMPLATES[template]
        display_name = (
            name.strip() if isinstance(name, str) and name.strip() else spec["name"]
        )
        if board != DEFAULT_BOARD and display_name == spec["name"]:
            display_name = f"{BOARD_TEMPLATES[board]['name']} bench"
        base_slug = _slugify(display_name)
        with self._lock:
            self.projects_dir.mkdir(parents=True, exist_ok=True)
            project_id: str | None = None
            for _ in range(100):
                candidate = f"{base_slug}-{secrets.token_hex(2)}"
                if not (self.projects_dir / candidate).exists():
                    project_id = candidate
                    break
            if project_id is None:
                raise ProjectValidationError("Could not allocate a unique project id.")
            now = _utc_now()
            project = {
                "version": 1,
                "id": project_id,
                "name": display_name,
                "mode": spec["mode"],
                "lesson": spec["lesson"],
                "created_at": now,
                "updated_at": now,
                "revision": 1,
                "boards": [_board_entry(board)],
                "breadboard": breadboard,
                "modules": [],
                "parts": [],
                "wires": [],
                "bench": copy.deepcopy(spec["bench"]),
                "firmware": _default_firmware(board),
                "attachments": [],
                "notes": [],
            }
            project_dir = self.projects_dir / project_id
            (project_dir / "assets").mkdir(parents=True, exist_ok=False)
            try:
                _atomic_write_json(project_dir / "project.json", project)
            except BaseException:
                try:
                    (project_dir / "project.json").unlink(missing_ok=True)
                    (project_dir / "assets").rmdir()
                    project_dir.rmdir()
                except OSError:
                    pass
                raise
            return copy.deepcopy(project)

    def export_archive(self, project_id: str) -> bytes:
        with self._lock:
            project = self._read_project(project_id)
            chat = self.get_chat(project_id)
            assets: dict[str, bytes] = {}
            project_dir = self.projects_dir / project_id
            assets_dir = project_dir / "assets"
            if assets_dir.is_dir() and not assets_dir.is_symlink():
                root = assets_dir.resolve()
                project_root = project_dir.resolve()
                if root.is_relative_to(project_root):
                    for entry in sorted(
                        assets_dir.iterdir(), key=lambda item: item.name
                    ):
                        if not _SAFE_ASSET_NAME.fullmatch(entry.name):
                            continue
                        if entry.is_symlink() or not entry.is_file():
                            continue
                        resolved = entry.resolve()
                        if not resolved.is_relative_to(root):
                            continue
                        assets[entry.name] = resolved.read_bytes()
            return archive.build_archive(project, chat, assets)

    def import_archive(self, data: bytes) -> dict[str, Any]:
        parsed = archive.parse_archive(data)
        if not isinstance(parsed.project, dict):
            raise ProjectValidationError("Project data must be an object.")
        candidate = copy.deepcopy(parsed.project)
        _validate_project_shape(candidate)
        attachments = candidate.get("attachments")
        if not isinstance(attachments, list):
            raise ProjectValidationError("Project attachments must be a list.")
        seen_ids: set[str] = set()
        for index, item in enumerate(attachments):
            prefix = f"attachments[{index}]"
            if not isinstance(item, dict):
                raise ProjectValidationError(f"Project {prefix} must be an object.")
            attachment_id = item.get("id")
            if not isinstance(attachment_id, str) or not attachment_id.strip():
                raise ProjectValidationError(
                    f"Project {prefix}.id must be a non-empty string."
                )
            if attachment_id in seen_ids:
                raise ProjectValidationError(
                    f"Project {prefix}.id is duplicated: {attachment_id!r}."
                )
            seen_ids.add(attachment_id)
            rel_file = item.get("file")
            if not isinstance(rel_file, str) or not rel_file.startswith("assets/"):
                raise ProjectValidationError(
                    f"Project {prefix}.file must be an assets/ path."
                )
            asset_name = rel_file[len("assets/") :]
            if not _SAFE_ASSET_NAME.fullmatch(asset_name):
                raise ProjectValidationError(
                    f"Project {prefix}.file is not a safe asset path: {rel_file!r}."
                )
            if asset_name not in parsed.assets:
                raise ProjectValidationError(
                    f"Attachment file is missing from archive: {rel_file}."
                )
            asset_bytes = parsed.assets[asset_name]
            declared_bytes = item.get("bytes")
            if declared_bytes is not None:
                if type(declared_bytes) is not int or declared_bytes != len(
                    asset_bytes
                ):
                    raise ProjectValidationError(
                        f"Project {prefix}.bytes does not match the archived file."
                    )
            declared_sha = item.get("sha256")
            if declared_sha is not None:
                digest = hashlib.sha256(asset_bytes).hexdigest()
                if not isinstance(declared_sha, str) or declared_sha.lower() != digest:
                    raise ProjectValidationError(
                        f"Project {prefix}.sha256 does not match the archived file."
                    )
            if "annotations" in item:
                marks = item["annotations"]
                if not isinstance(marks, list):
                    raise ProjectValidationError(
                        f"Project {prefix}.annotations must be a list."
                    )
                item["annotations"] = [
                    _validate_annotation(mark, mark_index)
                    for mark_index, mark in enumerate(marks)
                ]
        messages = _sanitize_imported_chat(parsed.chat)
        name = candidate["name"]
        base_slug = _slugify(name)
        with self._lock:
            self.projects_dir.mkdir(parents=True, exist_ok=True)
            project_id: str | None = None
            for _ in range(100):
                candidate_id = f"{base_slug}-{secrets.token_hex(2)}"
                if not (self.projects_dir / candidate_id).exists():
                    project_id = candidate_id
                    break
            if project_id is None:
                raise ProjectValidationError("Could not allocate a unique project id.")
            now = _utc_now()
            imported: dict[str, Any] = {
                "version": 1,
                "id": project_id,
                "name": name,
                "mode": candidate["mode"],
                "lesson": candidate["lesson"],
                "created_at": now,
                "updated_at": now,
                "revision": 1,
            }
            for key, value in candidate.items():
                if key not in imported:
                    imported[key] = value
            staging: Path | None = None
            try:
                staging = Path(
                    tempfile.mkdtemp(
                        prefix=".import-", dir=str(self.projects_dir)
                    )
                )
                assets_dir = staging / "assets"
                assets_dir.mkdir()
                for asset_name in sorted(parsed.assets):
                    _atomic_write(
                        assets_dir / asset_name, parsed.assets[asset_name]
                    )
                _atomic_write_json(staging / "project.json", imported)
                _atomic_write_json(staging / "chat.json", messages)
                os.replace(staging, self.projects_dir / project_id)
                staging = None
            except BaseException:
                if staging is not None:
                    shutil.rmtree(staging, ignore_errors=True)
                raise
            return copy.deepcopy(imported)

    def get_project(self, project_id: str) -> dict[str, Any]:
        with self._lock:
            return self._read_project(project_id)

    def save_project(
        self,
        project_id: str,
        project: dict[str, Any],
        expected_revision: int | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            stored = self._read_project(project_id)
            if expected_revision is not None:
                if isinstance(expected_revision, bool) or not isinstance(
                    expected_revision, int
                ):
                    raise ProjectValidationError(
                        "expected_revision must be an integer."
                    )
                if expected_revision != stored.get("revision"):
                    raise ProjectConflict(copy.deepcopy(stored))
            if not isinstance(project, dict):
                raise ProjectValidationError("Project must be a JSON object.")
            candidate = copy.deepcopy(project)
            _validate_project_shape(candidate)
            candidate["id"] = stored.get("id", project_id)
            candidate["created_at"] = stored.get("created_at")
            stored_revision = stored.get("revision")
            if type(stored_revision) is not int:
                stored_revision = 0
            candidate["revision"] = stored_revision + 1
            candidate["updated_at"] = _utc_now()
            path = self.projects_dir / project_id / "project.json"
            _atomic_write_json(path, candidate)
            return copy.deepcopy(candidate)

    def set_mechanical(
        self,
        project_id: str,
        mechanical_value: dict[str, Any],
        expected_revision: int | None = None,
    ) -> dict[str, Any]:
        """Atomically store project['mechanical'] and bump the revision."""
        with self._lock:
            stored = self._read_project(project_id)
            if expected_revision is not None:
                if isinstance(expected_revision, bool) or not isinstance(
                    expected_revision, int
                ):
                    raise ProjectValidationError(
                        "expected_revision must be an integer."
                    )
                if expected_revision != stored.get("revision"):
                    raise ProjectConflict(copy.deepcopy(stored))
            if not isinstance(mechanical_value, dict):
                raise ProjectValidationError("Project mechanical must be an object.")
            candidate = copy.deepcopy(mechanical_value)
            try:
                mechanical.validate_mechanical_record(candidate)
            except mechanical.CasingValidationError as exc:
                raise ProjectValidationError(str(exc)) from exc
            stored["mechanical"] = candidate
            stored_revision = stored.get("revision")
            if type(stored_revision) is not int:
                stored_revision = 0
            stored["revision"] = stored_revision + 1
            stored["updated_at"] = _utc_now()
            path = self.projects_dir / project_id / "project.json"
            _atomic_write_json(path, stored)
            return copy.deepcopy(stored)

    def add_attachment(
        self,
        project_id: str,
        filename: str,
        content: bytes,
        content_type: str | None = None,
        kind: str = "board-photo",
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        del content_type  # Mime type comes from the validated extension.
        with self._lock:
            project = self._read_project(project_id)
            if not isinstance(filename, str) or not filename:
                raise UnsupportedMediaType("Upload filename is required.")
            ext = Path(filename).suffix.lower().lstrip(".")
            media = _MEDIA_BY_EXT.get(ext)
            if media is None:
                raise UnsupportedMediaType(
                    f"Unsupported media type for {filename!r}. "
                    "Accept png, jpg, jpeg, webp or gif."
                )
            stored_ext, mime = media
            if not isinstance(content, (bytes, bytearray, memoryview)):
                raise ProjectValidationError("Attachment content must be bytes.")
            data = bytes(content)
            if len(data) == 0:
                raise ProjectValidationError("Attachment is empty.")
            if len(data) > MAX_ATTACHMENT_BYTES:
                raise AttachmentTooLarge(
                    f"Attachment is {len(data)} bytes; "
                    f"the limit is {MAX_ATTACHMENT_BYTES} bytes."
                )
            if kind is None:
                kind = "board-photo"
            if not isinstance(kind, str):
                raise ProjectValidationError("Attachment kind must be a string.")
            kind = kind.strip() or "board-photo"
            attachments = project.get("attachments")
            if not isinstance(attachments, list):
                raise ProjectValidationError("Project attachments must be a list.")
            project_dir = self.projects_dir / project_id
            assets_dir = project_dir / "assets"
            assets_dir.mkdir(parents=True, exist_ok=True)
            existing_ids = {
                item.get("id") for item in attachments if isinstance(item, dict)
            }
            attachment_id: str | None = None
            for _ in range(100):
                candidate = "att-" + secrets.token_hex(4)
                if candidate in existing_ids:
                    continue
                if any(assets_dir.glob(f"{candidate}.*")):
                    continue
                attachment_id = candidate
                break
            if attachment_id is None:
                raise ProjectValidationError(
                    "Could not allocate a unique attachment id."
                )
            rel_file = f"assets/{attachment_id}.{stored_ext}"
            asset_path = assets_dir / f"{attachment_id}.{stored_ext}"
            now = _utc_now()
            attachment = {
                "id": attachment_id,
                "file": rel_file,
                "kind": kind,
                "mime": mime,
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "created_at": now,
                "annotations": [],
            }
            try:
                _atomic_write(asset_path, data)
                attachments.append(attachment)
                stored_revision = project.get("revision")
                if type(stored_revision) is not int:
                    stored_revision = 0
                project["revision"] = stored_revision + 1
                project["updated_at"] = now
                _atomic_write_json(project_dir / "project.json", project)
            except BaseException:
                try:
                    asset_path.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
            return copy.deepcopy(attachment), copy.deepcopy(project)

    def asset_path(self, project_id: str, filename: str) -> tuple[Path, str]:
        """Return the on-disk asset path and stored mime type.

        Raises ProjectNotFound for a missing or invalid project id and
        FileNotFoundError for an unsafe, traversing or missing asset name.
        """
        with self._lock:
            project = self._read_project(project_id)
            if not isinstance(filename, str) or not _SAFE_ASSET_NAME.fullmatch(
                filename
            ):
                raise FileNotFoundError(f"Asset not found: {filename!r}")
            assets_dir = (self.projects_dir / project_id / "assets").resolve()
            path = (assets_dir / filename).resolve()
            if not path.is_relative_to(assets_dir) or not path.is_file():
                raise FileNotFoundError(f"Asset not found: {filename}")
            mime: str | None = None
            attachments = project.get("attachments")
            if isinstance(attachments, list):
                for item in attachments:
                    if (
                        isinstance(item, dict)
                        and item.get("file") == f"assets/{filename}"
                    ):
                        stored = item.get("mime")
                        if isinstance(stored, str) and stored:
                            mime = stored
                            break
            if mime is None:
                ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
                media = _MEDIA_BY_EXT.get(ext)
                mime = media[1] if media else "application/octet-stream"
            return path, mime

    def set_annotations(
        self, project_id: str, attachment_id: str, annotations: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """Replace annotations on one attachment; unknown attachment -> ProjectNotFound."""
        with self._lock:
            project = self._read_project(project_id)
            attachments = project.get("attachments")
            target: dict[str, Any] | None = None
            if isinstance(attachments, list):
                for item in attachments:
                    if isinstance(item, dict) and item.get("id") == attachment_id:
                        target = item
                        break
            if target is None:
                raise ProjectNotFound(f"Attachment not found: {attachment_id}")
            if not isinstance(annotations, list):
                raise ProjectValidationError("annotations must be a list.")
            cleaned = [
                _validate_annotation(mark, index)
                for index, mark in enumerate(annotations)
            ]
            target["annotations"] = cleaned
            stored_revision = project.get("revision")
            if type(stored_revision) is not int:
                stored_revision = 0
            project["revision"] = stored_revision + 1
            project["updated_at"] = _utc_now()
            path = self.projects_dir / project_id / "project.json"
            _atomic_write_json(path, project)
            return copy.deepcopy(project)

    def get_chat(self, project_id: str) -> list[dict[str, Any]]:
        with self._lock:
            self._read_project(project_id)
            path = self.projects_dir / project_id / "chat.json"
            try:
                raw = path.read_text(encoding="utf-8")
            except FileNotFoundError:
                return []
            except OSError as exc:
                raise ProjectNotFound(f"Chat not found: {project_id}") from exc
            try:
                data = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ProjectValidationError(
                    f"Chat data is not valid JSON: {project_id}"
                ) from exc
            if not isinstance(data, list):
                raise ProjectValidationError("Chat data must be a list.")
            return data

    def save_chat(
        self, project_id: str, messages: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        with self._lock:
            self._read_project(project_id)
            if not isinstance(messages, list):
                raise ProjectValidationError("messages must be a list.")
            cleaned: list[dict[str, Any]] = []
            for index, message in enumerate(messages):
                if not isinstance(message, dict):
                    raise ProjectValidationError(
                        f"messages[{index}] must be an object."
                    )
                role = message.get("role")
                if role not in ("user", "assistant"):
                    raise ProjectValidationError(
                        f"messages[{index}].role must be 'user' or 'assistant'."
                    )
                content = message.get("content")
                if not isinstance(content, str):
                    raise ProjectValidationError(
                        f"messages[{index}].content must be a string."
                    )
                if len(content) > MAX_CHAT_CONTENT:
                    raise ProjectValidationError(
                        f"messages[{index}].content must be at most "
                        f"{MAX_CHAT_CONTENT} characters."
                    )
                created_at = message.get("created_at")
                if created_at is None:
                    created_at = _utc_now()
                elif not isinstance(created_at, str) or not created_at:
                    raise ProjectValidationError(
                        f"messages[{index}].created_at must be a timestamp string."
                    )
                cleaned.append(
                    {"role": role, "content": content, "created_at": created_at}
                )
            cleaned = cleaned[-MAX_CHAT_MESSAGES:]
            _atomic_write_json(self.projects_dir / project_id / "chat.json", cleaned)
            return copy.deepcopy(cleaned)
