"""HTTP API for Kassiter projects.

Every error response uses ``{"error": "<code>", "message": "<text>"}``.
"""

from __future__ import annotations

import json
from typing import Any, TypeVar

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict, ValidationError

from . import archive
from .store import (
    AttachmentTooLarge,
    ProjectConflict,
    ProjectNotFound,
    ProjectStore,
    ProjectValidationError,
    UnsupportedMediaType,
)

router = APIRouter(prefix="/api")

ModelT = TypeVar("ModelT", bound=BaseModel)


class CreateProjectRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str | None = None
    template: str = "blink-uno"
    board: str = "arduino-uno-r3"
    breadboard: str = "600"


class SaveProjectRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    project: dict[str, Any]
    expected_revision: int | None = None


class AnnotationsRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    annotations: list[Any]


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    messages: list[Any]


def _error(status_code: int, code: str, message: str, **extra: Any) -> JSONResponse:
    content: dict[str, Any] = {"error": code, "message": message}
    content.update(extra)
    return JSONResponse(status_code=status_code, content=content)


def _get_store(request: Request) -> ProjectStore | JSONResponse:
    store = getattr(request.app.state, "store", None)
    if store is None:
        return _error(503, "store_unavailable", "Project store is not available.")
    return store


def _validation_message(exc: ValidationError) -> str:
    errors = exc.errors()
    if not errors:
        return "Invalid request body."
    first = errors[0]
    location = ".".join(str(part) for part in first.get("loc", ()))
    message = str(first.get("msg", "Invalid request body."))
    return f"{location}: {message}" if location else message


async def _parse_json(
    request: Request, model: type[ModelT]
) -> tuple[ModelT | None, JSONResponse | None]:
    raw = await request.body()
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None, _error(400, "invalid_json", "Request body must be valid JSON.")
    try:
        return model.model_validate(payload), None
    except ValidationError as exc:
        return None, _error(400, "validation_error", _validation_message(exc))


