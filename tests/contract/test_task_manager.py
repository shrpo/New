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

from shrp.tasks import TaskManager, Task, Priority, TaskStatus, ShutdownResult
from shrp.core.config import TasksConfig


class TestDrainShutdown:
    """Test C-01: Drain shutdown waits for all tasks."""
    
    @pytest.mark.asyncio
    async def test_drain_shutdown_waits_for_queued_task(self, test_config):
        """Submit task -> immediate shutdown(cancel_queued=False) -> task completes."""
        config = test_config.tasks
        config.max_workers = 1
        config.queue_size = 10
        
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
    async def test_drain_shutdown_waits_for_wrapped_task(self, test_config):
        """Test shutdown waits for tasks that are wrapped (popped but waiting for semaphore)."""
        config = test_config.tasks
        config.max_workers = 1
        config.queue_size = 10
        
        manager = TaskManager(config)
        await manager.start()
        
        # Use a semaphore to control execution
        start_barrier = asyncio.Event()
        release_barrier = asyncio.Event()
        
        async def controlled_task():
            start_barrier.set()  # Signal we're about to wait
            await release_barrier.wait()  # Wait for release
            return "done"
        
        # Submit task
        task_info = await manager.submit(controlled_task())
        
        # Wait for task to be wrapped (popped from queue)
        await start_barrier.wait()
        
        # Verify it's wrapped (not in queue, but in wrapped count)
        assert manager._queue.queued_count == 0
        assert manager._queue.wrapped_count == 1
        
        # Now shutdown with drain - should wait for wrapped task
        shutdown_task = asyncio.create_task(manager.shutdown(cancel_queued=False, timeout=5.0))
        
        # Give shutdown a moment to start waiting
        await asyncio.sleep(0.05)
        
        # Release the task
        release_barrier.set()
        
        # Wait for shutdown
        result = await shutdown_task
        
        assert result.success
        assert task_info.status == TaskStatus.COMPLETED


class TestPriorityExecution:
    """Test C-02: Priority execution is respected."""
    
    @pytest.mark.asyncio
    async def test_high_priority_executes_before_low(self, test_config):
        """5 low-priority + 1 high-priority -> high executes first."""
        config = test_config.tasks
        config.max_workers = 1
        config.queue_size = 10
        
        manager = TaskManager(config)
        await manager.start()
        
        execution_order = []
        
        async def make_task(name, priority):
            async def task():
                execution_order.append(name)
                await asyncio.sleep(0.01)
                return name
            return Task(coro=task(), priority=priority, task_id=name)
        
        # Submit 5 low priority tasks
        for i in range(5):
            await manager.submit_task(await make_task(f"low_{i}", Priority.LOW))
        
        # Submit 1 high priority task
        await manager.submit_task(await make_task("high_1", Priority.HIGH))
        
        # Wait for all to complete
        await asyncio.sleep(0.5)
        await manager.shutdown(cancel_queued=False)
        
        # High priority should execute first
        assert execution_order[0] == "high_1"
    
    @pytest.mark.asyncio
    async def test_queue_accounting_includes_wrapped(self, test_config):
        """max_size=3, submit 3 low -> all wrapped -> 4th rejected."""
        config = test_config.tasks
        config.max_workers = 1
        config.queue_size = 3
        
        manager = TaskManager(config)
        await manager.start()
        
        # Block worker so tasks get wrapped
        block = asyncio.Event()
        
        async def blocking_task():
            await block.wait()
            return "done"
        
        # Submit 3 tasks - they should all be accepted and wrapped
        for i in range(3):
            task_info = await manager.submit(blocking_task(), task_id=f"task_{i}")
            assert task_info.status == TaskStatus.QUEUED
        
        # Verify all 3 are wrapped
        assert manager._queue.queued_count == 0
        assert manager._queue.wrapped_count == 3
        assert manager._queue.total_pending == 3
        
        # 4th should be rejected
        from shrp.core.exceptions import QueueFullError
        with pytest.raises(QueueFullError):
            await manager.submit(blocking_task(), task_id="task_4")
        
        # Cleanup
        block.set()
        await manager.shutdown(cancel_queued=False)


class TestGhostTaskPrevention:
    """Test C-06: Ghost task prevention."""
    
    @pytest.mark.asyncio
    async def test_duplicate_task_id_rejected(self, test_config):
        """Submit with duplicate ID -> no registry entry on failure."""
        config = test_config.tasks
        config.max_workers = 1
        config.queue_size = 10
        
        manager = TaskManager(config)
        await manager.start()
        
        async def dummy_task():
            return "done"
        
        # Submit first task
        task_info = await manager.submit(dummy_task(), task_id="same_id")
        assert task_info.status == TaskStatus.QUEUED
        
        # Try to submit with same ID
        from shrp.core.exceptions import TaskIdConflictError
        with pytest.raises(TaskIdConflictError):
            await manager.submit(dummy_task(), task_id="same_id")
        
        # Verify only one entry in registry
        assert "same_id" in manager._registry
        assert len(manager._registry) == 1
        
        await manager.shutdown(cancel_queued=False)
    
    @pytest.mark.asyncio
    async def test_invalid_priority_rejected(self, test_config):
        """Invalid priority rejected early."""
        config = test_config.tasks
        config.max_workers = 1
        config.queue_size = 10
        
        manager = TaskManager(config)
        await manager.start()
        
        async def dummy_task():
            return "done"
        
        from shrp.core.exceptions import InvalidPriorityError
        with pytest.raises(InvalidPriorityError):
            await manager.submit(dummy_task(), priority="invalid")
        
        # No registry entry should exist
        assert len(manager._registry) == 0
        
        await manager.shutdown(cancel_queued=False)


