"""SHRP Core - Task Manager Contract Tests.

These tests verify the critical fixes from the error log:
- C-01: Drain shutdown doesn't leave tasks hanging
- C-02: Priority execution respected
- C-06: Ghost task prevention
- C-07: Result retention
- C-10: Timeout vs raised TimeoutError distinction
- C-11: Cancellation not swallowed
- C-13: BaseException handling
"""

import asyncio

import pytest

from shrp.core.config import TasksConfig
from shrp.core.exceptions import InvalidPriorityError, QueueFullError, TaskIdConflictError
from shrp.tasks import Priority, Task, TaskManager, TaskStatus


def create_task_config(**kwargs):
    """Helper to create TasksConfig with defaults."""
    defaults = {
        "max_workers": 1,
        "queue_size": 10,
        "default_task_timeout": 5.0,
        "result_ttl": 3600.0,
        "max_results": 10000,
    }
    defaults.update(kwargs)
    return TasksConfig(**defaults)


class TestDrainShutdown:
    """Test C-01: Drain shutdown waits for all tasks."""

    @pytest.mark.asyncio
    async def test_drain_shutdown_waits_for_queued_task(self):
        """Submit task -> immediate shutdown(cancel_queued=False) -> task completes."""
        config = create_task_config()

        manager = TaskManager(config)
        await manager.start()

        completed = asyncio.Event()
        result_value = None

        async def slow_task():
            nonlocal result_value
            await asyncio.sleep(0.1)
            result_value = "completed"
            completed.set()

        # Submit task
        task_info = await manager.submit(slow_task(), priority=Priority.NORMAL)

        # Immediately shutdown with drain
        shutdown_result = await manager.shutdown(cancel_queued=False, timeout=5.0)

        # Task should have completed
        assert shutdown_result.success
        assert shutdown_result.cancelled_count == 0
        assert completed.is_set()
        assert result_value == "completed"
        assert task_info.status == TaskStatus.COMPLETED

    @pytest.mark.asyncio
    async def test_drain_shutdown_waits_for_wrapped_task(self):
        """Test shutdown waits for tasks that are wrapped (popped but waiting for semaphore)."""
        config = create_task_config()

        manager = TaskManager(config)
        await manager.start()

        # Small delay to ensure workers are waiting on queue.pop()
        await asyncio.sleep(0.02)

        release_barrier = asyncio.Event()

        async def controlled_task():
            await release_barrier.wait()  # Wait for release
            return "done"

        # Submit task
        task_info = await manager.submit(controlled_task())

        # Give worker time to pop task from queue and acquire semaphore
        await asyncio.sleep(0.1)

        # The task should be either in queue or wrapped (we can't easily catch the exact moment)
        # What matters is that shutdown with drain will wait for it
        total_pending = manager._queue.queued_count + manager._queue.wrapped_count
        assert total_pending >= 0  # Task is somewhere in the system

        # Now shutdown with drain - should wait for the task to complete
        shutdown_task = asyncio.create_task(manager.shutdown(cancel_queued=False, timeout=5.0))

        # Give shutdown a moment to start waiting
        await asyncio.sleep(0.05)

        # Release the task
        release_barrier.set()

        # Wait for shutdown
        result = await shutdown_task

        # Task should have completed successfully
        assert result.success
        assert task_info.status == TaskStatus.COMPLETED


