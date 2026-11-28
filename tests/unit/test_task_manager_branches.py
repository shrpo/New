"""Tests for TaskManager branches not covered by the contract suite."""

import contextlib

import pytest

from shrp.core.exceptions import TaskSubmitError
from shrp.tasks import Task, TaskInfo, TaskManager, TaskStatus


async def _noop():
    return None


class TestStartAndSubmitGuards:
    """Cover start idempotency and submit validation branches."""

    @pytest.mark.asyncio
    async def test_start_is_idempotent(self, task_config):
        manager = TaskManager(task_config)
        await manager.start()
        await manager.start()
        assert manager.is_running is True
        await manager.shutdown()

    @pytest.mark.asyncio
    async def test_submit_rejects_non_positive_timeout(self, task_config):
        manager = TaskManager(task_config)
        await manager.start()
        for bad_timeout in (0, -1):
            coro = _noop()
            with pytest.raises(TaskSubmitError):
                await manager.submit(coro, timeout=bad_timeout)
            coro.close()
        await manager.shutdown()

    @pytest.mark.asyncio
    async def test_submit_rejected_when_not_accepting(self, task_config):
        manager = TaskManager(task_config)
        await manager.start()
        manager.stop_accepting()
        coro = _noop()
        with pytest.raises(TaskSubmitError):
            await manager.submit(coro)
        coro.close()
        await manager.shutdown()


class TestGetTask:
    """Cover get_task lookup branch."""

    @pytest.mark.asyncio
    async def test_get_task_returns_info_or_none(self, task_config):
        manager = TaskManager(task_config)
        assert manager.get_task("nope") is None
        await manager.start()
        info = await manager.submit(_noop(), task_id="t1")
        assert manager.get_task("t1") is info
        await manager.shutdown()


class TestWaitForResult:
    """Cover the synchronous wait_for_result wrapper (sync context)."""

    def test_returns_available_result(self, task_config):
        manager = TaskManager(task_config)
        manager._results.set("t1", "value")
        assert manager.wait_for_result("t1") == "value"

    def test_raises_stored_error(self, task_config):
        manager = TaskManager(task_config)
        info = TaskInfo(task=Task(coro=None, task_id="t1"), status=TaskStatus.FAILED)
        info.error = ValueError("boom")
        manager._registry["t1"] = info
        with pytest.raises(ValueError, match="boom"):
            manager.wait_for_result("t1")

    def test_returns_task_result_when_completed(self, task_config):
        manager = TaskManager(task_config)
        info = TaskInfo(
            task=Task(coro=None, task_id="t1"),
            status=TaskStatus.COMPLETED,
            result="done",
        )
        manager._registry["t1"] = info
        assert manager.wait_for_result("t1") == "done"

    def test_times_out(self, task_config):
        manager = TaskManager(task_config)
        info = TaskInfo(task=Task(coro=None, task_id="t1"), status=TaskStatus.PENDING)
        manager._registry["t1"] = info
        with pytest.raises(TimeoutError):
            manager.wait_for_result("t1", timeout=0.01)


class TestCancelTask:
    """Cover cancel_task branches."""

    @pytest.mark.asyncio
    async def test_cancel_unknown_returns_false(self, task_config):
        manager = TaskManager(task_config)
        await manager.start()
        assert await manager.cancel_task("nope") is False
        await manager.shutdown()

    @pytest.mark.asyncio
    async def test_cancel_queued_then_not_pending(self, task_config):
        manager = TaskManager(task_config)
        info = await manager.submit(_noop(), task_id="c1")
        try:
            assert info.status == TaskStatus.QUEUED
            assert await manager.cancel_task("c1") is True
            assert info.status == TaskStatus.CANCELLED
            assert await manager.cancel_task("c1") is False
        finally:
            with contextlib.suppress(Exception):
                info.task.coro.close()


class TestShutdownAndStats:
    """Cover shutdown-not-started and statistics properties."""

    @pytest.mark.asyncio
    async def test_shutdown_when_not_started(self, task_config):
        manager = TaskManager(task_config)
        result = await manager.shutdown()
        assert result.success is True
        assert result.cancelled_count == 0

    @pytest.mark.asyncio
    async def test_stats_properties(self, task_config):
        manager = TaskManager(task_config)
        await manager.start()
        assert isinstance(manager.queue_stats, dict)
        assert manager.result_store_stats["max_entries"] == task_config.max_results
        worker_stats = manager.worker_stats
        assert worker_stats["total"] == task_config.max_workers
        assert manager.health_check() is True
        await manager.shutdown()
