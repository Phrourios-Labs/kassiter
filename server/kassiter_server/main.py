"""FastAPI app for Kassiter: API, security headers and the built PWA."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

from . import __version__
from .agent import AgentRuntime
from .api_agent import router as agent_router
from .api_build import router as build_router
from .api_fabrication import router as fabrication_router
from .api_firmware import router as firmware_router
from .api_hardware import router as hardware_router
from .api_instruments import router as instruments_router
from .api_mechanical import router as mechanical_router
from .api_pcb import router as pcb_router
from .api_projects import router as projects_router
from .api_readiness import router as readiness_router
from .boards import BoardNotSupported
from .circuit import analyze_project
from .config import Settings
from .mcp_server import router as mcp_router
from .modules import module_list
from .origin_guard import OriginGuard
from .store import ProjectStore

CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "media-src 'self' blob:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "worker-src 'self' blob:; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)

PERMISSIONS_POLICY = "camera=(self), microphone=(self), geolocation=()"


class CheckBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    project: dict[str, Any]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    app = FastAPI(
        title="Kassiter",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.settings = settings
    app.state.store = ProjectStore(settings.data_dir)
    app.state.agent_runtime = AgentRuntime(settings)

    app.add_middleware(OriginGuard, allowed_hosts=settings.allowed_hosts)

    @app.middleware("http")
    async def security_headers(request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers.setdefault("Content-Security-Policy", CSP)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Permissions-Policy", PERMISSIONS_POLICY)
        return response

    @app.get("/api/health")
    def health() -> dict[str, object]:
        return {
            "name": "kassiter",
            "version": __version__,
            "status": "ok",
            "phase": 1,
            "local_only": True,
        }

    @app.post("/api/circuit/check")
    def circuit_check(body: CheckBody) -> dict[str, Any]:
        return analyze_project(body.project)

    @app.get("/api/modules")
    def list_modules() -> dict[str, Any]:
        return {"modules": module_list()}

    @app.exception_handler(BoardNotSupported)
    async def _board_not_supported(_request: Request, exc: BoardNotSupported):
        return JSONResponse(
            status_code=409,
            content={"error": "board_not_supported", "message": str(exc)},
        )

    app.include_router(build_router)
    app.include_router(fabrication_router)
    app.include_router(firmware_router)
    app.include_router(hardware_router)
    app.include_router(instruments_router)
    app.include_router(pcb_router)
    app.include_router(readiness_router)
    app.include_router(mechanical_router)
    app.include_router(projects_router)
    app.include_router(agent_router)
    app.include_router(mcp_router)

    if settings.web_dist.is_dir():
        app.mount("/", StaticFiles(directory=settings.web_dist, html=True), name="web")
    else:

        @app.get("/")
        def web_missing() -> dict[str, str]:
            return {
                "name": "kassiter",
                "message": "Web build missing. Run: npm --prefix web run build",
            }

    return app


app = create_app()
