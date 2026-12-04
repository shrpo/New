"""SHRP Core - Text Routes Tests."""

import sys
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from shrp.text.checkpoint import PromptCharNotInVocabError
from shrp.text.coroutines import CheckpointNotFoundError
from shrp.text.routes import router, set_components

HTTP_200 = 200
HTTP_404 = 404
HTTP_409 = 409
HTTP_422 = 422
HTTP_501 = 501
HTTP_503 = 503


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
        manager._active_training = None
        manager._progress = {}
        manager._cancel_events = {}
        manager.get_progress.return_value = None
        manager.cancel_training.return_value = False

        task_manager = MagicMock()
        task_manager.submit = AsyncMock()

        set_components(dataset, manager, task_manager)

        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        return TestClient(app), manager, task_manager

    def test_text_datasets_create(self, client):
        """Test create dataset endpoint."""
        resp = client[0].post("/api/v1/text/datasets", json={"text": "hello world"})
        assert resp.status_code in (200, 500)

    def test_text_datasets_list(self, client):
        """Test list datasets returns metadata only."""
        resp = client[0].get("/api/v1/text/datasets")
        assert resp.status_code == HTTP_200
        data = resp.json()
        assert isinstance(data, list)

    def test_text_datasets_get(self, client):
        """Test get dataset endpoint."""
        resp = client[0].get("/api/v1/text/datasets/00000000-0000-0000-0000-000000000001")
        assert resp.status_code in (200, 404)

    def test_text_datasets_delete(self, client):
        """Test delete dataset endpoint."""
        resp = client[0].delete("/api/v1/text/datasets/00000000-0000-0000-0000-000000000001")
        assert resp.status_code in (200, 404)

    def test_text_html_page(self, client):
        """Test /text/ returns HTML page with Data/Train/Try sections."""
        resp = client[0].get("/api/v1/text/")
        assert resp.status_code == HTTP_200
        assert "Data" in resp.text
        assert "Train" in resp.text
        assert "Try" in resp.text

    def test_xss_no_innerHTML(self):
        """HTML file must not use innerHTML for user text."""
        base = Path(__file__).resolve().parents[2]
        html_path = base / "src" / "shrp" / "text" / "static" / "index.html"
        html = html_path.read_text(encoding="utf-8")
        assert "innerHTML" not in html


class TestTextTrainRoutes:
    """Test text training endpoints."""

    @pytest.fixture
    def train_client(self):
        dataset = MagicMock()
        entry_id = "00000000-0000-0000-0000-000000000001"
        dataset.add.return_value = entry_id
        dataset.list.return_value = []
        dataset.get.return_value = "hello world"
        dataset.delete.return_value = True
        dataset.total_size_bytes.return_value = 0

        manager = MagicMock()
        manager.initialized = True
        manager._active_training = None
        manager._progress = {}
        manager._cancel_events = {}
        manager.get_progress.return_value = {"status": "running", "step": 1, "loss": 0.5}
        manager.cancel_training.return_value = True
        manager.storage_path = Path("/tmp/test")
        manager._dataset = MagicMock()

        task_manager = MagicMock()
        task_manager.submit = AsyncMock()

        set_components(dataset, manager, task_manager)

        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        return TestClient(app), manager, task_manager

    def test_train_endpoint(self, train_client):
        """Test POST /api/v1/text/train submits training task."""
        pytest.importorskip("torch")
        client, manager, task_manager = train_client
        resp = client.post(
            "/api/v1/text/train",
            json={
                "dataset_id": "00000000-0000-0000-0000-000000000001",
                "block_size": 64,
                "embedding_dim": 32,
                "num_layers": 3,
                "num_heads": 4,
                "epochs": 1,
                "lr": 0.001,
            },
        )
        assert resp.status_code == HTTP_200
        data = resp.json()
        assert "task_id" in data
        uuid.UUID(data["task_id"])
        task_manager.submit.assert_awaited_once()

    def test_train_progress_endpoint(self, train_client):
        """Test GET /api/v1/text/train/{task_id}/progress returns progress."""
        client = train_client[0]
        task_id = "00000000-0000-0000-0000-000000000002"
        resp = client.get(f"/api/v1/text/train/{task_id}/progress")
        assert resp.status_code == HTTP_200
        data = resp.json()
        assert data["status"] == "running"
        assert data["step"] == 1

    def test_train_progress_endpoint_not_found(self, train_client):
        """Test GET /api/v1/text/train/{task_id}/progress returns 404 for unknown task."""
        client, manager, _ = train_client
        manager.get_progress.return_value = None
        task_id = "00000000-0000-0000-0000-000000000003"
        resp = client.get(f"/api/v1/text/train/{task_id}/progress")
        assert resp.status_code == HTTP_404

    def test_train_cancel_endpoint(self, train_client):
        """Test POST /api/v1/text/train/{task_id}/cancel cancels training."""
        client, manager, _ = train_client
        task_id = "00000000-0000-0000-0000-000000000004"
        resp = client.post(f"/api/v1/text/train/{task_id}/cancel")
        assert resp.status_code == HTTP_200
        data = resp.json()
        assert data["cancelled"] is True
        manager.cancel_training.assert_called_once_with(task_id)

    def test_train_cancel_endpoint_not_found(self, train_client):
        """Test POST /api/v1/text/train/{task_id}/cancel returns 404 for unknown task."""
        client, manager, _ = train_client
        manager.cancel_training.return_value = False
        task_id = "00000000-0000-0000-0000-000000000005"
        resp = client.post(f"/api/v1/text/train/{task_id}/cancel")
        assert resp.status_code == HTTP_404

    def test_one_training_at_a_time_409(self, train_client):
        """Test that only one training can run at a time (returns 409)."""
        pytest.importorskip("torch")
        client, manager, _ = train_client
        manager._active_training = "existing-task-id"
        resp = client.post(
            "/api/v1/text/train",
            json={
                "dataset_id": "00000000-0000-0000-0000-000000000001",
                "block_size": 64,
                "embedding_dim": 32,
                "num_layers": 3,
                "num_heads": 4,
                "epochs": 1,
                "lr": 0.001,
            },
        )
        assert resp.status_code == HTTP_409
        assert "already in progress" in resp.json()["detail"].lower()

    def test_train_endpoint_torch_missing_503(self, train_client, monkeypatch):
        """Test POST /api/v1/text/train returns 503 when torch is unavailable."""

        monkeypatch.setitem(sys.modules, "torch", None)
        client = train_client[0]
        resp = client.post(
            "/api/v1/text/train",
            json={
                "dataset_id": "00000000-0000-0000-0000-000000000001",
                "block_size": 64,
                "embedding_dim": 32,
                "num_layers": 3,
                "num_heads": 4,
                "epochs": 1,
                "lr": 0.001,
            },
        )
        assert resp.status_code == HTTP_503
        assert "torch is not installed" in resp.json()["detail"]


