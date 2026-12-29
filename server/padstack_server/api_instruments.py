"""HTTP API for the virtual meter."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .api_projects import _error, _validation_message
from .instruments import MeasureError, measure

router = APIRouter(prefix="/api")

MAX_MEASURE_BODY_BYTES = 2 * 1024 * 1024


class MeasureRequest(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    project: dict[str, Any]
    mode: str
    from_anchor: str | None = Field(default=None, alias="from")
    to: str | None = None
    part_id: str | None = None


@router.post("/circuit/measure")
async def circuit_measure(request: Request):
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            length = int(content_length)
        except ValueError:
            length = None
        if length is not None and length > MAX_MEASURE_BODY_BYTES:
            return _error(
                413,
                "request_too_large",
                f"Measurement request exceeds {MAX_MEASURE_BODY_BYTES} bytes.",
            )
    raw = await request.body()
    if len(raw) > MAX_MEASURE_BODY_BYTES:
        return _error(
            413,
            "request_too_large",
            f"Measurement request exceeds {MAX_MEASURE_BODY_BYTES} bytes.",
        )
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _error(400, "invalid_json", "Request body must be valid JSON.")
    try:
        body = MeasureRequest.model_validate(payload)
    except ValidationError as exc:
        return _error(400, "validation_error", _validation_message(exc))
    try:
        return measure(
            body.project,
            body.mode,
            from_anchor=body.from_anchor,
            to_anchor=body.to,
            part_id=body.part_id,
        )
    except MeasureError as exc:
        return _error(400, "validation_error", str(exc))
