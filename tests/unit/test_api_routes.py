"""Tests for API routes module."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from shrp.api import routes
from shrp.api.routes import router, set_engine
from shrp.tasks.registry import CoroutineNotFoundError

STATUS_200 = 200
STATUS_404 = 404
STATUS_501 = 501
STATUS_503 = 503


@pytest.fixture
def mock_engine():
    engine = MagicMock()
    engine.is_running = True

    health = MagicMock()
    health.healthy = True
    health.state = MagicMock(value="running")
    health.components = {"memory": True}
    health.details = {}
    engine.health_check.return_value = health

    task_manager = MagicMock()
    task_manager.get_task.return_value = None
    task_manager.get_result.return_value = None
    task_manager.queue_stats = {}
    task_manager.result_store_stats = {}
    task_manager.worker_stats = {}

    memory = MagicMock()
    memory.store = AsyncMock()
    memory.get = AsyncMock(return_value=None)
    memory.query = AsyncMock(return_value=[])
    memory.count = AsyncMock(return_value=0)

    decision = MagicMock()
    decision_result = MagicMock()
    decision_result.decision = "option_a"
    decision_result.confidence = 0.9
    decision_result.reasoning = "reason"
    decision_result.metadata = {}
    decision.decide = AsyncMock(return_value=decision_result)

    registry = MagicMock()
    task_info = MagicMock()
    task_info.task.task_id = "generated-id"
    task_info.status = MagicMock(value="queued")
    registry.execute = AsyncMock(return_value=task_info)

    def get_component(name):
        return {
            "tasks": task_manager,
            "memory": memory,
            "decision": decision,
            "coroutine_registry": registry,
        }.get(name)

    engine.get_component.side_effect = get_component
    return engine, task_manager, memory, decision, registry


@pytest.fixture
def client(mock_engine):
    engine, *_ = mock_engine
    set_engine(engine)
    app = FastAPI()

    app.include_router(router, prefix="/api/v1")
    return TestClient(app)


def test_submit_task_success(client, mock_engine):
    _, _, _, _, registry = mock_engine
    resp = client.post("/api/v1/tasks", json={"coro_name": "foo"})
    assert resp.status_code == STATUS_200
    assert resp.json()["task_id"] == "generated-id"
    assert resp.json()["status"] == "queued"
    registry.execute.assert_awaited_once()


def test_submit_task_not_found(client, mock_engine):
    _, _, _, _, registry = mock_engine
    registry.execute.side_effect = CoroutineNotFoundError("foo")
    resp = client.post("/api/v1/tasks", json={"coro_name": "foo"})
    assert resp.status_code == STATUS_404


def test_submit_task_registry_unavailable(client, mock_engine):  # noqa: ARG001
    engine, *_ = mock_engine

    def _get_component(name):
        return None if name == "coroutine_registry" else MagicMock()

    engine.get_component.side_effect = _get_component
    resp = client.post("/api/v1/tasks", json={"coro_name": "foo"})
    assert resp.status_code == STATUS_503


def test_get_task_status_404(client, mock_engine):
    _, task_manager, *_ = mock_engine
    task_manager.get_task.return_value = None
    resp = client.get("/api/v1/tasks/abc")
    assert resp.status_code == STATUS_404


def test_get_task_status_503(client, mock_engine):  # noqa: ARG001
    engine, *_ = mock_engine
    engine.get_component.side_effect = lambda _: None
    resp = client.get("/api/v1/tasks/abc")
    assert resp.status_code == STATUS_503


def test_get_task_result_404(client, mock_engine):
    _, task_manager, *_ = mock_engine
    task_manager.get_task.return_value = None
    resp = client.get("/api/v1/tasks/abc/result")
    assert resp.status_code == STATUS_404


def test_get_task_result_503(client, mock_engine):  # noqa: ARG001
    engine, *_ = mock_engine
    engine.get_component.side_effect = lambda _: None
    resp = client.get("/api/v1/tasks/abc/result")
    assert resp.status_code == STATUS_503


def test_memory_store(client, mock_engine):  # noqa: ARG001
    resp = client.post("/api/v1/memory", json={"key": "k", "value": "v", "tags": ["t"]})
    assert resp.status_code == STATUS_200
    assert resp.json()["key"] == "k"


def test_memory_get_404(client, mock_engine):
    _, _, memory, _, _ = mock_engine
    memory.get.return_value = None
    resp = client.get("/api/v1/memory/k")
    assert resp.status_code == STATUS_404


def test_memory_query(client, mock_engine):  # noqa: ARG001
    resp = client.post("/api/v1/memory/query", json={"limit": 10})
    assert resp.status_code == STATUS_200
    assert isinstance(resp.json(), list)


def test_decision(client, mock_engine):  # noqa: ARG001
    resp = client.post("/api/v1/decision", json={"context": {}, "options": ["a", "b"]})
    assert resp.status_code == STATUS_200
    assert resp.json()["decision"] == "option_a"


def test_decision_503(client, mock_engine):  # noqa: ARG001
    engine, *_ = mock_engine
    engine.get_component.side_effect = lambda _: None
    resp = client.post("/api/v1/decision", json={"context": {}, "options": ["a"]})
    assert resp.status_code == STATUS_503


def test_health(client):
    resp = client.get("/api/v1/health")
    assert resp.status_code == STATUS_200
    assert resp.json()["healthy"] is True


def test_health_uninitialized(client, mock_engine):
    engine, *_ = mock_engine

    routes._engine[0] = None
    resp = client.get("/api/v1/health")
    assert resp.status_code == STATUS_200
    assert resp.json()["healthy"] is False
    set_engine(engine)


def test_stats(client):
    resp = client.get("/api/v1/stats")
    assert resp.status_code == STATUS_200