@router.get("/projects")
def list_projects(request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    try:
        projects = store.list_projects()
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    return {"projects": projects}


@router.post("/projects")
async def create_project(request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    payload, error = await _parse_json(request, CreateProjectRequest)
    if error is not None:
        return error
    try:
        project = store.create_project(
            name=payload.name,
            template=payload.template,
            board=payload.board,
            breadboard=payload.breadboard,
        )
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    return JSONResponse(status_code=201, content=project)


@router.post("/projects/import")
async def import_project(request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            length = int(content_length)
        except ValueError:
            length = None
        if length is not None and length > archive.MAX_ARCHIVE_REQUEST_BYTES:
            return _error(
                413,
                "archive_too_large",
                "Archive request exceeds the size limit of "
                f"{archive.MAX_ARCHIVE_REQUEST_BYTES} bytes.",
            )
    try:
        form = await request.form()
    except Exception:
        return _error(
            400, "invalid_request", "Expected multipart form data with a file field."
        )
    try:
        upload = form.get("file")
        if (
            upload is None
            or isinstance(upload, (str, bytes))
            or not hasattr(upload, "read")
        ):
            return _error(
                400, "validation_error", "Multipart field 'file' is required."
            )
        try:
            data = await upload.read(archive.MAX_ARCHIVE_REQUEST_BYTES + 1)
        except Exception:
            return _error(
                400, "validation_error", "Could not read the uploaded archive."
            )
    finally:
        await form.close()
    if len(data) > archive.MAX_ARCHIVE_REQUEST_BYTES:
        return _error(
            413,
            "archive_too_large",
            "Archive exceeds the size limit of "
            f"{archive.MAX_ARCHIVE_REQUEST_BYTES} bytes.",
        )
    try:
        project = store.import_archive(data)
    except archive.ArchiveTooLarge as exc:
        return _error(413, "archive_too_large", str(exc))
    except (archive.ArchiveError, ProjectValidationError) as exc:
        return _error(400, "validation_error", str(exc))
    return JSONResponse(status_code=201, content=project)


@router.post("/projects/{project_id}/attachments")
async def upload_attachment(project_id: str, request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    try:
        form = await request.form()
    except Exception:
        return _error(
            400, "invalid_request", "Expected multipart form data with a file field."
        )
    try:
        upload = form.get("file")
        if upload is None or isinstance(upload, str) or not hasattr(upload, "read"):
            return _error(
                400, "validation_error", "Multipart field 'file' is required."
            )
        raw_kind = form.get("kind")
        if raw_kind is None or raw_kind == "":
            kind = "board-photo"
        elif isinstance(raw_kind, str):
            kind = raw_kind
        else:
            return _error(
                400, "validation_error", "Form field 'kind' must be a string."
            )
        try:
            content = await upload.read()
        except Exception:
            return _error(
                400, "validation_error", "Could not read the uploaded file."
            )
        filename = upload.filename or ""
        content_type = getattr(upload, "content_type", None)
    finally:
        await form.close()
    try:
        attachment, project = store.add_attachment(
            project_id,
            filename,
            content,
            content_type=content_type,
            kind=kind,
        )
    except ProjectNotFound as exc:
        return _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    except UnsupportedMediaType as exc:
        return _error(415, "unsupported_media_type", str(exc))
    except AttachmentTooLarge as exc:
        return _error(413, "attachment_too_large", str(exc))
    return JSONResponse(
        status_code=201, content={"attachment": attachment, "project": project}
    )


@router.put("/projects/{project_id}/attachments/{attachment_id}/annotations")
async def put_annotations(project_id: str, attachment_id: str, request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    payload, error = await _parse_json(request, AnnotationsRequest)
    if error is not None:
        return error
    try:
        project = store.set_annotations(
            project_id, attachment_id, payload.annotations
        )
    except ProjectNotFound as exc:
        return _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    return project


@router.get("/projects/{project_id}/assets/{filename:path}")
def get_asset(project_id: str, filename: str, request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    try:
        path, mime = store.asset_path(project_id, filename)
    except (ProjectNotFound, FileNotFoundError) as exc:
        return _error(404, "not_found", str(exc) or "Asset not found.")
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    return FileResponse(
        path=path,
        media_type=mime,
        headers={"Content-Disposition": f'inline; filename="{path.name}"'},
    )


@router.get("/projects/{project_id}/chat")
def get_chat(project_id: str, request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    try:
        messages = store.get_chat(project_id)
    except ProjectNotFound as exc:
        return _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    return {"messages": messages}


@router.put("/projects/{project_id}/chat")
async def put_chat(project_id: str, request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    payload, error = await _parse_json(request, ChatRequest)
    if error is not None:
        return error
    try:
        messages = store.save_chat(project_id, payload.messages)
    except ProjectNotFound as exc:
        return _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    return {"messages": messages}


@router.get("/projects/{project_id:path}/archive.zip")
def export_archive(project_id: str, request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    try:
        data = store.export_archive(project_id)
    except ProjectNotFound as exc:
        return _error(404, "not_found", str(exc))
    except (ProjectValidationError, archive.ArchiveError) as exc:
        return _error(400, "validation_error", str(exc))
    filename = f"{project_id}-kassiter.zip"
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# Path converters on the next two routes catch encoded slashes so traversal
# attempts reach validation and return JSON errors. They stay after the more
# specific routes above so those match first.
@router.put("/projects/{project_id:path}")
async def save_project(project_id: str, request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    payload, error = await _parse_json(request, SaveProjectRequest)
    if error is not None:
        return error
    try:
        saved = store.save_project(
            project_id, payload.project, payload.expected_revision
        )
    except ProjectNotFound as exc:
        return _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    except ProjectConflict as exc:
        return _error(409, "conflict", str(exc), project=exc.current)
    return saved


@router.get("/projects/{project_id:path}")
def get_project(project_id: str, request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    try:
        project = store.get_project(project_id)
    except ProjectNotFound as exc:
        return _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    return project
