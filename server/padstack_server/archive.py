"""Padstack project archive format: zip backup and restore helpers."""

from __future__ import annotations

import io
import json
import re
import stat
import zipfile
from dataclasses import dataclass
from typing import Any

MAX_ARCHIVE_REQUEST_BYTES = 100 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 512
MAX_ARCHIVE_UNCOMPRESSED_BYTES = 100 * 1024 * 1024

PROJECT_ENTRY = "project.json"
CHAT_ENTRY = "chat.json"
ASSETS_PREFIX = "assets/"
_ZIP_EPOCH = (1980, 1, 1, 0, 0, 0)
_SAFE_ASSET_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_DRIVE_PREFIX = re.compile(r"^[A-Za-z]:")


class ArchiveError(Exception):
    """Raised when an archive is malformed or unsafe."""


class ArchiveTooLarge(Exception):
    """Raised when an archive exceeds an entry, request or size limit."""


@dataclass(frozen=True)
class ExtractedArchive:
    project: Any
    chat: Any | None
    assets: dict[str, bytes]


def _zip_info(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(filename=name, date_time=_ZIP_EPOCH)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = (stat.S_IFREG | 0o644) << 16
    return info


def build_archive(
    project: dict[str, Any],
    chat: list[dict[str, Any]],
    assets: dict[str, bytes],
) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        project_text = json.dumps(project, ensure_ascii=False, indent=2) + "\n"
        zf.writestr(_zip_info(PROJECT_ENTRY), project_text.encode("utf-8"))
        chat_text = json.dumps(chat, ensure_ascii=False, indent=2) + "\n"
        zf.writestr(_zip_info(CHAT_ENTRY), chat_text.encode("utf-8"))
        for name in sorted(assets):
            if not _SAFE_ASSET_NAME.fullmatch(name):
                raise ArchiveError(f"Unsafe asset name for archive: {name!r}")
            zf.writestr(_zip_info(f"{ASSETS_PREFIX}{name}"), assets[name])
    return buffer.getvalue()


def _validate_member_name(name: str) -> None:
    if not isinstance(name, str) or not name:
        raise ArchiveError("Archive entry has an empty name.")
    if "\x00" in name:
        raise ArchiveError("Archive entry name contains a null byte.")
    if "\\" in name:
        raise ArchiveError(f"Archive entry uses backslashes: {name!r}")
    if name.startswith("/") or _DRIVE_PREFIX.match(name):
        raise ArchiveError(f"Archive entry has an absolute path: {name!r}")
    trimmed = name[:-1] if name.endswith("/") else name
    if not trimmed:
        raise ArchiveError(f"Archive entry has an invalid path: {name!r}")
    for segment in trimmed.split("/"):
        if segment in ("", ".", ".."):
            raise ArchiveError(f"Archive entry has an unsafe path: {name!r}")


def _classify_member(info: zipfile.ZipInfo) -> str | None:
    name = info.filename
    if info.flag_bits & 0x1 or info.flag_bits & 0x40:
        raise ArchiveError(f"Encrypted archive entry is not allowed: {name!r}")
    mode = (info.external_attr >> 16) & 0xFFFF
    file_type = stat.S_IFMT(mode)
    if file_type == stat.S_IFLNK:
        raise ArchiveError(f"Symlink archive entry is not allowed: {name!r}")
    if file_type not in (0, stat.S_IFREG, stat.S_IFDIR):
        raise ArchiveError(f"Special file archive entry is not allowed: {name!r}")
    is_dir = name.endswith("/") or file_type == stat.S_IFDIR
    if is_dir:
        if name != ASSETS_PREFIX:
            raise ArchiveError(f"Unexpected archive directory: {name!r}")
        if info.file_size != 0:
            raise ArchiveError(f"Archive directory entry has data: {name!r}")
        return None
    if name in (PROJECT_ENTRY, CHAT_ENTRY):
        return name
    if name.startswith(ASSETS_PREFIX):
        asset_name = name[len(ASSETS_PREFIX) :]
        if not _SAFE_ASSET_NAME.fullmatch(asset_name):
            raise ArchiveError(f"Invalid asset path in archive: {name!r}")
        return name
    raise ArchiveError(f"Unexpected top-level file in archive: {name!r}")


def parse_archive(data: bytes) -> ExtractedArchive:
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise ArchiveError("Archive must be bytes.")
    payload = bytes(data)
    if not payload:
        raise ArchiveError("Archive is empty.")
    if len(payload) > MAX_ARCHIVE_REQUEST_BYTES:
        raise ArchiveTooLarge(
            f"Archive is {len(payload)} bytes; "
            f"the limit is {MAX_ARCHIVE_REQUEST_BYTES} bytes."
        )
    try:
        zf = zipfile.ZipFile(io.BytesIO(payload), "r")
    except (
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
        EOFError,
        OSError,
        ValueError,
    ) as exc:
        raise ArchiveError("Archive is not a valid zip file.") from exc
    with zf:
        infos = zf.infolist()
        if not infos:
            raise ArchiveError("Archive has no entries.")
        if len(infos) > MAX_ARCHIVE_ENTRIES:
            raise ArchiveTooLarge(
                f"Archive has {len(infos)} entries; "
                f"the limit is {MAX_ARCHIVE_ENTRIES} entries."
            )
        seen: set[str] = set()
        members: dict[str, zipfile.ZipInfo] = {}
        total_size = 0
        for info in infos:
            _validate_member_name(info.filename)
            if info.filename in seen:
                raise ArchiveError(
                    f"Duplicate archive entry: {info.filename!r}"
                )
            seen.add(info.filename)
            classified = _classify_member(info)
            if classified is None:
                continue
            if info.file_size > MAX_ARCHIVE_UNCOMPRESSED_BYTES:
                raise ArchiveTooLarge(
                    f"Archive entry {info.filename!r} is too large; "
                    f"the limit is {MAX_ARCHIVE_UNCOMPRESSED_BYTES} bytes."
                )
            total_size += info.file_size
            if total_size > MAX_ARCHIVE_UNCOMPRESSED_BYTES:
                raise ArchiveTooLarge(
                    "Archive uncompressed size exceeds "
                    f"{MAX_ARCHIVE_UNCOMPRESSED_BYTES} bytes."
                )
            members[info.filename] = info
        if PROJECT_ENTRY not in members:
            raise ArchiveError("Archive is missing project.json.")
        contents: dict[str, bytes] = {}
        for name, info in members.items():
            try:
                raw = zf.read(info)
            except RuntimeError as exc:
                raise ArchiveError(
                    f"Could not read archive entry {name!r}."
                ) from exc
            except (
                zipfile.BadZipFile,
                zipfile.LargeZipFile,
                NotImplementedError,
                EOFError,
                OSError,
                ValueError,
            ) as exc:
                raise ArchiveError(
                    f"Could not read archive entry {name!r}."
                ) from exc
            if len(raw) != info.file_size:
                raise ArchiveError(
                    f"Archive entry {name!r} has an inconsistent size."
                )
            contents[name] = raw
    try:
        project = json.loads(contents[PROJECT_ENTRY].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ArchiveError("project.json is not valid JSON.") from exc
    if not isinstance(project, dict):
        raise ArchiveError("project.json must be a JSON object.")
    chat: Any | None = None
    if CHAT_ENTRY in contents:
        try:
            chat = json.loads(contents[CHAT_ENTRY].decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ArchiveError("chat.json is not valid JSON.") from exc
        if not isinstance(chat, list):
            raise ArchiveError("chat.json must be a list of messages.")
    assets = {
        name[len(ASSETS_PREFIX) :]: raw
        for name, raw in contents.items()
        if name.startswith(ASSETS_PREFIX)
    }
    return ExtractedArchive(project=project, chat=chat, assets=assets)
