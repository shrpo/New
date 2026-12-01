"""SHRP Core - Worker with Readiness Handshake."""

import asyncio
import contextlib
import logging
from datetime import UTC, datetime
from typing import Any

from .models import Task, TaskInfo, TaskStatus
from .queue import PriorityQueue
from .result_store import ResultStore

logger = logging.getLogger(__name__)


class _WrappedBaseException(Exception):
    """Wraps BaseExceptions that asyncio would propagate."""

    __slots__ = ("original",)

    def __init__(self, original: BaseException):
        self.original = original
        super().__init__(f"{type(original).__name__}: {original}")


async def _wrap_coro(coro: Any) -> Any:
    """Wrap a coroutine to catch BaseExceptions before they propagate."""
    try:
        return await coro
    except BaseException as e:
        if isinstance(e, asyncio.CancelledError):
            raise
        raise _WrappedBaseException(e) from e


class Worker:
    """
    Worker with readiness handshake.

    Fixes from error log:
    - Stage B.1: Readiness handshake ensures worker is running before submit returns
    - Prevents "accepted but no worker" scenario
    """

    def __init__(
        self,
        worker_id: str,
        queue: PriorityQueue,
        task_registry: dict[str, TaskInfo],
        result_store: "ResultStore",
        default_timeout: float = 60.0,
    ):
        self._worker_id = worker_id
        self._queue = queue
        self._registry = task_registry
        self._results = result_store
        self._default_timeout = default_timeout
        self._task: asyncio.Task | None = None
        self._ready_event: asyncio.Event | None = None
        self._shutdown = False
        self._current_task: TaskInfo | None = None
        self._semaphore: asyncio.Semaphore | None = None

    def set_semaphore(self, semaphore: asyncio.Semaphore) -> None:
        """Set the concurrency semaphore."""
        self._semaphore = semaphore

    async def start(self) -> None:
        """Start worker and wait for readiness."""
        if self._task is not None:
            return

        self._ready_event = asyncio.Event()
        self._shutdown = False
        self._task = asyncio.create_task(self._run(), name=f"worker-{self._worker_id}")

        # Wait for worker to signal readiness
        await self._ready_event.wait()
        logger.info(f"Worker {self._worker_id} ready")

    async def _run(self) -> None:
        """Main worker loop."""
        try:
            # Signal readiness immediately
            assert self._ready_event is not None
            self._ready_event.set()

            while not self._shutdown:
                # Get next task (blocks until available)
                task = await self._get_next_task()
                if task is None:
                    # Queue closed and empty
                    break

                # Acquire semaphore (limits concurrent execution)
                if self._semaphore:
                    await self._semaphore.acquire()

                try:
                    # Notify queue that task started
                    await self._queue.task_started()

                    # Execute task
                    await self._execute_task(task)
                finally:
                    if self._semaphore:
                        self._semaphore.release()
                    self._current_task = None

        except asyncio.CancelledError:
            logger.info(f"Worker {self._worker_id} cancelled")
            raise
        except Exception:
            logger.exception("Worker %s error", self._worker_id)
        finally:
            logger.info(f"Worker {self._worker_id} stopped")

    async def _get_next_task(self) -> Task | None:
        """Get next task from queue."""
        return await self._queue.pop()

    async def _discard_cancelled(self, task: Task) -> None:
        """Drop a task cancelled while queued: never run it, but release its queue slot."""
        close = getattr(task.coro, "close", None)
        if close is not None:
            close()
        await self._queue.task_completed()

    async def _execute_task(self, task: Task) -> None:
        """Execute a single task."""
        task_info = self._registry.get(task.task_id)
        if not task_info:
            logger.warning(f"Task {task.task_id} not in registry, skipping")
            return

        if task_info.status == TaskStatus.CANCELLED:
            await self._discard_cancelled(task)
            return

        self._current_task = task_info
        task_info.status = TaskStatus.RUNNING
        task_info.started_at = task_info.started_at or datetime.now(UTC)
        task_info.worker_id = self._worker_id

        logger.debug(f"Worker {self._worker_id} executing task {task.task_id}")

        try:
            # Execute with timeout using asyncio.wait to distinguish timeout
            # from task-raised TimeoutError
            timeout = task.timeout if task.timeout > 0 else self._default_timeout
            task_task = asyncio.create_task(_wrap_coro(task.coro))

            done, pending = await asyncio.wait({task_task}, timeout=timeout)

            if pending:
                # Timeout occurred
                for p in pending:
                    p.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await p
                task_info.status = TaskStatus.TIMEOUT
                task_info.error = TimeoutError(f"Task timed out after {timeout}s")
                task_info.completed_at = datetime.now(UTC)
                await self._queue.task_completed()
                logger.warning(f"Task {task.task_id} timed out")
            else:
                # Task completed (success or exception)
                result = task_task.result()  # This will raise if task raised an exception

                task_info.status = TaskStatus.COMPLETED
                task_info.result = result
                task_info.completed_at = datetime.now(UTC)

                # Store result
                self._results.set(task.task_id, result)
                await self._queue.task_completed()

                logger.debug(f"Task {task.task_id} completed successfully")

        except asyncio.CancelledError:
            task_info.status = TaskStatus.CANCELLED
            task_info.completed_at = datetime.now(UTC)
            await self._queue.task_completed()
            logger.info(f"Task {task.task_id} cancelled")
            raise

        except BaseException as e:
            # C-13: Catch BaseException to prevent RUNNING state leak
            if isinstance(e, _WrappedBaseException):
                e = e.original
            task_info.status = TaskStatus.FAILED
            task_info.error = e
            task_info.completed_at = datetime.now(UTC)
            await self._queue.task_completed()
            logger.exception("Task %s failed", task.task_id)

            # Re-raise cancellation to not swallow it
            if isinstance(e, asyncio.CancelledError):
                raise

    async def shutdown(self, worker_timeout: float = 10.0) -> None:
        """Shutdown worker gracefully."""
        self._shutdown = True
        # Wake the worker if it is blocked waiting for a task so it can exit
        try:
            await self._queue.close()
        except Exception:
            logger.exception("Failed to close queue during worker shutdown")

        if self._task:
            try:
                await asyncio.wait_for(self._task, timeout=worker_timeout)
            except TimeoutError:
                self._task.cancel()
                try:
                    await self._task
                except asyncio.CancelledError:
                    logger.debug("Worker task cancelled during shutdown")
            self._task = None

    @property
    def worker_id(self) -> str:
        return self._worker_id

    @property
    def is_idle(self) -> bool:
        return self._current_task is None

    @property
    def current_task_id(self) -> str | None:
        return self._current_task.task.task_id if self._current_task else None


