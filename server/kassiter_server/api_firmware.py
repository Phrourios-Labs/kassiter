"""HTTP API for compiling firmware sketches."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool

from .api_projects import _error, _get_store, _parse_json
from .firmware_compile import (
    CompileFailed,
    CompileTimeout,
    FirmwareValidationError,
    ToolchainUnavailable,
    compile_firmware,
)
from .firmware_upload import (
    BuildMissing,
    BuildStale,
    UploadFailed,
    UploadTimeout,
    build_dir_for,
    upload_firmware,
)
from .hardware import InvalidPortError, PortNotFoundError
from .store import ProjectNotFound, ProjectValidationError

router = APIRouter(prefix="/api")


class UploadBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    port: str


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
        return compile_firmware(
            project, artifact_dir=build_dir_for(store.data_dir, project_id)
        )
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


@router.post("/projects/{project_id}/firmware/upload")
async def upload_project_firmware(project_id: str, request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    payload, error = await _parse_json(request, UploadBody)
    if error is not None:
        return error
    try:
        project = store.get_project(project_id)
    except ProjectNotFound as exc:
        return _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    try:
        return await run_in_threadpool(
            upload_firmware,
            project,
            payload.port,
            artifact_dir=build_dir_for(store.data_dir, project_id),
        )
    except InvalidPortError as exc:
        return _error(400, "invalid_port", str(exc))
    except PortNotFoundError as exc:
        return _error(404, "port_not_found", str(exc))
    except BuildMissing as exc:
        return _error(409, "not_compiled", str(exc))
    except BuildStale as exc:
        return _error(409, "stale_build", str(exc))
    except ToolchainUnavailable as exc:
        return _error(503, "firmware_toolchain_unavailable", str(exc))
    except UploadTimeout as exc:
        return _error(504, "upload_timeout", str(exc))
    except UploadFailed as exc:
        return JSONResponse(
            status_code=422,
            content={
                "error": "upload_failed",
                "message": str(exc),
                "diagnostics": exc.diagnostics,
                "output": exc.output,
            },
        )
