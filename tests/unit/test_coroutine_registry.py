"""Tests for the coroutine registry."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from shrp.core.exceptions import InvalidPriorityError
from shrp.tasks import (
    CoroutineAlreadyRegisteredError,
    CoroutineNotFoundError,
    CoroutineRegistry,
    InvalidCoroutineError,
    Priority,
)

SAMPLE_TIMEOUT = 5.0
ARG_VALUE = 42


async def _sample(value=1):
    return value


async def _slow():
    await asyncio.sleep(1.0)
    return "done"


def test_register_stores_metadata():
    registry = CoroutineRegistry()
    spec = registry.register(
        "sample", _sample, description="a sample", timeout=5.0, priority=Priority.HIGH
    )
    assert spec.name == "sample"
    assert spec.description == "a sample"
    assert spec.timeout == SAMPLE_TIMEOUT
    assert spec.priority is Priority.HIGH
    assert registry.get("sample") is spec
    assert registry.list() == ["sample"]


def test_register_rejects_non_coroutine():
    registry = CoroutineRegistry()

    def not_async():
        return 1

    with pytest.raises(InvalidCoroutineError):
        registry.register("bad", not_async)


def test_register_rejects_duplicate():
    registry = CoroutineRegistry()
    registry.register("sample", _sample)
    with pytest.raises(CoroutineAlreadyRegisteredError):
        registry.register("sample", _sample)
    # replace allows override
    new_spec = registry.register("sample", _sample, replace=True)
    assert registry.get("sample") is new_spec


def test_unregister():
    registry = CoroutineRegistry()
    registry.register("sample", _sample)
    assert registry.unregister("sample") is True
    assert registry.unregister("sample") is False
    assert registry.list() == []


def test_register_all_and_describe():
    registry = CoroutineRegistry()
    registry.register_all({"a": _sample, "b": _slow}, description="bulk")
    assert sorted(registry.list()) == ["a", "b"]
    described = {d["name"]: d for d in registry.describe()}
    assert described["a"]["description"] == "bulk"
    assert described["a"]["priority"] == "NORMAL"


def test_register_coerces_int_priority():
    registry = CoroutineRegistry()
    spec = registry.register("sample", _sample, priority=100)
    assert spec.priority is Priority.HIGH
    with pytest.raises(InvalidPriorityError):
        registry.register("bad", _sample, priority=75)


async def test_execute_direct_returns_result():
    registry = CoroutineRegistry()
    registry.register("sample", _sample)
    assert await registry.execute("sample", ARG_VALUE) == ARG_VALUE


async def test_execute_direct_timeout():
    registry = CoroutineRegistry()
    registry.register("slow", _slow, timeout=0.05)
    with pytest.raises(asyncio.TimeoutError):
        await registry.execute("slow")


async def test_execute_via_task_manager():
    registry = CoroutineRegistry()
    registry.register("sample", _sample)
    manager = MagicMock()
    info = MagicMock()
    manager.submit = AsyncMock(return_value=info)
    result = await registry.execute("sample", task_manager=manager, task_id="t1")
    assert result is info
    manager.submit.assert_awaited_once()
    _, kwargs = manager.submit.call_args
    assert kwargs["task_id"] == "t1"
    assert kwargs["priority"] is Priority.NORMAL


async def test_execute_not_found():
    registry = CoroutineRegistry()
    with pytest.raises(CoroutineNotFoundError):
        await registry.execute("missing")


async def test_execute_attached_manager():
    registry = CoroutineRegistry()
    registry.register("sample", _sample)
    manager = MagicMock()

    async def _capture(coro, **kwargs):  # noqa: ARG001
        coro.close()
        return "submitted"

    manager.submit = _capture
    registry.attach_task_manager(manager)
    assert await registry.execute("sample") == "submitted"


async def test_lifecycle():
    registry = CoroutineRegistry()
    assert registry.health_check() is False
    registry.register("sample", _sample)
    await registry.initialize()
    assert registry.health_check() is True
    await registry.shutdown()
    assert registry.health_check() is False
    assert registry.list() == []
