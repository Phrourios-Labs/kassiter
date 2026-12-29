"""HTTP API for the Kassiter build readiness review."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from .api_projects import _error, _get_store
from .readiness import assess_project
from .store import ProjectNotFound, ProjectValidationError

router = APIRouter(prefix="/api")

_TRUE_VALUES = {"1", "true", "yes", "on"}
_FALSE_VALUES = {"0", "false", "no", "off"}


def _skip_compile_value(request: Request) -> tuple[bool | None, JSONResponse | None]:
    raw = request.query_params.get("skip_compile")
    if raw is None:
        return False, None
    normalized = raw.strip().lower()
    if normalized in _TRUE_VALUES:
        return True, None
    if normalized in _FALSE_VALUES or normalized == "":
        return False, None
    return None, _error(
        400, "validation_error", "skip_compile must be true or false."
    )


@router.get("/projects/{project_id:path}/readiness")
def get_readiness(project_id: str, request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    skip_compile, query_error = _skip_compile_value(request)
    if query_error is not None:
        return query_error
    try:
        project = store.get_project(project_id)
    except ProjectNotFound as exc:
        return _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    hook = getattr(request.app.state, "check_replicator", None)
    return assess_project(
        project,
        skip_compile=bool(skip_compile),
        check_replicator=hook if callable(hook) else None,
    )