class TestResultRetention:
    """Test C-07: Result retention."""
    
    @pytest.mark.asyncio
    async def test_result_persists_after_new_submit(self, test_config):
        """Complete task -> submit new task -> original result still accessible."""
        config = test_config.tasks
        config.max_workers = 1
        config.queue_size = 10
        config.result_ttl = 3600
        config.max_results = 1000
        
        manager = TaskManager(config)
        await manager.start()
        
        # Submit and complete first task
        async def task1():
            return "result_1"
        
        info1 = await manager.submit(task1(), task_id="task_1")
        await asyncio.sleep(0.1)
        
        result1 = manager.get_result("task_1")
        assert result1 == "result_1"
        
        # Submit second task
        async def task2():
            return "result_2"
        
        info2 = await manager.submit(task2(), task_id="task_2")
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
    async def test_asyncio_timeout_vs_raised_timeout_error(self, test_config):
        """Distinguish asyncio.TimeoutError from task-raised TimeoutError."""
        config = test_config.tasks
        config.max_workers = 1
        config.queue_size = 10
        config.default_task_timeout = 0.1
        
        manager = TaskManager(config)
        await manager.start()
        
        # Task that raises TimeoutError itself
        async def raises_timeout():
            raise TimeoutError("Task raised timeout")
        
        info = await manager.submit(raises_timeout(), task_id="raises_timeout")
        await asyncio.sleep(0.2)
        
        # Should be FAILED, not TIMEOUT
        assert info.status == TaskStatus.FAILED
        assert isinstance(info.error, TimeoutError)
        assert str(info.error) == "Task raised timeout"
        
        await manager.shutdown(cancel_queued=False)
    
    @pytest.mark.asyncio
    async def test_execution_timeout_marked_as_timeout(self, test_config):
        """Task exceeding execution timeout marked as TIMEOUT."""
        config = test_config.tasks
        config.max_workers = 1
        config.queue_size = 10
        config.default_task_timeout = 0.05
        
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
    async def test_cancelled_error_propagates(self, test_config):
        """CancelledError should propagate, not be swallowed."""
        config = test_config.tasks
        config.max_workers = 1
        config.queue_size = 10
        
        manager = TaskManager(config)
        await manager.start()
        
        async def cancelled_task():
            await asyncio.sleep(0.1)
            raise asyncio.CancelledError("External cancellation")
        
        info = await manager.submit(cancelled_task(), task_id="cancelled")
        
        # Wait for task to start
        await asyncio.sleep(0.05)
        
        # Cancel the task
        manager.cancel_task("cancelled")
        
        await asyncio.sleep(0.1)
        
        # Status should be CANCELLED
        assert info.status == TaskStatus.CANCELLED
        
        await manager.shutdown(cancel_queued=False)


class TestBaseExceptionHandling:
    """Test C-13: BaseException handling."""
    
    @pytest.mark.asyncio
    async def test_keyboard_interrupt_marks_failed_not_running(self, test_config):
        """KeyboardInterrupt -> status=FAILED, not RUNNING."""
        config = test_config.tasks
        config.max_workers = 1
        config.queue_size = 10
        
        manager = TaskManager(config)
        await manager.start()
        
        async def raises_keyboard_interrupt():
            raise KeyboardInterrupt("User interrupted")
        
        info = await manager.submit(raises_keyboard_interrupt(), task_id="kbd_int")
        await asyncio.sleep(0.1)
        
        # Should be FAILED, not RUNNING
        assert info.status == TaskStatus.FAILED
        assert isinstance(info.error, KeyboardInterrupt)
        
        await manager.shutdown(cancel_queued=False)
    
    @pytest.mark.asyncio
    async def test_system_exit_marks_failed(self, test_config):
        """SystemExit -> status=FAILED."""
        config = test_config.tasks
        config.max_workers = 1
        config.queue_size = 10
        
        manager = TaskManager(config)
        await manager.start()
        
        async def raises_system_exit():
            raise SystemExit("System exit")
        
        info = await manager.submit(raises_system_exit(), task_id="sys_exit")
        await asyncio.sleep(0.1)
        
        assert info.status == TaskStatus.FAILED
        assert isinstance(info.error, SystemExit)
        
        await manager.shutdown(cancel_queued=False)


class TestShutdownConcurrency:
    """Test C-03: Concurrent shutdown handling."""
    
    @pytest.mark.asyncio
    async def test_concurrent_shutdown_calls(self, test_config):
        """Multiple shutdown() calls -> only one executes."""
        config = test_config.tasks
        config.max_workers = 1
        config.queue_size = 10
        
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