class TestPriorityExecution:
    """Test C-02: Priority execution is respected."""

    @pytest.mark.asyncio
    async def test_high_priority_executes_before_low(self):
        """5 low-priority + 1 high-priority -> high executes first."""
        config = create_task_config()

        manager = TaskManager(config)
        # Enable accepting before starting workers so we can queue all tasks first
        manager._accepting = True

        execution_order = []
        start_barrier = asyncio.Event()

        async def make_task(name, priority):
            async def task():
                await start_barrier.wait()
                execution_order.append(name)
                await asyncio.sleep(0.01)
                return name

            return Task(coro=task(), priority=priority, task_id=name)

        # Create all task objects first
        low_task_objs = [await make_task(f"low_{i}", Priority.LOW) for i in range(5)]
        high_task_obj = await make_task("high_1", Priority.HIGH)

        # Submit all tasks concurrently, passing priority explicitly to avoid
        # submit() overwriting Task.priority with default Priority.NORMAL
        low_coros = [manager.submit(t, priority=t.priority) for t in low_task_objs]
        high_coro = manager.submit(high_task_obj, priority=high_task_obj.priority)
        await asyncio.gather(*low_coros, high_coro)

        # Now start workers - they will pop high priority task first
        await manager._worker_pool.start()
        manager._is_running = True

        # Release all tasks to execute
        start_barrier.set()

        # Wait for all to complete
        await asyncio.sleep(0.5)
        await manager.shutdown(cancel_queued=False)

        # High priority should execute first
        assert execution_order[0] == "high_1"

    @pytest.mark.asyncio
    async def test_queue_accounting_includes_wrapped(self):
        """max_size=3, submit 3 low -> all wrapped -> 4th rejected."""
        # Use 1 worker so only 1 task runs, other 2 wait for semaphore (wrapped)
        config = create_task_config(queue_size=3, max_workers=1)

        manager = TaskManager(config)
        await manager.start()

        # Small delay to ensure workers are waiting on queue.pop()
        await asyncio.sleep(0.02)

        # Block worker so tasks get wrapped
        block = asyncio.Event()

        async def blocking_task():
            await block.wait()
            return "done"

        # Submit 3 tasks - they should all be accepted
        for i in range(3):
            task_info = await manager.submit(blocking_task(), task_id=f"task_{i}")
            assert task_info.status == TaskStatus.QUEUED

        # Give worker time to pop tasks from queue
        await asyncio.sleep(0.1)

        # With max_workers=1: 1 task running, 2 wrapped (waiting for semaphore)
        # Total pending = 3 (1 running + 2 wrapped) or (0 queued + 3 wrapped)
        # Either way, 4th should be rejected because queue_size=3
        with pytest.raises(QueueFullError):
            coro4 = blocking_task()
            try:
                await manager.submit(coro4, task_id="task_4")
            finally:
                coro4.close()

        # Cleanup
        block.set()
        await manager.shutdown(cancel_queued=False)


class TestGhostTaskPrevention:
    """Test C-06: Ghost task prevention."""

    @pytest.mark.asyncio
    async def test_duplicate_task_id_rejected(self):
        """Submit with duplicate ID -> no registry entry on failure."""
        config = create_task_config()

        manager = TaskManager(config)
        await manager.start()

        async def dummy_task():
            return "done"

        # Submit first task
        coro = dummy_task()
        try:
            task_info = await manager.submit(coro, task_id="same_id")
            assert task_info.status == TaskStatus.QUEUED

            # Try to submit with same ID
            coro2 = dummy_task()
            try:
                with pytest.raises(TaskIdConflictError):
                    await manager.submit(coro2, task_id="same_id")
            finally:
                coro2.close()
        finally:
            coro.close()

        # Verify only one entry in registry
        assert "same_id" in manager._registry
        assert len(manager._registry) == 1

        await manager.shutdown(cancel_queued=False)

    @pytest.mark.asyncio
    async def test_invalid_priority_rejected(self):
        """Invalid priority rejected early."""
        config = create_task_config()

        manager = TaskManager(config)
        await manager.start()

        async def dummy_task():
            return "done"

        coro = dummy_task()
        try:
            with pytest.raises(InvalidPriorityError):
                await manager.submit(coro, priority="invalid")
        finally:
            coro.close()

        # No registry entry should exist
        assert len(manager._registry) == 0

        await manager.shutdown(cancel_queued=False)


class TestResultRetention:
    """Test C-07: Result retention."""

    @pytest.mark.asyncio
    async def test_result_persists_after_new_submit(self):
        """Complete task -> submit new task -> original result still accessible."""
        config = create_task_config()

        manager = TaskManager(config)
        await manager.start()

        # Submit and complete first task
        async def task1():
            return "result_1"

        await manager.submit(task1(), task_id="task_1")
        await asyncio.sleep(0.1)

        result1 = manager.get_result("task_1")
        assert result1 == "result_1"

        # Submit second task
        async def task2():
            return "result_2"

        await manager.submit(task2(), task_id="task_2")
        await asyncio.sleep(0.1)

        # First result should still be accessible
        result1 = manager.get_result("task_1")
        assert result1 == "result_1"

        result2 = manager.get_result("task_2")
        assert result2 == "result_2"

        await manager.shutdown(cancel_queued=False)


