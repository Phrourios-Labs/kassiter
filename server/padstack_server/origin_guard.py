"""Refuse requests that another website could send to this local server.

Padstack has no login. Binding loopback keeps other machines out, but not a web
page open in the user's own browser. Two checks close that:

* Host must be loopback or a name in PADSTACK_ALLOWED_HOSTS. This stops DNS
  rebinding, where a hostile name resolves to 127.0.0.1.
* A browser request that carries an Origin from another site is refused.
"""

from __future__ import annotations

from collections.abc import Iterable
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from .config import LOOPBACK_HOSTS


def _split(netloc: str) -> tuple[str, int | None] | None:
    try:
        parts = urlsplit(f"//{netloc}")
        if not parts.hostname or parts.username is not None or parts.path:
            return None
        return parts.hostname.rstrip("."), parts.port
    except ValueError:
        return None


def _origin(value: str) -> tuple[str, int | None] | None:
    try:
        parts = urlsplit(value)
    except ValueError:
        return None
    if parts.scheme not in ("http", "https"):
        return None
    found = _split(parts.netloc)
    if found is None:
        return None
    default = 443 if parts.scheme == "https" else 80
    return found[0], None if found[1] == default else found[1]


class OriginGuard:
    def __init__(self, app: ASGIApp, allowed_hosts: Iterable[str] = ()) -> None:
        self.app = app
        self.allowed = LOOPBACK_HOSTS | {h.strip().lower() for h in allowed_hosts if h.strip()}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            refusal = self._refusal(Headers(scope=scope))
            if refusal is not None:
                await refusal(scope, receive, send)
                return
        await self.app(scope, receive, send)

    def _refusal(self, headers: Headers) -> JSONResponse | None:
        host = _split(headers.get("host", "").lower())
        if host is None or host[0] not in self.allowed:
            return JSONResponse(
                {
                    "error": "host_not_allowed",
                    "message": "Padstack does not answer to this host name. "
                    "Add it to PADSTACK_ALLOWED_HOSTS.",
                },
                status_code=400,
            )
        origin = headers.get("origin")
        if origin is not None:
            found = _origin(origin.lower())
            # A proxy may or may not keep a default port in Host.
            same = found is not None and (
                found == host or (found[0] == host[0] and found[1] is None and host[1] in (80, 443))
            )
            if not same:
                return self._cross_origin()
        elif headers.get("sec-fetch-site") == "cross-site" and headers.get(
            "sec-fetch-mode"
        ) != "navigate":
            return self._cross_origin()
        return None

    @staticmethod
    def _cross_origin() -> JSONResponse:
        return JSONResponse(
            {
                "error": "cross_origin_refused",
                "message": "Padstack refuses requests from other sites.",
            },
            status_code=403,
        )
