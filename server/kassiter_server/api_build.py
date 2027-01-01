"""HTTP API for guided build steps."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from .api_projects import _error, _get_store
from .build_steps import build_steps, build_steps_markdown
from .store import ProjectNotFound, ProjectValidationError

router = APIRouter(prefix="/api")


def _load_project(
    project_id: str, request: Request
) -> tuple[dict | None, JSONResponse | None]:
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return None, store
    try:
        return store.get_project(project_id), None
    except ProjectNotFound as exc:
        return None, _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return None, _error(400, "validation_error", str(exc))


@router.get("/projects/{project_id:path}/build-steps")
def get_build_steps(project_id: str, request: Request):
    project, error = _load_project(project_id, request)
    if error is not None:
        return error
    return JSONResponse(content=build_steps(project))


@router.get("/projects/{project_id:path}/export/build-steps.md")
def export_build_steps(project_id: str, request: Request):
    project, error = _load_project(project_id, request)
    if error is not None:
        return error
    return Response(
        content=build_steps_markdown(project),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="build-steps.md"'},
    )
