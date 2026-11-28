"""Tests for DrainShutdown error/timeout/cancel paths."""

import asyncio
import logging

import pytest

from shrp.core.config import TasksConfig
from shrp.tasks import Priority, Task, TaskManager, TaskStatus

TIMEOUT = 5
EXPECTED_CANCELLED = 2


def make_config(**kwargs):
    defaults = {
        "max_workers": 1,
        "queue_size": 10,
        "default_task_timeout": 5.0,
        "result_ttl": 3600.0,
        "max_results": 10000,
    }
    defaults.update(kwargs)
    return TasksConfig(**defaults)


async def _start_blocker(manager, started, release):
    async def blocker():
        started.set()
        await release.wait()

    await manager.submit_task(Task(coro=blocker(), priority=Priority.NORMAL, task_id="blocker"))
    await asyncio.wait_for(started.wait(), TIMEOUT)


@pytest.mark.asyncio
async def test_drain_timeout_sets_timed_out():
    manager = TaskManager(make_config())
    await manager.start()
    started, release = asyncio.Event(), asyncio.Event()
    try:
        await _start_blocker(manager, started, release)
        result = await asyncio.wait_for(manager.shutdown(timeout=0.3), TIMEOUT)
        assert result.timed_out is True
        assert result.success is False
        assert manager._drain_shutdown.accepting is False
    finally:
        release.set()


@pytest.mark.asyncio
@pytest.mark.filterwarnings("ignore:coroutine .* was never awaited:RuntimeWarning")
async def test_cancel_queued_cancels_pending_and_times_out_on_busy_worker():
    manager = TaskManager(make_config())
    await manager.start()
    started, release = asyncio.Event(), asyncio.Event()

    async def noop():
        return None

    try:
        await _start_blocker(manager, started, release)
        await manager.submit_task(Task(coro=noop(), priority=Priority.LOW, task_id="q1"))
        await manager.submit_task(Task(coro=noop(), priority=Priority.LOW, task_id="q2"))

        result = await asyncio.wait_for(manager.shutdown(cancel_queued=True, timeout=0.3), TIMEOUT)

        assert result.cancelled_count == EXPECTED_CANCELLED
        assert result.timed_out is True  # worker still busy with blocker
        assert manager.get_task("q1").status == TaskStatus.CANCELLED
        assert manager.get_task("q2").status == TaskStatus.CANCELLED
    finally:
        release.set()
        for task_id in ("q1", "q2"):
            info = manager.get_task(task_id)
            if info is not None:
                info.task.coro.close()


@pytest.mark.asyncio
async def test_drain_exception_returns_failed_result(monkeypatch):
    manager = TaskManager(make_config())
    await manager.start()

    async def boom(_timeout, _stats):
        raise RuntimeError("drain exploded")  # noqa: TRY003

    monkeypatch.setattr(manager._drain_shutdown, "_wait_for_drain", boom)

    result = await asyncio.wait_for(manager.shutdown(), TIMEOUT)

    assert result.success is False
    assert "Drain shutdown error" in result.errors


@pytest.mark.asyncio
async def test_drain_cancellation_is_propagated(monkeypatch):
    manager = TaskManager(make_config())
    await manager.start()

    async def cancelled(_timeout, _stats):
        raise asyncio.CancelledError

    monkeypatch.setattr(manager._drain_shutdown, "_wait_for_drain", cancelled)

    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(manager.shutdown(), TIMEOUT)


@pytest.mark.asyncio
async def test_worker_shutdown_timeout_cancels_busy_worker():
    manager = TaskManager(make_config())
    await manager.start()
    started, release = asyncio.Event(), asyncio.Event()
    try:
        await _start_blocker(manager, started, release)

        await asyncio.wait_for(manager._worker_pool.shutdown(worker_timeout=0.2), TIMEOUT)

        assert manager._worker_pool.workers == []
        # a cancelled in-flight task must not be left looking like it is still running
        assert manager.get_task("blocker").status != TaskStatus.RUNNING
    finally:
        release.set()


@pytest.mark.asyncio
async def test_worker_shutdown_survives_queue_close_failure(monkeypatch, caplog):
    manager = TaskManager(make_config())
    await manager.start()

    async def boom():
        raise RuntimeError("close failed")  # noqa: TRY003

    monkeypatch.setattr(manager._queue, "close", boom)

    with caplog.at_level(logging.ERROR):
        await asyncio.wait_for(manager._worker_pool.shutdown(worker_timeout=0.2), TIMEOUT)

    assert "Failed to close queue during worker shutdown" in caplog.text
    assert manager._worker_pool.workers == []
