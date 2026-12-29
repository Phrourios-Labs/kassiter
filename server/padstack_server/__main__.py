"""Run the Padstack server: python -m padstack_server."""

from __future__ import annotations

import os
import sys

import uvicorn

from .config import BindRefused, Settings, require_loopback
from .main import create_app


def main() -> int:
    settings = Settings.from_env()
    try:
        require_loopback(
            settings.host,
            allow_non_loopback=os.environ.get("PADSTACK_ALLOW_NON_LOOPBACK") == "1",
        )
    except BindRefused as exc:
        print(str(exc), file=sys.stderr)
        return 2
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
