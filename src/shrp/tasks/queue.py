"""SHRP Core - Priority Queue with Wrapped-Task Accounting (Async)."""

import asyncio
import heapq
import logging
from dataclasses import dataclass

from .models import Task

logger = logging.getLogger(__name__)


@dataclass
class QueueStats:
    """Queue statistics."""

    queued: int = 0
    wrapped: int = 0
    running: int = 0
    total_submitted: int = 0
    total_completed: int = 0
    total_rejected: int = 0
    total_removed: int = 0


class PriorityQueue:
    """
    Async priority queue with wrapped-task accounting.

    Fixes from error log:
    - C-02: Tracks wrapped tasks (popped but waiting for semaphore)
    - C-02: Queue size limit includes both queued AND wrapped tasks
    - C-05: Proper accounting for re-initialization scenarios
    """

    def __init__(self, max_size: int):
        self._max_size = max_size
        self._heap: list[tuple[int, int, Task]] = []  # (priority, seq, task)
        self._seq = 0
        self._wrapped_count = 0
        self._closed = False
        self._lock = asyncio.Lock()
        self._not_empty = asyncio.Condition(self._lock)
        self._stats = QueueStats()

    async def push(self, task: Task) -> bool:
        """
        Add task to queue.

        Returns:
            True if accepted, False if queue full (including wrapped and running tasks)
        """
        async with self._lock:
            # Check total capacity (queued + wrapped + running)
            current_total = len(self._heap) + self._wrapped_count + self._stats.running
            if current_total >= self._max_size:
                self._stats.total_rejected += 1
                reject_msg = (
                    f"Queue full (queued={len(self._heap)}, wrapped={self._wrapped_count}, "
                    f"running={self._stats.running}), rejecting task {task.task_id}"
                )
                logger.debug(reject_msg)
                return False

            # Use negative priority for max-heap behavior (higher priority first)
            # seq ensures FIFO for same priority
            heapq.heappush(self._heap, (-task.priority.value, self._seq, task))
            self._seq += 1
            self._stats.queued = len(self._heap)
            self._stats.total_submitted += 1
            queue_msg = (
                f"Task {task.task_id} queued (priority={task.priority.name}, "
                f"queue={self._stats.queued}, wrapped={self._wrapped_count}, "
                f"running={self._stats.running})"
            )
            logger.debug(queue_msg)

            # Notify waiting workers
            self._not_empty.notify()
            return True

    async def pop(self) -> Task | None:
        """
        Pop highest priority task.

        Waits until a task is available.
        Increments wrapped count - task is now waiting for worker semaphore.
        """
        async with self._not_empty:
            # Wait until there's a task
            while not self._heap:
                if self._closed:
                    return None
                await self._not_empty.wait()

            _, _, task = heapq.heappop(self._heap)
            self._wrapped_count += 1
            self._stats.queued = len(self._heap)
            self._stats.wrapped = self._wrapped_count
            wrap_msg = (
                f"Task {task.task_id} wrapped (queue={self._stats.queued}, "
                f"wrapped={self._wrapped_count})"
            )
            logger.debug(wrap_msg)
            return task

    async def task_started(self) -> None:
        """Call when wrapped task actually starts execution."""
        async with self._lock:
            if self._wrapped_count > 0:
                self._wrapped_count -= 1
                self._stats.wrapped = self._wrapped_count
                self._stats.running += 1
                logger.debug(
                    f"Task started (wrapped={self._wrapped_count}, running={self._stats.running})"
                )

    async def task_completed(self) -> None:
        """Call when task completes (success or failure)."""
        self._stats.total_completed += 1
        async with self._lock:
            if self._stats.running > 0:
                self._stats.running -= 1
                logger.debug(f"Task completed (running={self._stats.running})")

    async def close(self) -> None:
        async with self._lock:
            self._closed = True
            self._not_empty.notify_all()

    async def remove(self, task_id: str) -> bool:
        """Remove a specific task from queue (not wrapped)."""
        async with self._lock:
            for i, (_, _, task) in enumerate(self._heap):
                if task.task_id == task_id:
                    del self._heap[i]
                    heapq.heapify(self._heap)
                    self._stats.queued = len(self._heap)
                    self._stats.total_removed += 1
                    logger.debug(f"Task {task_id} removed from queue")
                    return True
            return False

    async def peek(self) -> Task | None:
        """Peek at highest priority task without removing."""
        async with self._lock:
            if not self._heap:
                return None
            return self._heap[0][2]

    def __len__(self) -> int:
        """Return number of queued tasks (not wrapped)."""
        # This is sync - call from sync context only
        return len(self._heap)

    @property
    def queued_count(self) -> int:
        """Number of tasks in queue."""
        return len(self._heap)

    @property
    def wrapped_count(self) -> int:
        """Number of tasks popped but not yet started."""
        return self._wrapped_count

    @property
    def total_pending(self) -> int:
        """Total tasks accepted but not completed (queued + wrapped + running)."""
        return len(self._heap) + self._wrapped_count + self._stats.running

    @property
    def is_full(self) -> bool:
        """Check if queue is at capacity."""
        return len(self._heap) + self._wrapped_count + self._stats.running >= self._max_size

    @property
    def stats(self) -> QueueStats:
        """Get queue statistics."""
        return QueueStats(
            queued=self._stats.queued,
            wrapped=self._stats.wrapped,
            running=self._stats.running,
            total_submitted=self._stats.total_submitted,
            total_completed=self._stats.total_completed,
            total_rejected=self._stats.total_rejected,
            total_removed=self._stats.total_removed,
        )

    async def clear(self) -> int:
        """Clear all queued tasks (not wrapped). Returns count cleared."""
        async with self._lock:
            count = len(self._heap)
            self._heap.clear()
            self._stats.queued = 0
            self._stats.total_removed += count
            return count
