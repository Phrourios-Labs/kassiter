"""HTTP API for fabrication handoff exports."""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from .api_projects import _error, _get_store
from .fabrication import build_netlist, render_bom_csv, render_build_sheet
from .store import ProjectNotFound, ProjectValidationError

router = APIRouter(prefix="/api")

_FILENAME_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def _download_filename(project_id: Any, suffix: str) -> str:
    safe = _FILENAME_UNSAFE.sub("-", str(project_id)).strip(".-")
    safe = safe[:64].rstrip(".-") or "project"
    return f"{safe}-{suffix}"


def _attachment_headers(filename: str) -> dict[str, str]:
    return {"Content-Disposition": f'attachment; filename="{filename}"'}


@router.get("/projects/{project_id:path}/export/netlist.json")
def export_netlist(project_id: str, request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    try:
        project = store.get_project(project_id)
    except ProjectNotFound as exc:
        return _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    filename = _download_filename(project_id, "netlist.json")
    return JSONResponse(
        content=build_netlist(project),
        media_type="application/json",
        headers=_attachment_headers(filename),
    )


@router.get("/projects/{project_id:path}/export/bom.csv")
def export_bom(project_id: str, request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    try:
        project = store.get_project(project_id)
    except ProjectNotFound as exc:
        return _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    filename = _download_filename(project_id, "bom.csv")
    return Response(
        content=render_bom_csv(project),
        media_type="text/csv",
        headers=_attachment_headers(filename),
    )


@router.get("/projects/{project_id:path}/export/build-sheet.md")
def export_build_sheet(project_id: str, request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    try:
        project = store.get_project(project_id)
    except ProjectNotFound as exc:
        return _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    filename = _download_filename(project_id, "build-sheet.md")
    return Response(
        content=render_build_sheet(project),
        media_type="text/markdown",
        headers=_attachment_headers(filename),
    )
