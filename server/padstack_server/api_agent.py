"""HTTP routes for the local agent and speech services."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, ValidationError
from starlette.concurrency import run_in_threadpool

from .agent import AgentBadRequest, AgentRuntime, AgentUnavailable
from .config import Settings
from .store import ProjectNotFound, ProjectValidationError
from .voice import VoiceBadAudio, VoiceError, VoiceUnavailable, synthesize_speech, transcribe_wav

router = APIRouter(prefix="/api")

MAX_AUDIO_BYTES = 25 * 1024 * 1024


class ChatBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    project_id: str
    message: str = ""
    session_id: str | None = None
    image: str | None = None
    resume_frame: bool = False
    attachment_id: str | None = None


class SpeakBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    text: str
    voice: str | None = None
    speed: float | None = None


def _error(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"error": code, "message": message})


def _settings(request: Request) -> Settings:
    settings = getattr(request.app.state, "settings", None)
    return settings if isinstance(settings, Settings) else Settings.from_env()


def _runtime(request: Request) -> AgentRuntime:
    runtime = getattr(request.app.state, "agent_runtime", None)
    if not isinstance(runtime, AgentRuntime):
        runtime = AgentRuntime(_settings(request))
        request.app.state.agent_runtime = runtime
    return runtime


def _store(request: Request) -> Any | None:
    return getattr(request.app.state, "store", None)


async def _parse_json(request: Request, model: type[BaseModel]) -> tuple[Any | None, JSONResponse | None]:
    raw = await request.body()
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None, _error(400, "invalid_json", "Request body must be valid JSON.")
    try:
        return model.model_validate(payload), None
    except ValidationError as exc:
        errors = exc.errors()
        message = "Invalid request body."
        if errors:
            first = errors[0]
            loc = ".".join(str(part) for part in first.get("loc", ()))
            message = f"{loc}: {first.get('msg', message)}" if loc else str(first.get("msg", message))
        return None, _error(400, "validation_error", message)


@router.post("/agent/chat")
async def agent_chat(request: Request):
    store = _store(request)
    if store is None:
        return _error(503, "store_unavailable", "Project store is not available.")
    body, error = await _parse_json(request, ChatBody)
    if error is not None:
        return error
    try:
        outcome = await run_in_threadpool(
            _runtime(request).chat,
            store,
            project_id=body.project_id,
            message=body.message,
            session_id=body.session_id,
            image=body.image,
            resume_frame=body.resume_frame,
            attachment_id=body.attachment_id,
        )
    except ProjectNotFound as exc:
        return _error(404, "not_found", str(exc))
    except ProjectValidationError as exc:
        return _error(400, "validation_error", str(exc))
    except AgentBadRequest as exc:
        return _error(400, "bad_request", str(exc))
    except AgentUnavailable as exc:
        return _error(503, "agent_unavailable", str(exc))
    except Exception as exc:  # pragma: no cover - defensive API boundary
        return _error(500, "agent_error", f"Agent request failed: {exc.__class__.__name__}")
    return {
        "reply": outcome.reply,
        "actions": outcome.actions,
        "frame_request": outcome.frame_request,
        "messages": outcome.messages,
        "model": outcome.model,
        "session_id": outcome.session_id,
    }


@router.post("/voice/transcribe")
async def voice_transcribe(request: Request, file: UploadFile = File(...)):
    settings = _settings(request)
    try:
        content = await file.read(MAX_AUDIO_BYTES + 1)
    except Exception:
        return _error(400, "bad_audio", "Could not read the uploaded audio.")
    if len(content) > MAX_AUDIO_BYTES:
        return _error(413, "audio_too_large", "Audio must be 25 MB or smaller.")
    try:
        text = await run_in_threadpool(transcribe_wav, settings, content)
    except VoiceBadAudio as exc:
        return _error(400, "bad_audio", str(exc))
    except VoiceUnavailable as exc:
        return _error(503, "voice_unavailable", str(exc))
    except VoiceError as exc:
        return _error(502, "voice_error", str(exc))
    return {"text": text}


@router.post("/voice/speak")
async def voice_speak(request: Request):
    settings = _settings(request)
    body, error = await _parse_json(request, SpeakBody)
    if error is not None:
        return error
    try:
        audio, content_type = await run_in_threadpool(
            synthesize_speech, settings, body.text, body.voice, body.speed
        )
    except VoiceBadAudio as exc:
        return _error(400, "bad_request", str(exc))
    except VoiceUnavailable as exc:
        return _error(503, "voice_unavailable", str(exc))
    except VoiceError as exc:
        return _error(502, "voice_error", str(exc))
    return Response(
        content=audio,
        media_type=content_type,
        headers={"Cache-Control": "no-store"},
    )