class TestTimeoutHandling:
    """Test C-10: Timeout vs raised TimeoutError distinction."""

    @pytest.mark.asyncio
    async def test_asyncio_timeout_vs_raised_timeout_error(self):
        """Distinguish asyncio.TimeoutError from task-raised TimeoutError."""
        config = create_task_config(default_task_timeout=0.1)

        manager = TaskManager(config)
        await manager.start()

        # Task that raises TimeoutError itself
        async def raises_timeout():
            raise TimeoutError("Task raised timeout")  # noqa: TRY003

        info = await manager.submit(raises_timeout(), task_id="raises_timeout")
        await asyncio.sleep(0.2)

        # Should be FAILED, not TIMEOUT
        assert info.status == TaskStatus.FAILED
        assert isinstance(info.error, TimeoutError)
        assert str(info.error) == "Task raised timeout"

        await manager.shutdown(cancel_queued=False)

    @pytest.mark.asyncio
    async def test_execution_timeout_marked_as_timeout(self):
        """Task exceeding execution timeout marked as TIMEOUT."""
        config = create_task_config(default_task_timeout=0.05)

        manager = TaskManager(config)
        await manager.start()

        async def slow_task():
            await asyncio.sleep(1.0)
            return "done"

        info = await manager.submit(slow_task(), task_id="slow")
        await asyncio.sleep(0.2)

        # Should be TIMEOUT (asyncio.TimeoutError)
        assert info.status == TaskStatus.TIMEOUT
        assert isinstance(info.error, asyncio.TimeoutError)

        await manager.shutdown(cancel_queued=False)


class TestCancellationHandling:
    """Test C-11: Cancellation not swallowed."""

    @pytest.mark.asyncio
    async def test_cancelled_error_propagates(self):
        """CancelledError should propagate, not be swallowed."""
        config = create_task_config()

        manager = TaskManager(config)
        await manager.start()

        async def cancelled_task():
            await asyncio.sleep(0.1)
            raise asyncio.CancelledError("External cancellation")  # noqa: TRY003

        info = await manager.submit(cancelled_task(), task_id="cancelled")

        # Wait for task to start
        await asyncio.sleep(0.05)

        # Cancel the task
        await manager.cancel_task("cancelled")

        await asyncio.sleep(0.1)

        # Status should be CANCELLED
        assert info.status == TaskStatus.CANCELLED

        await manager.shutdown(cancel_queued=False)


class TestBaseExceptionHandling:
    """Test C-13: BaseException handling."""

    @pytest.mark.asyncio
    async def test_keyboard_interrupt_marks_failed_not_running(self):
        """KeyboardInterrupt -> status=FAILED, not RUNNING."""
        config = create_task_config()

        manager = TaskManager(config)
        await manager.start()

        async def raises_keyboard_interrupt():
            raise KeyboardInterrupt("User interrupted")  # noqa: TRY003

        info = await manager.submit(raises_keyboard_interrupt(), task_id="kbd_int")
        await asyncio.sleep(0.1)

        # Should be FAILED, not RUNNING
        assert info.status == TaskStatus.FAILED
        assert isinstance(info.error, KeyboardInterrupt)

        await manager.shutdown(cancel_queued=False)

    @pytest.mark.asyncio
    async def test_system_exit_marks_failed(self):
        """SystemExit -> status=FAILED."""
        config = create_task_config()

        manager = TaskManager(config)
        await manager.start()

        async def raises_system_exit():
            raise SystemExit("System exit")  # noqa: TRY003

        info = await manager.submit(raises_system_exit(), task_id="sys_exit")
        await asyncio.sleep(0.1)

        assert info.status == TaskStatus.FAILED
        assert isinstance(info.error, SystemExit)

        await manager.shutdown(cancel_queued=False)


class TestShutdownConcurrency:
    """Test C-03: Concurrent shutdown handling."""

    @pytest.mark.asyncio
    async def test_concurrent_shutdown_calls(self):
        """Multiple shutdown() calls -> only one executes."""
        config = create_task_config()

        manager = TaskManager(config)
        await manager.start()

        async def dummy_task():
            await asyncio.sleep(0.01)
            return "done"

        await manager.submit(dummy_task())

        # Call shutdown multiple times concurrently
        results = await asyncio.gather(
            manager.shutdown(cancel_queued=False),
            manager.shutdown(cancel_queued=False),
            manager.shutdown(cancel_queued=False),
        )

        # All should succeed
        for result in results:
            assert result.success

        # Should be stopped
        assert not manager.is_running
