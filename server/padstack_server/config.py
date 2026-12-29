"""Runtime configuration for the local Padstack server."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class BindRefused(RuntimeError):
    """Raised when the server is asked to listen outside loopback."""


def is_loopback(host: str) -> bool:
    return host in LOOPBACK_HOSTS


def require_loopback(host: str, allow_non_loopback: bool = False) -> None:
    if allow_non_loopback or is_loopback(host):
        return
    raise BindRefused(
        f"Refusing to bind {host!r}. Publish Padstack with tailscale serve; "
        "set PADSTACK_ALLOW_NON_LOOPBACK=1 only for a deliberate local override."
    )


def _default_data_dir() -> Path:
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return base / "padstack"


def _default_web_dist() -> Path:
    return REPO_ROOT / "web" / "dist"


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8768
    data_dir: Path = field(default_factory=_default_data_dir)
    web_dist: Path = field(default_factory=_default_web_dist)

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            host=os.environ.get("PADSTACK_HOST", "127.0.0.1"),
            port=int(os.environ.get("PADSTACK_PORT", "8768")),
            data_dir=Path(os.environ.get("PADSTACK_DATA", str(_default_data_dir()))),
            web_dist=Path(os.environ.get("PADSTACK_WEB_DIST", str(_default_web_dist()))),
        )
