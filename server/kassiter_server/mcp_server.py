"""Stateless read-only MCP endpoint for Kassiter over Streamable HTTP.

The endpoint answers JSON-RPC 2.0 on POST /mcp. It has no sessions, no
authentication and no write tools; every project tool reads the saved
project document through the existing store and never saves it.
"""

from __future__ import annotations

import json
from typing import Any, Callable

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from . import __version__
from .boards import BOARD_TEMPLATES
from .build_steps import PART_CATALOG, build_steps as build_steps_for_project
from .circuit import analyze_project
from .fabrication import render_bom_csv
from .modules import MODULES, pin_label
from .store import ProjectNotFound, ProjectStore, ProjectValidationError

router = APIRouter()

DEFAULT_PROTOCOL_VERSION = "2025-06-18"


class ToolError(Exception):
    """A tool call failed in a way the client sees as isError true."""


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def _require_store(store: ProjectStore | None) -> ProjectStore:
    if store is None:
        raise ToolError("Project store is not available.")
    return store


def _require_project(
    arguments: dict[str, Any], store: ProjectStore | None
) -> dict[str, Any]:
    project_id = arguments.get("project_id")
    if not isinstance(project_id, str) or not project_id:
        raise ToolError("Missing required string argument: project_id.")
    active_store = _require_store(store)
    try:
        return active_store.get_project(project_id)
    except ProjectNotFound as exc:
        raise ToolError(f"Project not found: {project_id}") from exc
    except ProjectValidationError as exc:
        raise ToolError(f"Project could not be read: {exc}") from exc


def _pin_use(template: dict[str, Any], pin: str) -> str:
    if pin in template["supply_pins"]:
        return "supply"
    if pin in template["gnd_pins"]:
        return "gnd"
    if pin in template["output_pins"]:
        return "gpio"
    if pin in template["input_pins"]:
        return "input"
    if pin in template["reserved_pins"]:
        return "reserved"
    return "other"


def _tool_list_boards(arguments: dict[str, Any], store: ProjectStore | None) -> str:
    boards: list[dict[str, Any]] = []
    for template in BOARD_TEMPLATES.values():
        top = set(template["top_pins"])
        bottom = set(template["bottom_pins"])
        pins: list[dict[str, Any]] = []
        for pin in template["pins"]:
            entry: dict[str, Any] = {"name": pin, "use": _pin_use(template, pin)}
            if pin in top:
                entry["side"] = "top"
            elif pin in bottom:
                entry["side"] = "bottom"
            pins.append(entry)
        boards.append(
            {
                "template": template["id"],
                "name": template["name"],
                "logic_v": template["logic_v"],
                "supplies": [
                    {
                        "pin": pin,
                        "voltage": float(supply["voltage"]),
                        "resistance": float(supply["resistance"]),
                    }
                    for pin, supply in template["supply_pins"].items()
                ],
                "pins": pins,
            }
        )
    return _json(boards)


def _tool_list_parts(arguments: dict[str, Any], store: ProjectStore | None) -> str:
    return _json({"parts": PART_CATALOG})


def _tool_list_modules(arguments: dict[str, Any], store: ProjectStore | None) -> str:
    modules: list[dict[str, Any]] = []
    for module in MODULES.values():
        modules.append(
            {
                "id": module["id"],
                "name": module["name"],
                "short_name": module["short_name"],
                "category": module["category"],
                "interface": module["interface"],
                "summary": module["summary"],
                "width_mm": module["width_mm"],
                "height_mm": module["height_mm"],
                "thickness_mm": module["thickness_mm"],
                "pcb_color": module["pcb_color"],
                "logic_v": module["logic_v"],
                "inputs_5v_tolerant": module["inputs_5v_tolerant"],
                "supply": dict(module["supply"]),
                "current_ma": module.get("current_ma"),
                "pins": [
                    {
                        "name": pin["name"],
                        "label": pin_label(pin),
                        "use": pin["use"],
                        "role": pin["role"],
                        "x_mm": pin["x_mm"],
                        "y_mm": pin["y_mm"],
                    }
                    for pin in module["pins"]
                ],
                "source": module["source"],
                "source_urls": list(module["source_urls"]),
                "notes": list(module.get("notes") or []),
            }
        )
    return _json({"modules": modules})


