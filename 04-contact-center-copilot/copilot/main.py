"""Application factory: ``uvicorn copilot.main:app`` or ``create_app(settings)`` in tests."""

from __future__ import annotations

from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from copilot import __version__
from copilot.agents import load_directory
from copilot.api import build_router
from copilot.config import Settings, get_settings
from copilot.observability import configure_logging
from copilot.service import Copilot


def create_app(settings: Settings | None = None, copilot: Copilot | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    directory = load_directory(settings)
    copilot = copilot or Copilot(settings)

    app = FastAPI(
        title="Contact Center Copilot",
        version=__version__,
        description="Real-time agent assist with permission-aware cited retrieval, suggested "
        "replies and actions, and schema-validated after-call summaries. Synthetic data only.",
    )
    app.state.copilot = copilot
    app.state.directory = directory
    app.include_router(build_router(copilot, directory.authenticate))

    @app.get("/health/live", include_in_schema=False)
    def live() -> dict:
        return {"status": "ok"}

    @app.get("/health/ready", include_in_schema=False)
    def ready() -> dict:
        return {
            "status": "ready",
            "store": copilot.index.name,
            "embedder": copilot.embedder.name,
            "llm": copilot.llm is not None,
        }

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app


def _lazy_app():  # so importing the module (e.g. for tests or scripts) builds nothing
    return create_app()


class _App:
    _app: FastAPI | None = None

    async def __call__(self, scope, receive, send):
        if self._app is None:
            self._app = _lazy_app()
        await self._app(scope, receive, send)


app = _App()