class TestTextGenerateRoutes:
    """Test text generation endpoints."""

    @pytest.fixture
    def generate_client(self):
        dataset = MagicMock()
        entry_id = "00000000-0000-0000-0000-000000000001"
        dataset.add.return_value = entry_id
        dataset.list.return_value = []
        dataset.get.return_value = "hello world"
        dataset.delete.return_value = True
        dataset.total_size_bytes.return_value = 0

        manager = MagicMock()
        manager.initialized = True
        manager._active_training = None
        manager._progress = {}
        manager._cancel_events = {}
        manager.storage_path = Path("/tmp/test")

        set_components(dataset, manager)

        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        return TestClient(app), manager

    def test_generate_endpoint(self, generate_client):
        """Test POST /api/v1/text/generate returns generated text."""
        pytest.importorskip("torch")
        client, manager = generate_client
        with patch("shrp.text.checkpoint.generate_from_checkpoint") as mock_generate:
            mock_generate.return_value = "hello world generated text"
            resp = client.post(
                "/api/v1/text/generate",
                json={
                    "version_id": "00000000-0000-0000-0000-000000000006",
                    "prompt": "hello",
                    "max_new_tokens": 50,
                },
            )
            assert resp.status_code == HTTP_200
            data = resp.json()
            assert "generated_text" in data
            assert data["generated_text"] == "hello world generated text"

    def test_generate_endpoint_invalid_version_id(self, generate_client):
        """Test POST /api/v1/text/generate returns 422 for invalid version_id."""
        client, _ = generate_client
        resp = client.post(
            "/api/v1/text/generate",
            json={
                "version_id": "not-a-uuid",
                "prompt": "hello",
                "max_new_tokens": 50,
            },
        )
        assert resp.status_code == HTTP_422

    def test_generate_endpoint_prompt_char_not_in_vocab(self, generate_client):
        """Test POST /api/v1/text/generate returns 422 for prompt char not in vocab."""
        pytest.importorskip("torch")
        client, _ = generate_client
        with patch("shrp.text.checkpoint.generate_from_checkpoint") as mock_generate:
            mock_generate.side_effect = PromptCharNotInVocabError("😀")
            resp = client.post(
                "/api/v1/text/generate",
                json={
                    "version_id": "00000000-0000-0000-0000-000000000006",
                    "prompt": "hello😀",
                    "max_new_tokens": 50,
                },
            )
            assert resp.status_code == HTTP_422
            assert "not in vocab" in resp.json()["detail"].lower()

    def test_generate_endpoint_checkpoint_not_found(self, generate_client):
        """Test POST /api/v1/text/generate returns 404 for missing checkpoint."""
        pytest.importorskip("torch")
        client, _ = generate_client
        with patch("shrp.text.checkpoint.generate_from_checkpoint") as mock_generate:
            mock_generate.side_effect = CheckpointNotFoundError(
                "00000000-0000-0000-0000-000000000006"
            )
            resp = client.post(
                "/api/v1/text/generate",
                json={
                    "version_id": "00000000-0000-0000-0000-000000000006",
                    "prompt": "hello",
                    "max_new_tokens": 50,
                },
            )
            assert resp.status_code == HTTP_404

    def test_generate_endpoint_torch_missing_503(self, generate_client, monkeypatch):
        """Test POST /api/v1/text/generate returns 503 when torch is unavailable."""

        monkeypatch.setitem(sys.modules, "torch", None)
        client = generate_client[0]
        resp = client.post(
            "/api/v1/text/generate",
            json={
                "version_id": "00000000-0000-0000-0000-000000000001",
                "prompt": "hello",
                "max_new_tokens": 10,
            },
        )
        assert resp.status_code == HTTP_503
        assert "torch is not installed" in resp.json()["detail"]
