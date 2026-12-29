"""HTTP API for board mechanics, enclosure export, casing import and review."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from . import mechanical
from .api_projects import _error, _get_store
from .store import ProjectConflict, ProjectNotFound, ProjectValidationError

router = APIRouter(prefix="/api")

_FILENAME_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")
_INT_RE = re.compile(r"^[0-9]+$")
MAX_REVIEW_BODY_BYTES = 64 * 1024


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", "Z"
    )


def _download_filename(project_id: Any, suffix: str) -> str:
    safe = _FILENAME_UNSAFE.sub("-", str(project_id)).strip(".-")
    safe = safe[:64].rstrip(".-") or "project"
    return f"{safe}-{suffix}"


def _options_from_query(request: Request) -> tuple[dict[str, float] | None, JSONResponse | None]:
    raw: dict[str, float] = {}
    for key in request.query_params.keys():
        if key not in mechanical.OPTION_LIMITS:
            return None, _error(
                400, "validation_error", f"Unknown enclosure option: {key!r}."
            )
        values = request.query_params.getlist(key)
        if len(values) > 1:
            return None, _error(
                400, "validation_error", f"Enclosure option {key!r} is repeated."
            )
        try:
            raw[key] = float(values[0])
        except (TypeError, ValueError):
            return None, _error(
                400, "validation_error", f"Enclosure option {key!r} must be a number."
            )
    try:
        return mechanical.resolve_options(raw), None
    except mechanical.MechanicalValidationError as exc:
        return None, _error(400, "validation_error", str(exc))


def _parse_expected_revision(value: Any) -> tuple[int | None, JSONResponse | None]:
    if value is None:
        return None, _error(
            400,
            "validation_error",
            "expected_revision is required for casing import.",
        )
    if isinstance(value, bool):
        return None, _error(400, "validation_error", "expected_revision must be an integer.")
    if isinstance(value, int):
        if value < 0:
            return None, _error(400, "validation_error", "expected_revision must be non-negative.")
        return value, None
    if isinstance(value, str) and _INT_RE.fullmatch(value.strip()):
        return int(value.strip()), None
    return None, _error(400, "validation_error", "expected_revision must be an integer.")


def _decode_json_bytes(raw: bytes) -> Any:
    if not raw:
        raise mechanical.CasingJsonError("Casing package is empty.")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise mechanical.CasingJsonError("Casing package must be UTF-8 JSON.") from exc
    if not text.strip():
        raise mechanical.CasingJsonError("Casing package is empty.")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise mechanical.CasingJsonError("Casing package must be valid JSON.") from exc
    except RecursionError as exc:
        raise mechanical.CasingJsonError("Casing package is nested too deeply.") from exc


@router.get("/projects/{project_id:path}/mechanical")
def get_mechanical(project_id: str, request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    try:
        project = store.get_project(project_id)
    except ProjectNotFound as exc:
        return _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    board = mechanical.derive_board(project)
    spec = mechanical.enclosure_spec(board)
    return {
        "project_id": project.get("id", project_id),
        "revision": project.get("revision"),
        "board": board,
        "options": spec["options"],
        "enclosure": {
            "options": spec["options"],
            "outer": spec["outer"],
            "inner": spec["inner"],
            "wall_mm": spec["wall_mm"],
            "floor_mm": spec["floor_mm"],
            "lid_mm": spec["lid_mm"],
            "standoffs": spec["standoffs"],
            "openings": spec["openings"],
        },
        "casing": project.get("mechanical"),
    }


@router.get("/projects/{project_id:path}/mechanical/enclosure.replicator.json")
def download_enclosure(project_id: str, request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    options, error = _options_from_query(request)
    if error is not None:
        return error
    try:
        project = store.get_project(project_id)
    except ProjectNotFound as exc:
        return _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    try:
        program = mechanical.build_enclosure(project, options)
    except mechanical.MechanicalValidationError as exc:
        return _error(400, "validation_error", str(exc))
    filename = _download_filename(project_id, "enclosure.replicator.json")
    return JSONResponse(
        content=program,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/projects/{project_id:path}/mechanical/enclosure/check")
def check_enclosure(project_id: str, request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    options, error = _options_from_query(request)
    if error is not None:
        return error
    try:
        project = store.get_project(project_id)
    except ProjectNotFound as exc:
        return _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    try:
        program = mechanical.build_enclosure(project, options)
    except mechanical.MechanicalValidationError as exc:
        return _error(400, "validation_error", str(exc))
    result = mechanical.check_program_with_replicator(program)
    return {
        "options": options,
        "program": program,
        "available": result["available"],
        "ok": result["ok"],
        "warning": result["warning"],
        "check": result["check"],
        "print_report": result["print_report"],
    }


@router.post("/projects/{project_id:path}/mechanical/import")
async def import_casing(project_id: str, request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    content_type = request.headers.get("content-type", "")
    package_value: Any
    expected_raw: Any
    if "multipart/form-data" in content_type.lower():
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                length = int(content_length)
            except ValueError:
                length = None
            if length is not None and length > mechanical.MAX_CASING_JSON_BYTES + 1024 * 1024:
                return _error(
                    413,
                    "casing_too_large",
                    f"Upload request exceeds the casing package limit of {mechanical.MAX_CASING_BYTES} bytes.",
                )
        try:
            form = await request.form()
        except Exception:
            return _error(
                400,
                "invalid_request",
                "Expected multipart form data with a file field.",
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
            raw_expected = form.get("expected_revision")
            if raw_expected == "":
                raw_expected = None
            if raw_expected is not None and not isinstance(raw_expected, str):
                return _error(
                    400, "validation_error", "expected_revision must be an integer."
                )
            try:
                data = await upload.read(mechanical.MAX_CASING_BYTES + 1)
            except Exception:
                return _error(
                    400,
                    "validation_error",
                    "Could not read the uploaded casing package.",
                )
        finally:
            await form.close()
        if len(data) > mechanical.MAX_CASING_BYTES:
            return _error(
                413,
                "casing_too_large",
                f"Casing package exceeds the size limit of {mechanical.MAX_CASING_BYTES} bytes.",
            )
        if raw_expected is None:
            raw_expected = request.query_params.get("expected_revision")
        expected_revision, error = _parse_expected_revision(raw_expected)
        if error is not None:
            return error
        try:
            package_value = _decode_json_bytes(data)
        except mechanical.CasingJsonError as exc:
            return _error(400, "invalid_json", str(exc))
    else:
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                length = int(content_length)
            except ValueError:
                length = None
            if length is not None and length > mechanical.MAX_CASING_JSON_BYTES:
                return _error(
                    413,
                    "casing_too_large",
                    f"Casing package exceeds the size limit of {mechanical.MAX_CASING_BYTES} bytes.",
                )
        raw = await request.body()
        if len(raw) > mechanical.MAX_CASING_JSON_BYTES:
            return _error(
                413,
                "casing_too_large",
                f"Casing package exceeds the size limit of {mechanical.MAX_CASING_BYTES} bytes.",
            )
        try:
            payload = _decode_json_bytes(raw)
        except mechanical.CasingJsonError as exc:
            return _error(400, "invalid_json", str(exc))
        if not isinstance(payload, dict):
            return _error(
                400, "validation_error", "Casing package must be a JSON object."
            )
        if "package" in payload and set(payload.keys()) <= {"package", "expected_revision"}:
            package_value = payload["package"]
            raw_expected = payload.get("expected_revision")
            if raw_expected is None:
                raw_expected = request.query_params.get("expected_revision")
        else:
            package_value = payload
            raw_expected = request.query_params.get("expected_revision")
        expected_revision, error = _parse_expected_revision(raw_expected)
        if error is not None:
            return error
        try:
            package_size = mechanical.package_json_size(package_value)
        except mechanical.CasingValidationError as exc:
            return _error(400, "validation_error", str(exc))
        if package_size > mechanical.MAX_CASING_BYTES:
            return _error(
                413,
                "casing_too_large",
                f"Casing package exceeds the size limit of {mechanical.MAX_CASING_BYTES} bytes.",
            )
    try:
        package = mechanical.validate_casing_package(package_value)
    except mechanical.CasingValidationError as exc:
        return _error(400, "validation_error", str(exc))
    if mechanical.package_json_size(package) > mechanical.MAX_CASING_BYTES:
        return _error(
            413,
            "casing_too_large",
            f"Casing package exceeds the size limit of {mechanical.MAX_CASING_BYTES} bytes.",
        )
    try:
        project = store.get_project(project_id)
    except ProjectNotFound as exc:
        return _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    review = mechanical.review_casing(project, package)
    record = {
        "format": mechanical.CASING_FORMAT,
        "version": mechanical.CASING_VERSION,
        "imported_at": _utc_now(),
        "package": package,
        "review": review,
    }
    try:
        updated = store.set_mechanical(project_id, record, expected_revision)
    except ProjectNotFound as exc:
        return _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    except ProjectConflict as exc:
        return _error(409, "conflict", str(exc), project=exc.current)
    return {"project": updated, "review": review}


@router.post("/projects/{project_id:path}/mechanical/review")
async def review_casing(project_id: str, request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    raw = await request.body()
    expected_revision: int | None = None
    if raw.strip():
        if len(raw) > MAX_REVIEW_BODY_BYTES:
            return _error(
                413,
                "request_too_large",
                "Review request body is too large.",
            )
        try:
            payload = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return _error(400, "invalid_json", "Request body must be valid JSON.")
        if not isinstance(payload, dict):
            return _error(400, "validation_error", "Request body must be an object.")
        extra = sorted(set(payload) - {"expected_revision"})
        if extra:
            return _error(
                400,
                "validation_error",
                f"Unknown request field(s): {', '.join(extra)}.",
            )
        if "expected_revision" in payload:
            value = payload["expected_revision"]
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                return _error(
                    400, "validation_error", "expected_revision must be an integer."
                )
            expected_revision = value
    try:
        project = store.get_project(project_id)
    except ProjectNotFound as exc:
        return _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    if expected_revision is not None and expected_revision != project.get("revision"):
        return _error(
            409,
            "conflict",
            "Project was modified by another change.",
            project=project,
        )
    record = project.get("mechanical")
    if not isinstance(record, dict) or not isinstance(record.get("package"), dict):
        return _error(
            404, "not_found", "No casing package is stored for this project."
        )
    try:
        package = mechanical.validate_casing_package(record["package"])
    except mechanical.CasingValidationError as exc:
        return _error(400, "validation_error", str(exc))
    review = mechanical.review_casing(project, package)
    if review == record.get("review"):
        updated = project
    else:
        new_record = {
            "format": mechanical.CASING_FORMAT,
            "version": mechanical.CASING_VERSION,
            "imported_at": record.get("imported_at", _utc_now()),
            "package": package,
            "review": review,
        }
        try:
            updated = store.set_mechanical(project_id, new_record)
        except ProjectNotFound as exc:
            return _error(404, "not_found", str(exc))
        except ProjectValidationError as exc:
            return _error(400, "validation_error", str(exc))
    return {"project": updated, "review": review}
