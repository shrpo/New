"""Regression tests for the v0.4.8 fixes."""

import asyncio

import pytest

from shrp.core.config import TasksConfig
from shrp.core.exceptions import TaskTimeoutError
from shrp.modules import ModuleManager
from shrp.tasks import Priority, Task, TaskManager, TaskStatus

TIMEOUT = 5
ANSWER = 42


def _cfg(**kwargs):
    defaults = {
        "max_workers": 1,
        "queue_size": 10,
        "default_task_timeout": 5.0,
        "result_ttl": 3600.0,
        "max_results": 10000,
    }
    defaults.update(kwargs)
    return TasksConfig(**defaults)


@pytest.mark.asyncio
async def test_cancelled_queued_task_is_not_executed():
    manager = TaskManager(_cfg())
    await manager.start()
    started, release = asyncio.Event(), asyncio.Event()
    ran = []

    async def blocker():
        started.set()
        await release.wait()

    async def victim():
        ran.append("ran")

    try:
        await manager.submit_task(Task(coro=blocker(), priority=Priority.NORMAL, task_id="b"))
        await asyncio.wait_for(started.wait(), TIMEOUT)
        await manager.submit_task(Task(coro=victim(), priority=Priority.LOW, task_id="victim"))
        assert await manager.cancel_task("victim") is True
        release.set()
        result = await asyncio.wait_for(manager.shutdown(timeout=3.0), TIMEOUT)

        assert result.success is True
        assert ran == []
        assert manager.get_task("victim").status == TaskStatus.CANCELLED
    finally:
        release.set()


@pytest.mark.asyncio
async def test_drain_shutdown_stops_idle_workers():
    manager = TaskManager(_cfg(max_workers=2))
    await manager.start()
    workers = list(manager._worker_pool.workers)
    try:
        result = await asyncio.wait_for(manager.shutdown(), TIMEOUT)
        assert result.success is True
        assert all(w._task is None or w._task.done() for w in workers)
    finally:
        for w in workers:
            await w.shutdown(0.2)


@pytest.mark.asyncio
async def test_initialize_single_module_does_not_deadlock(test_config):
    manager = ModuleManager(test_config.modules)

    async def init_fn(_instance):
        return None

    async def shutdown_fn(_instance):
        return None

    manager.register("mod1", "1", init_fn, shutdown_fn)
    await asyncio.wait_for(manager.initialize("mod1"), 2)
    await manager.shutdown_all()


@pytest.mark.asyncio
async def test_wait_for_completion_returns_result():
    manager = TaskManager(_cfg())
    await manager.start()

    async def work():
        await asyncio.sleep(0.05)
        return ANSWER

    try:
        await manager.submit_task(Task(coro=work(), priority=Priority.NORMAL, task_id="w"))
        assert await manager.wait_for_completion("w", timeout=TIMEOUT) == ANSWER
    finally:
        await manager.shutdown(timeout=2.0)


@pytest.mark.asyncio
async def test_wait_for_completion_times_out_on_running_task():
    manager = TaskManager(_cfg())
    await manager.start()
    started, release = asyncio.Event(), asyncio.Event()

    async def blocker():
        started.set()
        await release.wait()

    try:
        await manager.submit_task(Task(coro=blocker(), priority=Priority.NORMAL, task_id="b"))
        await asyncio.wait_for(started.wait(), TIMEOUT)
        with pytest.raises(TaskTimeoutError):
            await manager.wait_for_completion("b", timeout=0.1)
    finally:
        release.set()
        await manager.shutdown(timeout=2.0)
