# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""FastAPI application factory for the local web workbench.

The server binds to loopback, serves the built React app from the package (or
``web/dist`` in a source checkout), and exposes only the local API. No request
ever leaves the machine unless the user explicitly configured a cloud provider.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from video_t_research import __version__
from video_t_research.errors import VideoTResearchError
from video_t_research.pipeline.upload import prune_uploads
from video_t_research.server.routes import router
from video_t_research.server.runner import JobRunner
from video_t_research.settings import AppSettings, load_settings

LOGGER = logging.getLogger(__name__)

DEV_ORIGINS = [
    "http://127.0.0.1:5173",
    "http://localhost:5173",
]
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": (
        "default-src 'self'; "
        "img-src 'self' data: blob:; "
        "media-src 'self' blob:; "
        "font-src 'self' data:; "
        "style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; "
        "worker-src 'self' blob:; "
        "connect-src 'self'"
    ),
}


def is_allowed_origin(origin: str) -> bool:
    """Return whether a browser Origin is a loopback app or dev server.

    The API has no authentication because it is loopback-only, so a hostile web
    page must not be able to drive it. Same-origin requests are accepted on any
    local port; everything else is rejected before routing.
    """
    if not origin:
        return False
    parts = urlsplit(origin)
    if parts.scheme not in {"http", "https"}:
        return False
    hostname = (parts.hostname or "").lower()
    return hostname in _LOOPBACK_HOSTS


def create_app(settings: AppSettings | None = None) -> FastAPI:
    """Create the local application, optionally with injected settings."""
    resolved = settings or load_settings()
    resolved.ensure_directories()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        removed = prune_uploads(resolved.data_dir / "uploads" / "sessions")
        if removed:
            LOGGER.info("Removed %s abandoned upload session(s)", len(removed))
        runner = JobRunner(resolved)
        app.state.runner = runner
        recovered = runner.recover()
        if recovered:
            LOGGER.info("Recovered %s interrupted job(s)", recovered)
        try:
            yield
        finally:
            runner.shutdown()

    app = FastAPI(
        title="Video-T-Research",
        version=__version__,
        description="Local-first, evidence-first research workspace for video.",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.settings = resolved
    app.state.runner = None

    app.add_middleware(
        CORSMiddleware,
        allow_origins=DEV_ORIGINS,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Upload-Offset"],
        expose_headers=["Content-Range", "Accept-Ranges"],
        max_age=600,
    )

    @app.middleware("http")
    async def security_headers(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    @app.middleware("http")
    async def reject_foreign_origins(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        origin = request.headers.get("origin")
        if origin is not None and not is_allowed_origin(origin):
            return JSONResponse(
                status_code=403,
                content={"error": "Cross-origin requests are not allowed."},
            )
        return await call_next(request)

    @app.exception_handler(VideoTResearchError)
    async def domain_error(_request: Request, exc: VideoTResearchError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content={
                "error": exc.message,
                "hint": exc.hint,
                "code": exc.exit_code,
            },
        )

    app.include_router(router, prefix="/api")
    _mount_ui(app)
    return app


def pick_ui_directory(repo_candidate: Path, package_candidate: Path) -> Path | None:
    """Choose the freshest UI build, preferring the checkout over a wheel copy."""
    if (repo_candidate / "index.html").is_file():
        return repo_candidate
    if (package_candidate / "index.html").is_file():
        return package_candidate
    return None


def _ui_directory() -> Path | None:
    # In a source checkout, prefer a fresh `web/dist` build over any stale
    # `webdist` copy left in the package directory by a previous wheel install.
    # Installed wheels have no repository candidate, so they use `webdist`.
    return pick_ui_directory(
        Path(__file__).resolve().parents[3] / "web" / "dist",
        Path(__file__).resolve().parent.parent / "webdist",
    )


def _mount_ui(app: FastAPI) -> None:
    ui_dir = _ui_directory()
    if ui_dir is None:

        @app.get("/", include_in_schema=False)
        async def missing_ui() -> JSONResponse:
            return JSONResponse(
                status_code=200,
                content={
                    "name": "Video-T-Research",
                    "version": __version__,
                    "ui": "not built",
                    "hint": (
                        "Run `npm --prefix web run build` (or `make build`) to build the web app."
                    ),
                },
            )

        return

    assets = ui_dir / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_ui(full_path: str) -> FileResponse:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found.")
        candidate = (ui_dir / full_path).resolve()
        try:
            candidate.relative_to(ui_dir.resolve())
        except ValueError:
            candidate = ui_dir / "index.html"
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(
            ui_dir / "index.html",
            headers={"Cache-Control": "no-store"},
        )
