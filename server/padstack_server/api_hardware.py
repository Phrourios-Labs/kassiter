"""HTTP API for the serial hardware probe."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool

from .api_projects import _error, _get_store, _parse_json
from .hardware import (
    DEFAULT_BAUD,
    DEFAULT_TIMEOUT_MS,
    HardwareError,
    InvalidPortError,
    PortNotFoundError,
    ProbeProtocolError,
    ProbeTimeoutError,
    PyserialUnavailableError,
    SerialIOError,
    SerialOpenError,
    HardwareValidationError,
    ports_payload,
    probe_project,
)
from .store import ProjectNotFound, ProjectValidationError

router = APIRouter(prefix="/api")


class ProbeBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    project_id: str
    port: str
    baud: int = DEFAULT_BAUD
    timeout_ms: int = DEFAULT_TIMEOUT_MS


@router.get("/hardware/ports")
def list_hardware_ports(include_legacy: bool = False):
    return ports_payload(include_legacy=include_legacy)


@router.post("/hardware/probe")
async def probe_hardware(request: Request):
    store = _get_store(request)
    if isinstance(store, JSONResponse):
        return store
    payload, error = await _parse_json(request, ProbeBody)
    if error is not None:
        return error
    try:
        project = store.get_project(payload.project_id)
    except ProjectNotFound as exc:
        return _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    try:
        return await run_in_threadpool(
            probe_project, project, payload.port, payload.baud, payload.timeout_ms
        )
    except HardwareValidationError as exc:
        return _error(400, "validation_error", str(exc))
    except InvalidPortError as exc:
        return _error(400, "invalid_port", str(exc))
    except PortNotFoundError as exc:
        return _error(404, "port_not_found", str(exc))
    except (PyserialUnavailableError, SerialOpenError) as exc:
        return _error(503, "serial_unavailable", str(exc))
    except SerialIOError as exc:
        return _error(503, "serial_error", str(exc))
    except ProbeTimeoutError as exc:
        return _error(503, "probe_timeout", str(exc))
    except ProbeProtocolError as exc:
        return _error(502, "probe_protocol_error", str(exc))
    except HardwareError as exc:
        return _error(503, "hardware_error", str(exc))
