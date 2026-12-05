"""Tests for the API server module (create_app, run_server)."""

from unittest.mock import MagicMock

import pytest
import uvicorn
from fastapi.testclient import TestClient

from shrp import __version__
from shrp.api import routes
from shrp.api.server import create_app, run_server
from shrp.core.config import APIConfig

STATUS_200 = 200


@pytest.fixture
def api_config():
    return APIConfig(host="127.0.0.1", port=8080, workers=1, cors_origins=["*"])


@pytest.fixture
def mock_engine():
    engine = MagicMock()
    engine.is_running = True
    return engine


def test_create_app_returns_fastapi(mock_engine, api_config):
    app = create_app(mock_engine, api_config)
    assert app.title == "SENTRO Core API"
    assert app.version == __version__


def test_create_app_registers_cors_and_router(mock_engine, api_config):
    app = create_app(mock_engine, api_config)
    assert any(m.cls.__name__ == "CORSMiddleware" for m in app.user_middleware)
    # Router is mounted under the /api/v1 prefix.
    paths = app.openapi()["paths"]
    assert "/api/v1/health" in paths
    assert "/" in paths


def test_root_endpoint_running(mock_engine, api_config):
    app = create_app(mock_engine, api_config)
    with TestClient(app) as client:
        resp = client.get("/")
    assert resp.status_code == STATUS_200
    data = resp.json()
    assert data["name"] == "SENTRO Core API"
    assert data["version"] == __version__
    assert data["status"] == "running"


def test_root_endpoint_stopped(mock_engine, api_config):
    mock_engine.is_running = False
    app = create_app(mock_engine, api_config)
    with TestClient(app) as client:
        resp = client.get("/")
    assert resp.json()["status"] == "stopped"


def test_lifespan_sets_engine_on_startup(mock_engine, api_config):
    routes._engine[0] = None
    app = create_app(mock_engine, api_config)
    with TestClient(app):
        assert routes._engine[0] is mock_engine


@pytest.mark.asyncio
async def test_run_server_configures_and_serves(monkeypatch, mock_engine, api_config):
    captured = {}

    class FakeConfig:
        def __init__(self, **kwargs):
            captured["config"] = kwargs

    class FakeServer:
        def __init__(self, config):
            captured["server_config"] = config

        async def serve(self):
            captured["served"] = True

    monkeypatch.setattr(uvicorn, "Config", FakeConfig)
    monkeypatch.setattr(uvicorn, "Server", FakeServer)

    await run_server(mock_engine, api_config)

    assert captured["served"] is True
    cfg = captured["config"]
    assert cfg["host"] == api_config.host
    assert cfg["port"] == api_config.port
    # `workers` is intentionally omitted: uvicorn ignores it for app objects.
    assert "workers" not in cfg
    assert cfg["log_level"] == "info"
