"""Integration tests for real server wiring of text routes."""

import asyncio

import httpx
import pytest

from shrp.api.server import create_app
from shrp.core import CoreEngine
from shrp.core.config import APIConfig
from shrp.text.routes import _dataset, _manager, _task_manager

HTTP_200 = 200
HTTP_404 = 404


@pytest.mark.asyncio
async def test_text_routes_real_wiring(test_config):
    """Text routes work with real engine (no mocks)."""
    async with CoreEngine(test_config) as engine:
        config = APIConfig(host="127.0.0.1", port=8000)
        app = create_app(engine, config)
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post("/api/v1/text/datasets", json={"text": "hello world"})
                assert resp.status_code == HTTP_200, resp.text
                entry_id = resp.json()["id"]

                resp = await client.get("/api/v1/text/datasets")
                assert resp.status_code == HTTP_200
                assert len(resp.json()) >= 1

                resp = await client.get(f"/api/v1/text/datasets/{entry_id}")
                assert resp.status_code == HTTP_200
                assert resp.json()["text"] == "hello world"

                resp = await client.delete(f"/api/v1/text/datasets/{entry_id}")
                assert resp.status_code == HTTP_200

                resp = await client.get("/api/v1/text/")
                assert resp.status_code == HTTP_200
                assert "Data" in resp.text
                assert "Train" in resp.text
                assert "Try" in resp.text


@pytest.mark.asyncio
async def test_text_regression_holders_not_none(test_config):
    """Regression: text route holders populated after lifespan startup."""
    async with CoreEngine(test_config) as engine:
        config = APIConfig(host="127.0.0.1", port=8000)
        app = create_app(engine, config)
        async with app.router.lifespan_context(app):
            assert _dataset[0] is not None
            assert _manager[0] is not None
            assert _task_manager[0] is not None


@pytest.mark.asyncio
async def test_text_real_wiring_train_generate(test_config):
    """Real wiring: train -> progress -> completed -> generate."""
    pytest.importorskip("torch")

    async with CoreEngine(test_config) as engine:
        config = APIConfig(host="127.0.0.1", port=8000)
        app = create_app(engine, config)
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                text = "hello world " * 100
                resp = await client.post("/api/v1/text/datasets", json={"text": text})
                assert resp.status_code == HTTP_200, resp.text
                dataset_id = resp.json()["id"]

                resp = await client.post(
                    "/api/v1/text/train",
                    json={
                        "dataset_id": dataset_id,
                        "block_size": 8,
                        "embedding_dim": 8,
                        "num_layers": 1,
                        "num_heads": 2,
                        "epochs": 1,
                        "lr": 0.001,
                    },
                )
                assert resp.status_code == HTTP_200, resp.text
                task_id = resp.json()["task_id"]

                for _ in range(100):
                    resp = await client.get(f"/api/v1/text/train/{task_id}/progress")
                    if resp.status_code == HTTP_404:
                        await asyncio.sleep(0.5)
                        continue
                    assert resp.status_code == HTTP_200
                    progress = resp.json()
                    if progress.get("status") in ("completed", "cancelled", "failed"):
                        break
                    await asyncio.sleep(0.5)
                assert progress["status"] == "completed", progress

                version_id = progress["version_id"]

                resp = await client.post(
                    "/api/v1/text/generate",
                    json={
                        "version_id": version_id,
                        "prompt": "he",
                        "max_new_tokens": 5,
                    },
                )
                assert resp.status_code == HTTP_200, resp.text
                assert "generated_text" in resp.json()
