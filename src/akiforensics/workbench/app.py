"""FastAPI application factory: local-only, same-origin, session-guarded."""

from __future__ import annotations

import hmac
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .artifacts import ArtifactStore
from .jobs import JobRunner
from .service import CaseService
from .settings import SettingsStore
from .store import CaseStore
from .models import WorkbenchSettings

_ALLOWED_HOSTS = {"127.0.0.1", "localhost", "::1", "testserver.local"}


def _host_allowed(host_header: str) -> bool:
    host = (host_header or "").split(":")[0].strip("[]").lower()
    return host in _ALLOWED_HOSTS


def create_app(settings: WorkbenchSettings,
               ai_transport_factory=None) -> FastAPI:
    data_dir = Path(settings.data_dir)
    store = CaseStore(data_dir)
    artifacts = ArtifactStore(
        data_dir,
        max_image_bytes=settings.max_image_bytes,
        max_image_pixels=settings.max_image_pixels,
        max_audio_bytes=settings.max_audio_bytes)
    service = CaseService(store, artifacts)
    runner = JobRunner(data_dir, store, artifacts, auto_thread=True)
    settings_store = SettingsStore(data_dir)
    from .ai import ModelGateway
    from .exports import ExportService
    gateway = ModelGateway(settings_store, artifacts,
                           transport_factory=ai_transport_factory)
    exports = ExportService(data_dir, store, artifacts)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        runner.recover_interrupted()
        yield
        runner.stop()

    app = FastAPI(title="AkiForensics Workbench", lifespan=lifespan)

    @app.middleware("http")
    async def local_guard(request: Request, call_next):
        if request.url.path.startswith("/api"):
            if not _host_allowed(request.headers.get("host", "")):
                return JSONResponse(status_code=403,
                                    content={"error": "host_not_allowed"})
            origin = request.headers.get("origin")
            if origin:
                origin_host = origin.split("//")[-1].split(":")[0].lower()
                if origin_host not in _ALLOWED_HOSTS:
                    return JSONResponse(status_code=403,
                                        content={"error": "origin_not_allowed"})
            token = settings.session_token
            supplied = request.headers.get("x-aki-session", "")
            if token is None or not hmac.compare_digest(
                    supplied, token.get_secret_value()):
                return JSONResponse(status_code=401,
                                    content={"error": "session_required"})
        return await call_next(request)

    app.state.settings = settings
    app.state.store = store
    app.state.artifacts = artifacts
    app.state.service = service
    app.state.runner = runner
    app.state.settings_store = settings_store
    app.state.gateway = gateway
    app.state.exports = exports
    app.state.data_dir = data_dir

    from . import api
    app.include_router(api.router, prefix="/api")

    import os
    candidates = [Path(os.environ["AKIFORENSICS_UI_DIR"])] if os.environ.get(
        "AKIFORENSICS_UI_DIR") else []
    candidates += [Path(__file__).resolve().parents[3] / "web" / "dist",
                   Path(__file__).resolve().parents[1] / "web_dist"]
    dist = next((c for c in candidates if c.is_dir()), None)
    if dist is not None:
        from fastapi.staticfiles import StaticFiles
        app.mount("/", StaticFiles(directory=str(dist), html=True), name="ui")

    return app
