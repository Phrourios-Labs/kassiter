"""Runtime configuration for the local Kassiter server."""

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
        f"Refusing to bind {host!r}. Publish Kassiter with tailscale serve; "
        "set KASSITER_ALLOW_NON_LOOPBACK=1 only for a deliberate local override."
    )


def _default_data_dir() -> Path:
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return base / "kassiter"


def _default_web_dist() -> Path:
    return REPO_ROOT / "web" / "dist"


def _default_whisper_model() -> Path:
    return Path.home() / ".local" / "share" / "voxtype" / "models" / "ggml-base.en.bin"


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8768
    data_dir: Path = field(default_factory=_default_data_dir)
    web_dist: Path = field(default_factory=_default_web_dist)
    llm_url: str = "http://127.0.0.1:9090/v1"
    agent_model: str = "agent"
    vision_model: str = "vision"
    tts_url: str = "http://127.0.0.1:8880"
    tts_voice: str = "af_heart"
    tts_model: str = "kokoro"
    whisper_bin: str = "/usr/bin/whisper-cli"
    whisper_model: Path = field(default_factory=_default_whisper_model)
    llm_timeout_s: int = 180
    max_upload_bytes: int = 15 * 1024 * 1024
    allowed_hosts: tuple[str, ...] = ()

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            host=os.environ.get("KASSITER_HOST", "127.0.0.1"),
            port=int(os.environ.get("KASSITER_PORT", "8768")),
            data_dir=Path(os.environ.get("KASSITER_DATA", str(_default_data_dir()))),
            web_dist=Path(os.environ.get("KASSITER_WEB_DIST", str(_default_web_dist()))),
            llm_url=os.environ.get("KASSITER_LLM_URL", "http://127.0.0.1:9090/v1"),
            agent_model=os.environ.get("KASSITER_AGENT_MODEL", "agent"),
            vision_model=os.environ.get("KASSITER_VISION_MODEL", "vision"),
            tts_url=os.environ.get("KASSITER_TTS_URL", "http://127.0.0.1:8880"),
            tts_voice=os.environ.get("KASSITER_TTS_VOICE", "af_heart"),
            tts_model=os.environ.get("KASSITER_TTS_MODEL", "kokoro"),
            whisper_bin=os.environ.get("KASSITER_WHISPER_BIN", "/usr/bin/whisper-cli"),
            whisper_model=Path(
                os.environ.get("KASSITER_WHISPER_MODEL", str(_default_whisper_model()))
            ),
            llm_timeout_s=int(os.environ.get("KASSITER_LLM_TIMEOUT_S", "180")),
            max_upload_bytes=int(
                os.environ.get("KASSITER_MAX_UPLOAD_BYTES", str(15 * 1024 * 1024))
            ),
            allowed_hosts=tuple(
                name.strip()
                for name in os.environ.get("KASSITER_ALLOWED_HOSTS", "").split(",")
                if name.strip()
            ),
        )
