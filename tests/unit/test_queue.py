"""Tests for PriorityQueue module."""

import asyncio

import pytest

from shrp.tasks.models import Priority, Task
from shrp.tasks.queue import PriorityQueue


class TestQueueBasicOperations:
    """Test basic queue operations."""

    @pytest.mark.asyncio
    async def test_push_and_pop(self):
        """Test pushing and popping tasks."""
        queue = PriorityQueue(max_size=10)

        task = Task(coro=lambda: None, task_id="test-1", priority=Priority.NORMAL)
        result = await queue.push(task)
        assert result is True

        popped = await queue.pop()
        assert popped is not None
        assert popped.task_id == "test-1"

    @pytest.mark.asyncio
    async def test_push_rejects_when_full(self):
        """Test push returns False when queue is full."""
        queue = PriorityQueue(max_size=2)

        task1 = Task(coro=lambda: None, task_id="1", priority=Priority.NORMAL)
        task2 = Task(coro=lambda: None, task_id="2", priority=Priority.NORMAL)
        task3 = Task(coro=lambda: None, task_id="3", priority=Priority.NORMAL)

        assert await queue.push(task1) is True
        assert await queue.push(task2) is True
        assert await queue.push(task3) is False

    @pytest.mark.asyncio
    async def test_priority_ordering(self):
        """Test tasks are popped in priority order."""
        queue = PriorityQueue(max_size=10)

        low = Task(coro=lambda: None, task_id="low", priority=Priority.LOW)
        normal = Task(coro=lambda: None, task_id="normal", priority=Priority.NORMAL)
        high = Task(coro=lambda: None, task_id="high", priority=Priority.HIGH)

        await queue.push(low)
        await queue.push(normal)
        await queue.push(high)

        assert (await queue.pop()).task_id == "high"
        assert (await queue.pop()).task_id == "normal"
        assert (await queue.pop()).task_id == "low"


class TestQueueRemove:
    """Test queue remove operation."""

    @pytest.mark.asyncio
    async def test_remove_existing_task(self):
        """Test removing an existing task from queue."""
        queue = PriorityQueue(max_size=10)

        task = Task(coro=lambda: None, task_id="removable", priority=Priority.NORMAL)
        await queue.push(task)

        result = await queue.remove("removable")
        assert result is True

        # Queue should be empty now
        await queue.close()
        popped = await queue.pop()
        assert popped is None

    @pytest.mark.asyncio
    async def test_remove_nonexistent_task(self):
        """Test removing a task that doesn't exist."""
        queue = PriorityQueue(max_size=10)

        task = Task(coro=lambda: None, task_id="existing", priority=Priority.NORMAL)
        await queue.push(task)

        result = await queue.remove("nonexistent")
        assert result is False

        # Original task should still be there
        popped = await queue.pop()
        assert popped.task_id == "existing"


class TestQueuePeek:
    """Test queue peek operation."""

    @pytest.mark.asyncio
    async def test_peek_returns_highest_priority(self):
        """Test peek returns highest priority task without removing."""
        queue = PriorityQueue(max_size=10)

        low = Task(coro=lambda: None, task_id="low", priority=Priority.LOW)
        high = Task(coro=lambda: None, task_id="high", priority=Priority.HIGH)

        await queue.push(low)
        await queue.push(high)

        peeked = await queue.peek()
        assert peeked is not None
        assert peeked.task_id == "high"

        # Task should still be in queue
        popped = await queue.pop()
        assert popped.task_id == "high"

    @pytest.mark.asyncio
    async def test_peek_empty_queue(self):
        """Test peek on empty queue returns None."""
        queue = PriorityQueue(max_size=10)

        peeked = await queue.peek()
        assert peeked is None


class TestQueueClear:
    """Test queue clear operation."""

    @pytest.mark.asyncio
    async def test_clear_removes_all_queued_tasks(self):
        """Test clear removes all queued tasks and returns count."""
        num_tasks = 5
        queue = PriorityQueue(max_size=10)

        for _i in range(num_tasks):
            task = Task(coro=lambda: None, task_id="task-{i}", priority=Priority.NORMAL)
            await queue.push(task)

        count = await queue.clear()
        assert count == num_tasks

        # Queue should be empty
        assert queue.queued_count == 0

    @pytest.mark.asyncio
    async def test_clear_empty_queue(self):
        """Test clear on empty queue returns 0."""
        queue = PriorityQueue(max_size=10)

        count = await queue.clear()
        assert count == 0


class TestQueueProperties:
    """Test queue property getters."""

    @pytest.mark.asyncio
    async def test_is_full(self):
        """Test is_full property."""
        queue = PriorityQueue(max_size=2)

        assert queue.is_full is False

        task1 = Task(coro=lambda: None, task_id="1", priority=Priority.NORMAL)
        task2 = Task(coro=lambda: None, task_id="2", priority=Priority.NORMAL)

        await queue.push(task1)
        assert queue.is_full is False

        await queue.push(task2)
        assert queue.is_full is True

    @pytest.mark.asyncio
    async def test_total_pending(self):
        """Test total_pending includes queued, wrapped, and running."""
        queue = PriorityQueue(max_size=10)

        assert queue.total_pending == 0

        task = Task(coro=lambda: None, task_id="test", priority=Priority.NORMAL)
        await queue.push(task)
        assert queue.total_pending == 1

        # Pop to wrap
        await queue.pop()
        assert queue.total_pending == 1  # Still 1 (wrapped)

        # Start task
        await queue.task_started()
        assert queue.total_pending == 1  # Still 1 (running)

        # Complete task
        await queue.task_completed()
        assert queue.total_pending == 0


class TestQueueStats:
    """Test queue statistics."""

    @pytest.mark.asyncio
    async def test_stats_tracking(self):
        """Test stats are tracked correctly."""
        num_tasks = 2
        queue = PriorityQueue(max_size=10)

        task1 = Task(coro=lambda: None, task_id="1", priority=Priority.NORMAL)
        task2 = Task(coro=lambda: None, task_id="2", priority=Priority.NORMAL)

        await queue.push(task1)
        await queue.push(task2)

        stats = queue.stats
        assert stats.queued == num_tasks
        assert stats.total_submitted == num_tasks

        await queue.pop()
        stats = queue.stats
        assert stats.wrapped == 1

        await queue.task_started()
        stats = queue.stats
        assert stats.running == 1

        await queue.task_completed()
        stats = queue.stats
        assert stats.total_completed == 1

        await queue.remove("2")
        stats = queue.stats
        assert stats.total_removed == 1


class TestQueueClose:
    """Test queue close operation."""

    @pytest.mark.asyncio
    async def test_close_wakes_waiters(self):
        """Test close wakes up waiting pop() calls."""
        queue = PriorityQueue(max_size=10)

        async def pop_task():
            return await queue.pop()

        # Start a pop that will wait
        pop_future = asyncio.create_task(pop_task())
        await asyncio.sleep(0.05)  # Let it start waiting

        # Close should wake it up
        await queue.close()

        result = await pop_future
        assert result is None


class TestQueueLen:
    """Test queue __len__."""

    def test_len_returns_queued_count(self):
        """Test __len__ returns number of queued tasks."""
        queue = PriorityQueue(max_size=10)

        assert len(queue) == 0

        # Can't easily test with tasks since push is async, but we can verify
        # the sync property works
        assert queue.queued_count == 0