class WorkerPool:
    """Manages a pool of workers."""

    def __init__(
        self,
        num_workers: int,
        queue: PriorityQueue,
        task_registry: dict[str, TaskInfo],
        result_store: "ResultStore",
        default_timeout: float = 60.0,
    ):
        self._num_workers = num_workers
        self._queue = queue
        self._registry = task_registry
        self._results = result_store
        self._default_timeout = default_timeout
        self._workers: list[Worker] = []
        self._semaphore = asyncio.Semaphore(num_workers)
        self._started = False

    async def start(self) -> None:
        """Start all workers with readiness handshake."""
        if self._started:
            return

        # Create workers
        for i in range(self._num_workers):
            worker = Worker(
                worker_id=f"worker-{i}",
                queue=self._queue,
                task_registry=self._registry,
                result_store=self._results,
                default_timeout=self._default_timeout,
            )
            worker.set_semaphore(self._semaphore)
            self._workers.append(worker)

        # Start all workers in parallel (they wait for readiness individually)
        await asyncio.gather(*[w.start() for w in self._workers])

        self._started = True
        logger.info(f"Worker pool started with {self._num_workers} workers")

    async def shutdown(self, worker_timeout: float = 30.0) -> int:
        """Shutdown all workers. Returns count of cancelled tasks."""
        if not self._started:
            return 0

        logger.info("Shutting down worker pool...")

        # Shutdown all workers in parallel
        await asyncio.gather(
            *[w.shutdown(worker_timeout) for w in self._workers], return_exceptions=True
        )

        self._workers.clear()
        self._started = False
        logger.info("Worker pool shutdown complete")
        return 0

    @property
    def workers(self) -> list[Worker]:
        return self._workers.copy()

    @property
    def active_count(self) -> int:
        return sum(1 for w in self._workers if not w.is_idle)

    @property
    def idle_count(self) -> int:
        return sum(1 for w in self._workers if w.is_idle)
