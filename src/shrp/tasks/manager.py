"""SHRP Core - Task Manager with PriorityQueue and WorkerPool."""

import asyncio
import logging
import uuid
from collections.abc import Awaitable
from typing import Any

from shrp.core.exceptions import (
    InvalidPriorityError,
    QueueFullError,
    TaskIdConflictError,
    TaskNotFoundError,
    TaskShuttingDownError,
    TaskSubmitTimeoutError,
    TaskTimeoutError,
)
from shrp.tasks.models import Priority, ShutdownResult, Task, TaskInfo, TaskStatus
from shrp.tasks.queue import PriorityQueue
from shrp.tasks.result_store import ResultStore
from shrp.tasks.shutdown import DrainShutdown
from shrp.tasks.worker import WorkerPool

logger = logging.getLogger(__name__)


class TaskManager:
    """Manages task submission, execution, and lifecycle."""

    def __init__(self, config: Any = None):
        self._config = config
        self._registry: dict[str, TaskInfo] = {}
        self._queue: PriorityQueue = PriorityQueue(config.queue_size if config else 10)
        self._results: ResultStore = ResultStore()
        self._worker_pool: WorkerPool = WorkerPool(
            num_workers=config.max_workers if config else 2,
            queue=self._queue,
            task_registry=self._registry,
            result_store=self._results,
            default_timeout=config.default_task_timeout if config else 30.0,
        )
        self._drain_shutdown: DrainShutdown = DrainShutdown(
            queue=self._queue,
            worker_pool=self._worker_pool,
            task_registry=self._registry,
            default_timeout=config.default_task_timeout if config else 30.0,
        )
        self._is_running = False
        self._accepting = True

    @property
    def is_running(self) -> bool:
        return self._is_running

    @property
    def queue_stats(self) -> dict[str, Any]:
        stats = self._queue.stats
        return {
            "queued": stats.queued,
            "wrapped": stats.wrapped,
            "running": stats.running,
            "total_submitted": stats.total_submitted,
            "total_completed": stats.total_completed,
            "total_rejected": stats.total_rejected,
            "total_removed": stats.total_removed,
            "max_size": self._queue._max_size,
        }

    @property
    def result_store_stats(self) -> dict[str, Any]:
        return self._results.stats()

    @property
    def worker_stats(self) -> dict[str, Any]:
        return {
            "total": len(self._worker_pool.workers),
            "active": self._worker_pool.active_count,
            "idle": self._worker_pool.idle_count,
        }

    @property
    def queued_count(self) -> int:
        return self._queue.queued_count

    @property
    def wrapped_count(self) -> int:
        return self._queue.wrapped_count

    async def start(self) -> None:
        """Start the task manager."""
        if self._is_running:
            return
        self._is_running = True
        self._accepting = True
        await self._worker_pool.start()

    async def shutdown(
        self, cancel_queued: bool = False, timeout: float | None = None
    ) -> ShutdownResult:
        """Shutdown the task manager."""
        if not self._is_running:
            return ShutdownResult(success=True, timed_out=False, cancelled_count=0, errors=[])

        self._is_running = False
        self._accepting = False
        return await self._drain_shutdown.shutdown(
            cancel_queued=cancel_queued, shutdown_timeout=timeout
        )

    def stop_accepting(self) -> None:
        """Stop accepting new tasks."""
        self._accepting = False
        self._drain_shutdown.stop_accepting()

    async def submit(
        self,
        coro: Awaitable[Any],
        task_id: str | None = None,
        priority: Any = None,
        timeout: float | None = None,  # noqa: ASYNC109
        task_timeout: float | None = None,
        _metadata: dict[str, Any] | None = None,
    ) -> TaskInfo:
        """Submit a task for execution."""
        if not self._accepting:
            raise TaskShuttingDownError

        if priority is None:
            priority = Priority.NORMAL

        if not isinstance(priority, Priority):
            raise InvalidPriorityError(priority)

        effective_timeout = timeout if timeout is not None else task_timeout
        if effective_timeout is not None and effective_timeout <= 0:
            raise TaskSubmitTimeoutError

        # Allow submitting a fully-formed Task object directly
        if isinstance(coro, Task):
            task_obj = coro
            if task_id is not None:
                task_obj.task_id = task_id
            if isinstance(priority, Priority):
                task_obj.priority = priority
            if effective_timeout is not None:
                task_obj.timeout = effective_timeout
            coro = task_obj.coro
            task_id = task_obj.task_id
            priority = task_obj.priority
            effective_timeout = task_obj.timeout

        if task_id is None:
            task_id = str(uuid.uuid4())

        if task_id in self._registry:
            raise TaskIdConflictError(task_id)

        task = Task(coro=coro, task_id=task_id, priority=priority, timeout=effective_timeout or 0.0)
        info = TaskInfo(task=task, status=TaskStatus.QUEUED)
        self._registry[task_id] = info

        accepted = await self._queue.push(task)
        if not accepted:
            del self._registry[task_id]
            raise QueueFullError(self._queue._max_size)

        return info

    async def submit_task(
        self,
        coro: Awaitable[Any],
        task_id: str | None = None,
        priority: Any = None,
        timeout: float | None = None,
        task_timeout: float | None = None,
        _metadata: dict[str, Any] | None = None,
    ) -> TaskInfo:
        """Alias for submit."""
        return await self.submit(coro, task_id, priority, timeout, task_timeout, _metadata)

    def get_task(self, task_id: str) -> TaskInfo | None:
        """Get task info by ID."""
        return self._registry.get(task_id)

    def get_result(self, task_id: str) -> Any:
        """Get task result by ID."""
        return self._results.get(task_id)

    def wait_for_result(self, task_id: str, timeout: float | None = None) -> Any:  # noqa: ARG002
        """Wait for a task result (synchronous wrapper)."""
        info = self._registry.get(task_id)
        if info is None:
            # Check result store as fallback
            result = self._results.get(task_id)
            if result is not None:
                return result
            raise TaskNotFoundError(task_id)

        if info.error is not None:
            raise info.error

        if info.status == TaskStatus.COMPLETED:
            return info.result

        if info.status == TaskStatus.PENDING:
            raise TaskTimeoutError(task_id)

        raise TaskTimeoutError(task_id)

    async def wait_for_completion(self, task_id: str, timeout: float | None = None) -> Any:
        """Wait until a task reaches a final state; return its result or raise its error."""

        async def _wait() -> TaskInfo:
            while True:
                info = self._registry.get(task_id)
                if info is None:
                    raise TaskNotFoundError(task_id)
                if info.status in (TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED):
                    return info
                await asyncio.sleep(0.01)

        try:
            done = await asyncio.wait_for(_wait(), timeout)
        except TimeoutError:
            raise TaskTimeoutError(task_id) from None
        if done.error is not None:
            raise done.error
        return done.result

    async def cancel_task(self, task_id: str) -> bool:
        """Cancel a task by ID."""
        info = self._registry.get(task_id)
        if info is None:
            return False

        if info.status in (
            TaskStatus.COMPLETED,
            TaskStatus.FAILED,
            TaskStatus.CANCELLED,
        ):
            return False

        info.status = TaskStatus.CANCELLED
        return True

    def health_check(self) -> bool:
        """Check health of the task manager."""
        return self._is_running
