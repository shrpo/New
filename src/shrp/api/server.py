"""SHRP Core - API Server."""

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .routes import router, set_engine
from ..core.config import APIConfig
from ..core.engine import CoreEngine

logger = logging.getLogger(__name__)


def create_app(engine: CoreEngine, config: APIConfig) -> FastAPI:
    """Create FastAPI application."""
    
    @asynccontextmanager
    async def lifespan(app: FastAPI):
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
    async def root():
        return {
            "name": "SHRP Core API",
            "version": "0.4.6",
            "status": "running" if engine.is_running else "stopped"
        }
    
    return app


async def run_server(engine: CoreEngine, config: APIConfig) -> None:
    """Run the API server."""
    import uvicorn
    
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