def _tool_list_projects(
    arguments: dict[str, Any], store: ProjectStore | None
) -> str:
    active_store = _require_store(store)
    try:
        summaries = active_store.list_projects()
    except ProjectValidationError as exc:
        raise ToolError(f"Projects could not be read: {exc}") from exc
    projects = [
        {
            "id": item.get("id"),
            "name": item.get("name"),
            "mode": item.get("mode"),
            "revision": item.get("revision"),
            "updated_at": item.get("updated_at"),
        }
        for item in summaries
    ]
    return _json({"projects": projects})


def _tool_read_project(
    arguments: dict[str, Any], store: ProjectStore | None
) -> str:
    return _json(_require_project(arguments, store))


def _tool_check_circuit(
    arguments: dict[str, Any], store: ProjectStore | None
) -> str:
    project = _require_project(arguments, store)
    analysis = analyze_project(project)
    nets = [
        {"id": net.get("id"), "label": net.get("label"), "kind": net.get("kind")}
        for net in analysis.get("nets", [])
        if isinstance(net, dict)
    ]
    payload = {
        "status": analysis.get("status"),
        "powered": analysis.get("powered"),
        "warnings": analysis.get("warnings", []),
        "nets": nets,
        "supply": analysis.get("supply", {}),
        "resistors": analysis.get("resistors", []),
        "leds": analysis.get("leds", []),
        "buttons": analysis.get("buttons", []),
        "capacitors": analysis.get("capacitors", []),
        "diodes": analysis.get("diodes", []),
        "buzzers": analysis.get("buzzers", []),
        "modules": analysis.get("modules", []),
        "probes": analysis.get("probes", []),
    }
    return _json(payload)


def _tool_build_steps(
    arguments: dict[str, Any], store: ProjectStore | None
) -> str:
    return _json(build_steps_for_project(_require_project(arguments, store)))


def _tool_bom_csv(arguments: dict[str, Any], store: ProjectStore | None) -> str:
    return render_bom_csv(_require_project(arguments, store))


_EMPTY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {},
}

_PROJECT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "project_id": {
            "type": "string",
            "description": "Saved project id.",
        }
    },
    "required": ["project_id"],
}

_TOOL_HANDLERS: dict[
    str, Callable[[dict[str, Any], ProjectStore | None], str]
] = {
    "list_boards": _tool_list_boards,
    "list_parts": _tool_list_parts,
    "list_modules": _tool_list_modules,
    "list_projects": _tool_list_projects,
    "read_project": _tool_read_project,
    "check_circuit": _tool_check_circuit,
    "build_steps": _tool_build_steps,
    "bom_csv": _tool_bom_csv,
}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "list_boards",
        "description": (
            "List the board templates Kassiter supports: name, template id, "
            "logic voltage, supplies and every pin with its use."
        ),
        "inputSchema": _EMPTY_SCHEMA,
    },
    {
        "name": "list_parts",
        "description": (
            "List the supported part kinds with their pins, fields, choices "
            "and draft defaults."
        ),
        "inputSchema": _EMPTY_SCHEMA,
    },
    {
        "name": "list_modules",
        "description": (
            "List the bench modules Kassiter supports: id, name, category, "
            "interface, supply range, logic voltage, size, summary, source and "
            "every pin with its use."
        ),
        "inputSchema": _EMPTY_SCHEMA,
    },
    {
        "name": "list_projects",
        "description": "List saved projects: id, name, mode, revision and updated_at.",
        "inputSchema": _EMPTY_SCHEMA,
    },
    {
        "name": "read_project",
        "description": "Read one saved project document by project_id.",
        "inputSchema": _PROJECT_SCHEMA,
    },
    {
        "name": "check_circuit",
        "description": (
            "Run the DC solver on a saved project and return status, warnings, "
            "nets, supply, part readings and probes. Read-only."
        ),
        "inputSchema": _PROJECT_SCHEMA,
    },
    {
        "name": "build_steps",
        "description": (
            "Return the guided build steps JSON for a saved project: board, "
            "counts, solver checks and ordered parts and wires."
        ),
        "inputSchema": _PROJECT_SCHEMA,
    },
    {
        "name": "bom_csv",
        "description": "Return the BOM CSV text for a saved project.",
        "inputSchema": _PROJECT_SCHEMA,
    },
]


