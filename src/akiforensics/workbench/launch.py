"""Loopback launcher: one local origin, fresh session token, browser open."""

from __future__ import annotations

import secrets
import socket
import sys
import webbrowser
from pathlib import Path

from pydantic import SecretStr

from .models import WorkbenchSettings


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def default_data_dir() -> Path:
    import os
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME") \
        or str(Path.home() / ".local" / "share")
    return Path(base) / "AkiForensics" / "workbench"


def build_settings(data_dir: str | None = None, port: int = 0) -> WorkbenchSettings:
    token = secrets.token_urlsafe(32)
    return WorkbenchSettings(
        data_dir=Path(data_dir) if data_dir else default_data_dir(),
        port=port or 0,
        session_token=SecretStr(token))


def launch(settings: WorkbenchSettings | None = None, *,
           data_dir: str | None = None, port: int = 0,
           open_browser: bool = True) -> int:
    import uvicorn
    from .app import create_app

    settings = settings or build_settings(data_dir, port)
    token = settings.session_token.get_secret_value()
    if settings.port == 0:
        settings = settings.model_copy(update={"port": _free_port()})
    url = f"http://127.0.0.1:{settings.port}/#session={token}"
    print(f"AkiForensics workbench: {url}")
    if open_browser:
        webbrowser.open(url)
    uvicorn.run(create_app(settings), host="127.0.0.1", port=settings.port,
                log_level="info")
    return 0


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="akiforensics workbench")
    ap.add_argument("--data-dir", help="local data directory")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args(argv)
    return launch(data_dir=args.data_dir, port=args.port,
                  open_browser=not args.no_browser)


if __name__ == "__main__":
    sys.exit(main())
