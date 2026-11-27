"""SHRP Core - Priority Queue with Wrapped-Task Accounting."""

import heapq
import logging
import threading
from dataclasses import dataclass, field
from typing import Any, Optional

from .models import Task, Priority

logger = logging.getLogger(__name__)


@dataclass
class QueueStats:
    """Queue statistics."""
    queued: int = 0
    wrapped: int = 0
    total_submitted: int = 0
    total_completed: int = 0
    total_rejected: int = 0
    total_removed: int = 0


class PriorityQueue:
    """
    Priority queue with wrapped-task accounting.
    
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
        self._lock = threading.Lock()  # Thread-safe for sync access
        self._stats = QueueStats()
    
    def push(self, task: Task) -> bool:
        """
        Add task to queue.
        
        Returns:
            True if accepted, False if queue full (including wrapped tasks)
        """
        with self._lock:
            # Check total capacity (queued + wrapped)
            current_total = len(self._heap) + self._wrapped_count
            if current_total >= self._max_size:
                self._stats.total_rejected += 1
                logger.debug(f"Queue full (queued={len(self._heap)}, wrapped={self._wrapped_count}), rejecting task {task.task_id}")
                return False
            
            # Use negative priority for max-heap behavior (higher priority first)
            # seq ensures FIFO for same priority
            heapq.heappush(self._heap, (-task.priority.value, self._seq, task))
            self._seq += 1
            self._stats.queued = len(self._heap)
            self._stats.total_submitted += 1
            logger.debug(f"Task {task.task_id} queued (priority={task.priority.name}, queue={self._stats.queued}, wrapped={self._wrapped_count})")
            return True
    
    def pop(self) -> Optional[Task]:
        """
        Pop highest priority task.
        
        Increments wrapped count - task is now waiting for worker semaphore.
        """
        with self._lock:
            if not self._heap:
                return None
            
            _, _, task = heapq.heappop(self._heap)
            self._wrapped_count += 1
            self._stats.queued = len(self._heap)
            self._stats.wrapped = self._wrapped_count
            logger.debug(f"Task {task.task_id} wrapped (queue={self._stats.queued}, wrapped={self._wrapped_count})")
            return task
    
    def task_started(self) -> None:
        """Call when wrapped task actually starts execution."""
        with self._lock:
            if self._wrapped_count > 0:
                self._wrapped_count -= 1
                self._stats.wrapped = self._wrapped_count
                logger.debug(f"Task started (wrapped={self._wrapped_count})")
    
    def task_completed(self) -> None:
        """Call when task completes (success or failure)."""
        with self._lock:
            self._stats.total_completed += 1
    
    def remove(self, task_id: str) -> bool:
        """Remove a specific task from queue (not wrapped)."""
        with self._lock:
            for i, (_, _, task) in enumerate(self._heap):
                if task.task_id == task_id:
                    del self._heap[i]
                    heapq.heapify(self._heap)
                    self._stats.queued = len(self._heap)
                    self._stats.total_removed += 1
                    logger.debug(f"Task {task_id} removed from queue")
                    return True
            return False
    
    def peek(self) -> Optional[Task]:
        """Peek at highest priority task without removing."""
        with self._lock:
            if not self._heap:
                return None
            return self._heap[0][2]
    
    def __len__(self) -> int:
        """Return number of queued tasks (not wrapped)."""
        with self._lock:
            return len(self._heap)
    
    @property
    def queued_count(self) -> int:
        """Number of tasks in queue."""
        with self._lock:
            return len(self._heap)
    
    @property
    def wrapped_count(self) -> int:
        """Number of tasks popped but not yet started."""
        with self._lock:
            return self._wrapped_count
    
    @property
    def total_pending(self) -> int:
        """Total tasks accepted but not completed (queued + wrapped)."""
        with self._lock:
            return len(self._heap) + self._wrapped_count
    
    @property
    def is_full(self) -> bool:
        """Check if queue is at capacity."""
        with self._lock:
            return len(self._heap) + self._wrapped_count >= self._max_size
    
    @property
    def stats(self) -> QueueStats:
        """Get queue statistics."""
        with self._lock:
            return QueueStats(
                queued=self._stats.queued,
                wrapped=self._stats.wrapped,
                total_submitted=self._stats.total_submitted,
                total_completed=self._stats.total_completed,
                total_rejected=self._stats.total_rejected,
                total_removed=self._stats.total_removed,
            )
    
    def clear(self) -> int:
        """Clear all queued tasks (not wrapped). Returns count cleared."""
        with self._lock:
            count = len(self._heap)
            self._heap.clear()
            self._stats.queued = 0
            self._stats.total_removed += count
            return count