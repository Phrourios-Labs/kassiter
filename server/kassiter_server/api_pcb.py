"""HTTP API for PCB board spec, tscircuit TSX and PCB exports."""

from __future__ import annotations

import re
import threading
from collections import OrderedDict
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from .api_projects import _error, _get_store
from .boards import require_uno
from .fit_template import VIEWS, render_fit_template
from .pcb import build_board_spec
from .pcb_exports import bom_csv, placement_csv
from .pcb_tscircuit import (
    EXPORT_FORMATS,
    PcbExportFailed,
    PcbExportTimeout,
    PcbToolchainUnavailable,
    export_pcb_with_tsci,
    generate_tsx,
)
from .store import ProjectNotFound, ProjectStore, ProjectValidationError

router = APIRouter(prefix="/api")

_FILENAME_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")

# Formats Kassiter builds in Python without the tscircuit CLI.
_LOCAL_EXPORTS: dict[str, dict[str, str]] = {
    "bom-csv": {"media_type": "text/csv; charset=utf-8", "suffix": "bom.csv"},
    "placement-csv": {
        "media_type": "text/csv; charset=utf-8",
        "suffix": "placement.csv",
    },
}

# Bounded cache keyed by project id, saved revision and export format. The
# tscircuit CLI takes several seconds per export, so repeat previews and
# downloads should reuse the built artifact until the project changes.
_CACHE_LIMIT = 24
_CACHE_BYTES_LIMIT = 64 * 1024 * 1024
_export_cache: OrderedDict[tuple[str, int, str], bytes] = OrderedDict()
_export_cache_bytes = 0
_export_cache_lock = threading.Lock()


def _cache_get(key: tuple[str, int, str]) -> bytes | None:
    with _export_cache_lock:
        data = _export_cache.get(key)
        if data is None:
            return None
        _export_cache.move_to_end(key)
        return data


def _cache_put(key: tuple[str, int, str], data: bytes) -> None:
    global _export_cache_bytes
    if len(data) > _CACHE_BYTES_LIMIT // 2:
        return
    with _export_cache_lock:
        previous = _export_cache.pop(key, None)
        if previous is not None:
            _export_cache_bytes -= len(previous)
        _export_cache[key] = data
        _export_cache_bytes += len(data)
        while len(_export_cache) > _CACHE_LIMIT or _export_cache_bytes > _CACHE_BYTES_LIMIT:
            _, evicted = _export_cache.popitem(last=False)
            _export_cache_bytes -= len(evicted)


def clear_export_cache() -> None:
    global _export_cache_bytes
    with _export_cache_lock:
        _export_cache.clear()
        _export_cache_bytes = 0


def _download_filename(project_id: Any, suffix: str) -> str:
    safe = _FILENAME_UNSAFE.sub("-", str(project_id)).strip(".-")
    safe = safe[:64].rstrip(".-") or "project"
    return f"{safe}-{suffix}"


def _attachment_headers(filename: str) -> dict[str, str]:
    return {"Content-Disposition": f'attachment; filename="{filename}"'}


def _load_project(
    store: ProjectStore, project_id: str
) -> tuple[dict[str, Any] | None, JSONResponse | None]:
    try:
        return store.get_project(project_id), None
    except ProjectNotFound as exc:
        return None, _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return None, _error(400, "validation_error", str(exc))


@router.get("/projects/{project_id:path}/pcb")
def get_pcb_spec(project_id: str, request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    project, error = _load_project(store, project_id)
    if error is not None:
        return error
    return JSONResponse(content=build_board_spec(project))


@router.get("/projects/{project_id:path}/pcb/tscircuit.tsx")
def get_pcb_tscircuit(project_id: str, request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    project, error = _load_project(store, project_id)
    if error is not None:
        return error
    filename = _download_filename(project_id, "tscircuit.tsx")
    return Response(
        content=generate_tsx(project),
        media_type="text/plain",
        headers=_attachment_headers(filename),
    )


@router.get("/projects/{project_id:path}/pcb/fit-check.svg")
def get_pcb_fit_check(project_id: str, request: Request, view: str = "letter"):
    """True-scale drawing: view=letter or a4 prints, view=board is a preview."""
    if view not in VIEWS:
        return _error(
            400, "invalid_view", f"Unknown view. Use one of: {', '.join(VIEWS)}."
        )
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    project, error = _load_project(store, project_id)
    if error is not None:
        return error
    require_uno(project, "The fit check")
    filename = _download_filename(project_id, f"fit-check-{view}.svg")
    return Response(
        content=render_fit_template(build_board_spec(project), view),
        media_type="image/svg+xml",
        headers=None if view == "board" else _attachment_headers(filename),
    )


@router.get("/projects/{project_id:path}/pcb/export/{export_format}")
def export_pcb(project_id: str, export_format: str, request: Request):
    local = _LOCAL_EXPORTS.get(export_format)
    spec = None if local is not None else EXPORT_FORMATS.get(export_format)
    if local is None and spec is None:
        allowed = ", ".join([*EXPORT_FORMATS, *_LOCAL_EXPORTS])
        return _error(
            400,
            "invalid_format",
            f"Unknown PCB export format {export_format!r}. Use one of: {allowed}.",
        )
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    project, error = _load_project(store, project_id)
    if error is not None:
        return error
    if local is not None:
        board_spec = build_board_spec(project)
        text = (
            bom_csv(board_spec)
            if export_format == "bom-csv"
            else placement_csv(board_spec)
        )
        filename = _download_filename(project_id, local["suffix"])
        return Response(
            content=text.encode("utf-8"),
            media_type=local["media_type"],
            headers=_attachment_headers(filename),
        )
    assert spec is not None
    key = (str(project.get("id", project_id)), int(project.get("revision", 0)), export_format)
    data = _cache_get(key)
    if data is None:
        try:
            data = export_pcb_with_tsci(project, export_format)
        except PcbToolchainUnavailable as exc:
            return _error(503, "pcb_toolchain_unavailable", str(exc))
        except PcbExportTimeout as exc:
            return _error(504, "pcb_export_timeout", str(exc))
        except PcbExportFailed as exc:
            return JSONResponse(
                status_code=422,
                content={
                    "error": "pcb_export_failed",
                    "message": str(exc),
                    "stderr": exc.stderr,
                },
            )
        _cache_put(key, data)
    filename = _download_filename(project_id, spec["suffix"])
    return Response(
        content=data,
        media_type=spec["media_type"],
        headers=_attachment_headers(filename),
    )
