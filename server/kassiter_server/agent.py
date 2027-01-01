"""Local agent runtime: bounded OpenAI-compatible tool loop for Kassiter."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol

import httpx

from . import breadboards
from .boards import BOARD_TEMPLATES
from .circuit import analyze_project
from .config import Settings
from .modules import MODULES

MAX_STEPS = 6
MAX_IMAGE_CHARS = 8_000_000
MAX_MESSAGE_CHARS = 4_000
MAX_PENDING_SESSIONS = 16

_IMAGE_RE = re.compile(r"^data:image/(png|jpeg|jpg|webp);base64,", re.IGNORECASE)

TOOL_DEFS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "read_project",
            "description": (
                "Read the current project document, parts, wires, attachments, and the latest "
                "circuit check result."
            ),
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_circuit",
            "description": (
                "Run the DC circuit check on the current project and return warnings, LED "
                "currents, resistor currents, supply current, nets, and lesson progress."
            ),
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "highlight",
            "description": (
                "Highlight one thing in the 3D bench. Use this to point at a breadboard hole, "
                "board pin, part or wire. target is anchor (e.g. uno-1:D13 or e14), part, "
                "wire, or net. Do not use it to change the project."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {"type": "string", "enum": ["anchor", "part", "wire", "net"]},
                    "id": {"type": "string"},
                    "label": {"type": "string"},
                },
                "required": ["target", "id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "focus",
            "description": (
                "Move the view hint and highlight toward a part or anchor id. "
                "level is info, work or detail."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "label": {"type": "string"},
                    "level": {"type": "string", "enum": ["info", "work", "detail"]},
                },
                "required": ["id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "request_camera_frame",
            "description": (
                "Ask the browser for one camera frame of the physical bench. Use this only when "
                "the user asks about what they are building and no image is attached."
            ),
            "parameters": {
                "type": "object",
                "properties": {"reason": {"type": "string"}},
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "annotate_photo",
            "description": (
                "Propose normalized 0..1 marks over the current photo: box, pin, arrow or text. "
                "The UI draws the marks and the user can remove them. Label each mark as "
                "observed, inferred or unknown."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "attachment_id": {"type": "string"},
                    "annotations": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "kind": {"type": "string", "enum": ["box", "pin", "arrow", "text"]},
                                "x": {"type": "number"},
                                "y": {"type": "number"},
                                "w": {"type": "number"},
                                "h": {"type": "number"},
                                "x2": {"type": "number"},
                                "y2": {"type": "number"},
                                "r": {"type": "number"},
                                "label": {"type": "string"},
                                "color": {"type": "string"},
                                "certainty": {
                                    "type": "string",
                                    "enum": ["observed", "inferred", "unknown"],
                                },
                            },
                            "required": ["kind", "x", "y"],
                        },
                    },
                },
                "required": ["annotations"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_patch",
            "description": (
                "Propose a list of project edit operations. They are NOT applied until the user "
                "clicks Apply. Use ops: add_part, move_part, remove_part, add_wire, remove_wire, "
                "set_power, set_output, swap_led_pins."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "summary": {"type": "string"},
                    "ops": {
                        "type": "array",
                        "items": {"type": "object"},
                    },
                },
                "required": ["summary", "ops"],
                "additionalProperties": False,
            },
        },
    },
]

SYSTEM_PROMPT = """You are Kassiter's local bench assistant in a local-first engineering lab.
You run on the lab's own model. You have no shell, no internet and no ability to edit the
project directly. Use tools to inspect the circuit, point at the bench and propose edits.
For any circuit change, call propose_patch; never say a change is applied before the user
approves it. Use highlight or focus with exact anchor ids (for example uno-1:D13, pico-1:GP15,
esp32-1:IO23, e14, a1) or part ids. Read the board from the project summary and use only its
pins. Pico and ESP32 pins take 3.3 V at most, so never route 5 V to them. If you need to see the physical bench or a photo and no image is attached,
call request_camera_frame. For photo marks, call annotate_photo with normalized 0..1
coordinates and a certainty of observed, inferred or unknown. Keep answers short and speakable
(plain text, no markdown headings or code fences). Lead with the action or the number.
In Learn mode, ask a guiding question and offer a hint before giving the full answer.
In Lab mode, be direct and include units (V, mA, ohm)."""


class AgentError(RuntimeError):
    """Base error for the local agent runtime."""


class AgentUnavailable(AgentError):
    """The local model endpoint failed or is unreachable."""


class AgentBadRequest(ValueError):
    """The chat request is malformed."""


class _StopForFrame(Exception):
    def __init__(self, reason: str, tool_call_id: str) -> None:
        super().__init__(reason)
        self.reason = reason
        self.tool_call_id = tool_call_id


class StoreLike(Protocol):
    def get_project(self, project_id: str) -> dict[str, Any]: ...

    def get_chat(self, project_id: str) -> list[dict[str, Any]]: ...

    def save_chat(self, project_id: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]: ...


@dataclass
class _PendingFrame:
    project_id: str
    model: str
    messages: list[dict[str, Any]]
    tool_call_id: str


@dataclass
class _ToolContext:
    project: dict[str, Any]
    circuit: dict[str, Any]
    image_present: bool
    attachment_id: str | None
    actions: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class AgentOutcome:
    reply: str
    actions: list[dict[str, Any]]
    frame_request: bool
    messages: list[dict[str, Any]]
    model: str
    session_id: str


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _validate_image(image: str | None) -> str | None:
    if image is None:
        return None
    if not isinstance(image, str) or not _IMAGE_RE.match(image):
        raise AgentBadRequest("The image must be a png, jpeg or webp data URL.")
    if len(image) > MAX_IMAGE_CHARS:
        raise AgentBadRequest("The image is too large for the local agent.")
    return image


def _extract_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
        return "\n".join(parts)
    return ""


def _is_valid_anchor(project: dict[str, Any], ident: str) -> bool:
    size = breadboards.size_for_project(project)
    if breadboards.is_grid_anchor(ident, size):
        return True
    if ":" in ident:
        board_id, _, pin = ident.partition(":")
        boards = project.get("boards")
        if isinstance(boards, list):
            for board in boards:
                if not isinstance(board, dict) or board.get("id") != board_id:
                    continue
                template = BOARD_TEMPLATES.get(board.get("template", ""))
                if template is not None and pin in template["pins"]:
                    return True
        modules = project.get("modules")
        if isinstance(modules, list):
            for module in modules:
                if not isinstance(module, dict) or module.get("id") != board_id:
                    continue
                template = MODULES.get(module.get("template", ""))
                if template is not None and any(
                    item["name"] == pin for item in template["pins"]
                ):
                    return True
    return False


def _valid_net_ids(circuit: dict[str, Any]) -> set[str]:
    nets = circuit.get("nets")
    if not isinstance(nets, list):
        return set()
    return {net.get("id") for net in nets if isinstance(net, dict) and isinstance(net.get("id"), str)}


def _normalize_marks(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    allowed_colors = {"amber", "red", "green", "blue", "teal", "copper", "good", "bad", "flux"}

    def clamp(value: Any, default: float = 0.0) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError):
            number = default
        if number != number:
            return default
        return min(1.0, max(0.0, number))

    for index, item in enumerate(raw[:24]):
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        if kind not in ("box", "pin", "arrow", "text"):
            continue
        x = clamp(item.get("x"))
        y = clamp(item.get("y"))
        label_raw = item.get("label")
        label = label_raw.strip()[:200] if isinstance(label_raw, str) and label_raw.strip() else None
        if kind == "text" and not label:
            continue
        mark_id = item.get("id")
        mark_id = (
            mark_id.strip()[:64]
            if isinstance(mark_id, str) and mark_id.strip()
            else f"agent-{uuid.uuid4().hex[:8]}-{index}"
        )
        color_raw = item.get("color")
        color: str | None = None
        if isinstance(color_raw, str) and len(color_raw) <= 32:
            if color_raw in allowed_colors or re.fullmatch(r"#[0-9a-fA-F]{3,8}", color_raw):
                color = color_raw
        certainty = item.get("certainty")
        if certainty not in ("observed", "inferred", "unknown"):
            certainty = "unknown"
        mark: dict[str, Any] = {
            "id": mark_id,
            "kind": kind,
            "x": x,
            "y": y,
            "source": "agent",
            "certainty": certainty,
        }
        if label:
            mark["label"] = label
        if color:
            mark["color"] = color
        if kind == "box":
            mark["w"] = clamp(item.get("w"), 0.1)
            mark["h"] = clamp(item.get("h"), 0.1)
        elif kind == "pin":
            try:
                radius = float(item.get("r", 0.04))
            except (TypeError, ValueError):
                radius = 0.04
            if radius != radius:
                radius = 0.04
            mark["r"] = min(0.2, max(0.005, radius))
        elif kind == "arrow":
            mark["x2"] = clamp(item.get("x2"), x)
            mark["y2"] = clamp(item.get("y2"), y)
        out.append(mark)
    return out


def _summarize_project(project: dict[str, Any], circuit: dict[str, Any], attachment_id: str | None) -> str:
    bench = project.get("bench") if isinstance(project.get("bench"), dict) else {}
    summary: dict[str, Any] = {
        "name": project.get("name"),
        "mode": project.get("mode"),
        "lesson": project.get("lesson"),
        "breadboard": breadboards.size_for_project(project),
        "bench": {
            "power": bool(bench.get("power")),
            "outputs": bench.get("outputs") if isinstance(bench.get("outputs"), dict) else {},
        },
        "boards": [
            {
                "id": board.get("id"),
                "template": board.get("template"),
                **(
                    {
                        "logic_v": BOARD_TEMPLATES[board["template"]]["logic_v"],
                        "pins": list(BOARD_TEMPLATES[board["template"]]["pins"]),
                    }
                    if board.get("template") in BOARD_TEMPLATES
                    else {}
                ),
            }
            for board in project.get("boards", [])
            if isinstance(board, dict)
        ],
        "modules": [
            {
                key: module.get(key)
                for key in ("id", "template", "position", "rotation")
                if key in module
            }
            for module in project.get("modules", [])
            if isinstance(module, dict)
        ],
        "parts": [
            {
                key: part.get(key)
                for key in ("id", "kind", "name", "value", "color", "pins", "pressed")
                if key in part
            }
            for part in project.get("parts", [])
            if isinstance(part, dict)
        ],
        "wires": [
            {key: wire.get(key) for key in ("id", "from", "to", "color") if key in wire}
            for wire in project.get("wires", [])
            if isinstance(wire, dict)
        ],
        "attachments": [
            {
                "id": att.get("id"),
                "kind": att.get("kind"),
                "annotations": len(att.get("annotations", []))
                if isinstance(att.get("annotations"), list)
                else 0,
            }
            for att in project.get("attachments", [])
            if isinstance(att, dict)
        ],
        "circuit": {
            "status": circuit.get("status"),
            "short": circuit.get("short"),
            "warnings": circuit.get("warnings", []),
            "leds": circuit.get("leds", []),
            "resistors": circuit.get("resistors", []),
            "modules": circuit.get("modules", []),
            "supply": circuit.get("supply", {}),
            "lesson": circuit.get("lesson"),
        },
    }
    if attachment_id:
        summary["current_attachment_id"] = attachment_id
    return json.dumps(summary, ensure_ascii=False)


def _request_completion(settings: Settings, payload: dict[str, Any]) -> dict[str, Any]:
    url = settings.llm_url.rstrip("/") + "/chat/completions"
    timeout = httpx.Timeout(settings.llm_timeout_s, connect=5.0)
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.post(url, json=payload)
    except httpx.HTTPError as exc:
        raise AgentUnavailable(
            f"Local model endpoint is unreachable at {settings.llm_url} ({exc.__class__.__name__})."
        ) from exc
    if response.status_code >= 400:
        raise AgentUnavailable(f"Local model returned HTTP {response.status_code}.")
    try:
        data = response.json()
        choices = data["choices"]
        message = choices[0]["message"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise AgentUnavailable("Local model returned an unexpected response.") from exc
    if not isinstance(message, dict):
        raise AgentUnavailable("Local model returned an empty message.")
    return message


def _tool_calls_of(message: dict[str, Any]) -> list[dict[str, Any]]:
    raw = message.get("tool_calls")
    if not isinstance(raw, list):
        return []
    calls: list[dict[str, Any]] = []
    for index, call in enumerate(raw):
        if not isinstance(call, dict):
            continue
        function = call.get("function")
        if not isinstance(function, dict):
            continue
        name = function.get("name")
        if not isinstance(name, str) or not name:
            continue
        call_id = call.get("id")
        if not isinstance(call_id, str) or not call_id:
            call_id = f"call_{uuid.uuid4().hex[:10]}"
        arguments = function.get("arguments", "{}")
        calls.append(
            {
                "id": call_id,
                "type": "function",
                "function": {"name": name, "arguments": arguments},
            }
        )
    return calls


def _parse_arguments(raw: Any) -> dict[str, Any] | None:
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return {}
    try:
        parsed = json.loads(text)
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _execute_tool(
    name: str,
    args: dict[str, Any],
    ctx: _ToolContext,
    call_id: str,
) -> str:
    if name == "read_project":
        return json.dumps(
            {"project": ctx.project, "circuit": ctx.circuit}, ensure_ascii=False
        )
    if name == "check_circuit":
        return json.dumps(ctx.circuit, ensure_ascii=False)
    if name == "highlight":
        target = args.get("target")
        ident = args.get("id")
        label = args.get("label")
        if target not in ("anchor", "part", "wire", "net") or not isinstance(ident, str):
            return json.dumps({"ok": False, "error": "Invalid highlight target or id."})
        valid = False
        if target == "anchor":
            valid = _is_valid_anchor(ctx.project, ident)
        elif target == "part":
            valid = any(
                isinstance(part, dict) and part.get("id") == ident
                for part in ctx.project.get("parts", [])
            )
        elif target == "wire":
            valid = any(
                isinstance(wire, dict) and wire.get("id") == ident
                for wire in ctx.project.get("wires", [])
            )
        elif target == "net":
            valid = ident in _valid_net_ids(ctx.circuit)
        if not valid:
            return json.dumps({"ok": False, "error": f"{target} {ident} not found in the project."})
        action: dict[str, Any] = {"type": "highlight", "target": target, "id": ident}
        if isinstance(label, str) and label.strip():
            action["label"] = label.strip()[:120]
        ctx.actions.append(action)
        return json.dumps({"ok": True, "highlighted": action})
    if name == "focus":
        ident = args.get("id")
        if not isinstance(ident, str) or not ident:
            return json.dumps({"ok": False, "error": "focus needs an id."})
        valid = (
            _is_valid_anchor(ctx.project, ident)
            or any(
                isinstance(part, dict) and part.get("id") == ident
                for part in ctx.project.get("parts", [])
            )
            or any(
                isinstance(wire, dict) and wire.get("id") == ident
                for wire in ctx.project.get("wires", [])
            )
        )
        if not valid:
            return json.dumps({"ok": False, "error": f"{ident} is not a part, wire or anchor."})
        action = {"type": "focus", "id": ident}
        label = args.get("label")
        if isinstance(label, str) and label.strip():
            action["label"] = label.strip()[:120]
        level = args.get("level")
        if level in ("info", "work", "detail"):
            action["level"] = level
        ctx.actions.append(action)
        return json.dumps({"ok": True, "focus": action})
    if name == "request_camera_frame":
        if ctx.image_present:
            return (
                "A camera frame is already attached to this turn. Use it. Ask the user for "
                "another frame if you need a different view."
            )
        reason = args.get("reason")
        text = reason.strip()[:200] if isinstance(reason, str) and reason.strip() else ""
        raise _StopForFrame(text, call_id)
    if name == "annotate_photo":
        attachment_id = args.get("attachment_id")
        if not isinstance(attachment_id, str) or not attachment_id:
            attachment_id = ctx.attachment_id
        attachments = [
            att
            for att in ctx.project.get("attachments", [])
            if isinstance(att, dict) and att.get("id") == attachment_id
        ]
        if not attachments:
            return json.dumps(
                {
                    "ok": False,
                    "error": "Unknown attachment_id. Ask the user to upload or select a photo first.",
                }
            )
        marks = _normalize_marks(args.get("annotations"))
        if not marks:
            return json.dumps({"ok": False, "error": "No valid annotations were supplied."})
        ctx.actions.append(
            {
                "type": "annotate_photo",
                "attachment_id": attachment_id,
                "annotations": marks,
            }
        )
        return json.dumps({"ok": True, "queued": len(marks), "attachment_id": attachment_id})
    if name == "propose_patch":
        summary = args.get("summary")
        ops = args.get("ops")
        if not isinstance(summary, str) or not summary.strip():
            return json.dumps({"ok": False, "error": "propose_patch needs a summary."})
        if not isinstance(ops, list) or not ops or len(ops) > 30:
            return json.dumps({"ok": False, "error": "propose_patch needs 1 to 30 ops."})
        if any(not isinstance(op, dict) or not isinstance(op.get("op"), str) for op in ops):
            return json.dumps({"ok": False, "error": "Each op must be an object with an op field."})
        action = {"type": "propose_patch", "summary": summary.strip()[:300], "ops": ops}
        ctx.actions.append(action)
        return (
            "The patch is shown to the user for approval. It is not applied until the user "
            "clicks Apply."
        )
    return json.dumps({"ok": False, "error": f"Unknown tool {name}."})


class AgentRuntime:
    """Bounded tool loop with per-app pending camera-frame sessions."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._pending: dict[str, _PendingFrame] = {}

    def _remember_pending(self, session_id: str, pending: _PendingFrame) -> None:
        if len(self._pending) >= MAX_PENDING_SESSIONS:
            first = next(iter(self._pending))
            self._pending.pop(first, None)
        self._pending[session_id] = pending

    def chat(
        self,
        store: StoreLike,
        *,
        project_id: str,
        message: str = "",
        session_id: str | None = None,
        image: str | None = None,
        resume_frame: bool = False,
        attachment_id: str | None = None,
    ) -> AgentOutcome:
        if not isinstance(project_id, str) or not project_id:
            raise AgentBadRequest("project_id is required.")
        if not isinstance(message, str):
            raise AgentBadRequest("message must be text.")
        message = message.strip()
        if len(message) > MAX_MESSAGE_CHARS:
            raise AgentBadRequest("message is too long.")
        image = _validate_image(image)
        if attachment_id is not None and not isinstance(attachment_id, str):
            raise AgentBadRequest("attachment_id must be text.")
        session = session_id if isinstance(session_id, str) and session_id else uuid.uuid4().hex

        project = store.get_project(project_id)
        if not isinstance(project, dict):
            raise AgentBadRequest("Project document is invalid.")
        circuit = analyze_project(project)
        if resume_frame and not image:
            raise AgentBadRequest("resume_frame requires an attached image.")
        if not message and not image and not resume_frame:
            raise AgentBadRequest("message or image is required.")
        if attachment_id:
            known = any(
                isinstance(att, dict) and att.get("id") == attachment_id
                for att in project.get("attachments", [])
            )
            if not known:
                raise AgentBadRequest("attachment_id is not in this project.")

        visible: list[dict[str, Any]] = []
        raw_chat = store.get_chat(project_id)
        if isinstance(raw_chat, list):
            for item in raw_chat:
                if isinstance(item, dict) and item.get("role") in ("user", "assistant"):
                    visible.append(
                        {
                            "role": item.get("role"),
                            "content": str(item.get("content", "")),
                            "created_at": str(item.get("created_at") or _utc_now()),
                        }
                    )
        if message:
            visible.append({"role": "user", "content": message, "created_at": _utc_now()})

        actions: list[dict[str, Any]] = []
        ctx = _ToolContext(
            project=project,
            circuit=circuit,
            image_present=bool(image),
            attachment_id=attachment_id,
            actions=actions,
        )
        model = self.settings.vision_model if image else self.settings.agent_model
        system = {
            "role": "system",
            "content": SYSTEM_PROMPT
            + "\nCurrent project summary:\n"
            + _summarize_project(project, circuit, attachment_id),
        }

        pending = self._pending.pop(session, None) if resume_frame else None
        if resume_frame and pending is not None and pending.project_id == project_id:
            working = list(pending.messages)
            model = self.settings.vision_model
            working.append(
                {
                    "role": "tool",
                    "tool_call_id": pending.tool_call_id,
                    "content": "No frame was attached before. The camera frame is attached below.",
                }
            )
            working.append(
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": message
                            or "This is the camera frame of my physical bench. Continue and answer.",
                        },
                        {"type": "image_url", "image_url": {"url": image}},
                    ],
                }
            )
        else:
            history: list[dict[str, Any]] = []
            for item in visible[-12:]:
                if item["role"] == "user" and item["content"] == message and item is visible[-1]:
                    continue
                history.append({"role": item["role"], "content": item["content"]})
            working = [system, *history]
            if image:
                working.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": message
                                or "This is the camera frame of my physical bench. Inspect it.",
                            },
                            {"type": "image_url", "image_url": {"url": image}},
                        ],
                    }
                )
            elif message:
                working.append({"role": "user", "content": message})
            else:
                raise AgentBadRequest("message or image is required.")

        reply = ""
        frame_request = False

        for _ in range(MAX_STEPS):
            payload: dict[str, Any] = {
                "model": model,
                "messages": working,
                "tools": TOOL_DEFS,
                "tool_choice": "auto",
                "temperature": 0.2,
                "stream": False,
                "max_tokens": 1200,
            }
            assistant = _request_completion(self.settings, payload)
            content = _extract_content(assistant.get("content")).strip()
            calls = _tool_calls_of(assistant)
            if not calls:
                reply = content
                break

            working.append({"role": "assistant", "content": content, "tool_calls": calls})
            stopped = False
            for index, call in enumerate(calls):
                function = call["function"]
                name = function["name"]
                parsed = _parse_arguments(function.get("arguments"))
                if parsed is None:
                    result = json.dumps({"ok": False, "error": "Tool arguments were not valid JSON."})
                    working.append(
                        {"role": "tool", "tool_call_id": call["id"], "content": result}
                    )
                    continue
                try:
                    result = _execute_tool(name, parsed, ctx, call["id"])
                    working.append(
                        {"role": "tool", "tool_call_id": call["id"], "content": result}
                    )
                except _StopForFrame as stop:
                    for rest in calls[index + 1 :]:
                        working.append(
                            {
                                "role": "tool",
                                "tool_call_id": rest["id"],
                                "content": "Cancelled while waiting for a camera frame.",
                            }
                        )
                    self._remember_pending(
                        session,
                        _PendingFrame(
                            project_id=project_id,
                            model=model,
                            messages=working,
                            tool_call_id=stop.tool_call_id,
                        ),
                    )
                    reply = (
                        stop.reason
                        or "Please show me the bench with the camera and send the frame."
                    )
                    frame_request = True
                    stopped = True
                    break
            if stopped:
                break
        else:
            reply = content or "I reached the tool limit before finishing. Ask me to continue."

        if not reply:
            reply = "I could not produce an answer for that request."
        reply = reply[:8000]
        if frame_request:
            # The assistant question is part of the visible transcript.
            visible.append({"role": "assistant", "content": reply, "created_at": _utc_now()})
            saved = store.save_chat(project_id, visible)
            return AgentOutcome(
                reply=reply,
                actions=actions,
                frame_request=True,
                messages=saved if isinstance(saved, list) else visible,
                model=model,
                session_id=session,
            )

        visible.append({"role": "assistant", "content": reply, "created_at": _utc_now()})
        saved = store.save_chat(project_id, visible)
        return AgentOutcome(
            reply=reply,
            actions=actions,
            frame_request=False,
            messages=saved if isinstance(saved, list) else visible,
            model=model,
            session_id=session,
        )
