"""HTTP API for compiling firmware sketches."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from .api_projects import _error, _get_store
from .firmware_compile import (
    CompileFailed,
    CompileTimeout,
    FirmwareValidationError,
    ToolchainUnavailable,
    compile_firmware,
)
from .store import ProjectNotFound, ProjectValidationError

router = APIRouter(prefix="/api")


@router.post("/projects/{project_id}/firmware/compile")
def compile_project_firmware(project_id: str, request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    try:
        project = store.get_project(project_id)
    except ProjectNotFound as exc:
        return _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    try:
        return compile_firmware(project)
    except FirmwareValidationError as exc:
        return _error(400, "invalid_firmware", str(exc))
    except ToolchainUnavailable as exc:
        return _error(503, "firmware_toolchain_unavailable", str(exc))
    except CompileTimeout as exc:
        return _error(504, "compile_timeout", str(exc))
    except CompileFailed as exc:
        return JSONResponse(
            status_code=422,
            content={
                "error": "compile_failed",
                "message": str(exc),
                "diagnostics": exc.diagnostics,
                "output": exc.output,
            },
        )
