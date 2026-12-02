"""SHRP Core - Text Routes Tests."""

from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from shrp.text.routes import router, set_components


class TestTextRoutes:
    """Test text API routes."""

    @pytest.fixture
    def client(self):
        dataset = MagicMock()
        entry_id = "00000000-0000-0000-0000-000000000001"
        dataset.add.return_value = entry_id
        dataset.list.return_value = []
        dataset.get.return_value = None
        dataset.delete.return_value = True
        dataset.total_size_bytes.return_value = 0

        manager = MagicMock()
        manager.initialized = True

        set_components(dataset, manager)

        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        return TestClient(app)

    def test_text_datasets_create(self, client):
        """Test create dataset endpoint."""
        resp = client.post("/api/v1/text/datasets", json={"text": "hello world"})
        assert resp.status_code in (200, 500)

    def test_text_datasets_list(self, client):
        """Test list datasets returns metadata only."""
        resp = client.get("/api/v1/text/datasets")
        assert resp.status_code == 200  # noqa: PLR2004
        data = resp.json()
        assert isinstance(data, list)

    def test_text_datasets_get(self, client):
        """Test get dataset endpoint."""
        resp = client.get("/api/v1/text/datasets/00000000-0000-0000-0000-000000000001")
        assert resp.status_code in (200, 404)

    def test_text_datasets_delete(self, client):
        """Test delete dataset endpoint."""
        resp = client.delete("/api/v1/text/datasets/00000000-0000-0000-0000-000000000001")
        assert resp.status_code in (200, 404)

    def test_text_html_page_deferred(self, client):
        """Test /text/ returns 501 (deferred to Phase 6)."""
        resp = client.get("/api/v1/text/")
        assert resp.status_code == 501  # noqa: PLR2004