def _result(msg_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _error_body(msg_id: Any, code: int, message: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": code, "message": message},
    }


def _call_tool(
    name: str, arguments: dict[str, Any], store: ProjectStore | None
) -> dict[str, Any]:
    handler = _TOOL_HANDLERS[name]
    try:
        text = handler(arguments, store)
    except ToolError as exc:
        return {
            "content": [{"type": "text", "text": str(exc)}],
            "isError": True,
        }
    return {
        "content": [{"type": "text", "text": text}],
        "isError": False,
    }


@router.post("/mcp")
async def mcp_endpoint(request: Request):
    raw = await request.body()
    try:
        message = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JSONResponse(
            status_code=400,
            content=_error_body(None, -32700, "Parse error"),
        )
    if not isinstance(message, dict):
        return JSONResponse(
            status_code=400,
            content=_error_body(None, -32600, "Invalid Request"),
        )
    msg_id = message.get("id")
    if "id" in message and not isinstance(msg_id, (str, int, float, type(None))):
        return JSONResponse(
            status_code=400,
            content=_error_body(None, -32600, "Invalid Request"),
        )
    if message.get("jsonrpc") != "2.0" or not isinstance(
        message.get("method"), str
    ):
        return JSONResponse(
            status_code=400,
            content=_error_body(msg_id, -32600, "Invalid Request"),
        )
    if "id" not in message:
        # Any JSON-RPC notification gets an empty 202 response.
        return Response(status_code=202)

    method = message["method"]
    params = message.get("params")
    if method == "initialize":
        client_version = (
            params.get("protocolVersion") if isinstance(params, dict) else None
        )
        protocol_version = (
            client_version
            if isinstance(client_version, str)
            else DEFAULT_PROTOCOL_VERSION
        )
        return JSONResponse(
            content=_result(
                msg_id,
                {
                    "protocolVersion": protocol_version,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "kassiter", "version": __version__},
                },
            )
        )
    if method == "ping":
        return JSONResponse(content=_result(msg_id, {}))
    if method == "tools/list":
        return JSONResponse(content=_result(msg_id, {"tools": TOOLS}))
    if method == "tools/call":
        if not isinstance(params, dict) or not isinstance(params.get("name"), str):
            return JSONResponse(
                content=_error_body(
                    msg_id, -32602, "Invalid params: tool name is required."
                )
            )
        name = params["name"]
        if name not in _TOOL_HANDLERS:
            return JSONResponse(
                content=_error_body(msg_id, -32602, f"Unknown tool: {name}")
            )
        arguments = params.get("arguments", {})
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            return JSONResponse(
                content=_result(
                    msg_id,
                    {
                        "content": [
                            {
                                "type": "text",
                                "text": "Arguments must be a JSON object.",
                            }
                        ],
                        "isError": True,
                    },
                )
            )
        store = getattr(request.app.state, "store", None)
        return JSONResponse(
            content=_result(msg_id, _call_tool(name, arguments, store))
        )
    return JSONResponse(
        content=_error_body(msg_id, -32601, f"Method not found: {method}")
    )
