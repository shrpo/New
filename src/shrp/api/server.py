"""SHRP Core - API Server."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from shrp.core.config import APIConfig
from shrp.core.engine import CoreEngine

from .routes import router, set_engine

logger = logging.getLogger(__name__)


def create_app(engine: CoreEngine, config: APIConfig) -> FastAPI:
    """Create FastAPI application."""

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        # Startup
        logger.info("API server starting...")
        set_engine(engine)
        yield
        # Shutdown
        logger.info("API server shutting down...")

    app = FastAPI(
        title="SHRP Core API",
        description="API for SHRP Core AI Infrastructure",
        version="0.4.6",
        lifespan=lifespan,
    )

    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Include routes
    app.include_router(router, prefix="/api/v1")

    @app.get("/")
    async def root() -> dict[str, Any]:
        return {
            "name": "SHRP Core API",
            "version": "0.4.6",
            "status": "running" if engine.is_running else "stopped",
        }

    return app


async def run_server(engine: CoreEngine, config: APIConfig) -> None:
    """Run the API server."""

    app = create_app(engine, config)

    server_config = uvicorn.Config(
        app=app,
        host=config.host,
        port=config.port,
        workers=config.workers,
        log_level="info",
    )

    server = uvicorn.Server(server_config)
    await server.serve()
