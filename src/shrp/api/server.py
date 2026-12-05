"""SHRP Core - API Server."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from shrp import __version__
from shrp.core.config import APIConfig
from shrp.core.engine import CoreEngine
from shrp.text.routes import router as text_router
from shrp.text.routes import set_components

from .routes import router, set_engine

logger = logging.getLogger(__name__)


def create_app(engine: CoreEngine, config: APIConfig) -> FastAPI:
    """Create FastAPI application."""

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        # Startup
        logger.info("API server starting...")
        set_engine(engine)
        text_manager = engine.get_component("text")
        task_manager = engine.get_component("tasks")
        if text_manager is not None:
            set_components(text_manager._dataset, text_manager, task_manager)
        yield
        # Shutdown
        logger.info("API server shutting down...")
        set_components(None, None, None)

    app = FastAPI(
        title="SENTRO Core API",
        description="API for SHRP Core AI Infrastructure",
        version=__version__,
        lifespan=lifespan,
    )

    # CORS
    # allow_credentials cannot be True together with a wildcard origin ("*").
    allow_credentials = config.cors_origins != ["*"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.cors_origins,
        allow_credentials=allow_credentials,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Include routes
    app.include_router(router, prefix="/api/v1")
    app.include_router(text_router, prefix="/api/v1")

    @app.get("/")
    async def root() -> dict[str, Any]:
        return {
            "name": "SENTRO Core API",
            "version": __version__,
            "status": "running" if engine.is_running else "stopped",
        }

    return app


async def run_server(engine: CoreEngine, config: APIConfig) -> None:
    """Run the API server."""

    app = create_app(engine, config)

    # Note: uvicorn ignores `workers` when an app object is passed (workers
    # requires an import string), so it is intentionally omitted here.
    server_config = uvicorn.Config(
        app=app,
        host=config.host,
        port=config.port,
        log_level="info",
    )

    server = uvicorn.Server(server_config)
    await server.serve()
