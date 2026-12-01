"""SHRP Core - Drain Shutdown Coordinator."""

import asyncio
import logging
from dataclasses import dataclass

from .models import ShutdownResult, TaskInfo, TaskStatus
from .queue import PriorityQueue
from .worker import WorkerPool

logger = logging.getLogger(__name__)


@dataclass
class DrainStats:
    """Drain shutdown statistics."""

    queued_at_start: int = 0
    wrapped_at_start: int = 0
    completed_during_drain: int = 0
    cancelled: int = 0
    timed_out: bool = False


class DrainShutdown:
    """
    Coordinates graceful drain shutdown.

    Fixes from error log:
    - C-01: Waits for ALL tasks (queued + wrapped) to complete
    - Eliminates 50/50 reproduction of hanging tasks
    - Properly handles cancel_queued flag
    """

    def __init__(
        self,
        queue: PriorityQueue,
        worker_pool: WorkerPool,
        task_registry: dict[str, TaskInfo],
        default_timeout: float = 30.0,
    ):
        self._queue = queue
        self._worker_pool = worker_pool
        self._registry = task_registry
        self._default_timeout = default_timeout
        self._accepting = True

    @property
    def accepting(self) -> bool:
        return self._accepting

    def stop_accepting(self) -> None:
        """Stop accepting new tasks."""
        self._accepting = False
        logger.info("Task submission stopped")

    async def shutdown(
        self, cancel_queued: bool = False, shutdown_timeout: float | None = None
    ) -> ShutdownResult:
        """
        Perform drain shutdown.

        Args:
            cancel_queued: If True, cancel pending tasks. If False, wait for drain.
            shutdown_timeout: Maximum time to wait for drain.

        Returns:
            ShutdownResult with details.
        """
        timeout = shutdown_timeout or self._default_timeout
        self.stop_accepting()

        stats = DrainStats(
            queued_at_start=self._queue.queued_count, wrapped_at_start=self._queue.wrapped_count
        )

        logger.info(
            f"Starting drain shutdown: "
            f"queued={stats.queued_at_start}, wrapped={stats.wrapped_at_start}, "
            f"cancel_queued={cancel_queued}, timeout={timeout}s"
        )

        errors: list[str] = []

        try:
            if not cancel_queued:
                # Wait for queue to drain (both queued and wrapped)
                await self._wait_for_drain(timeout, stats)
            else:
                # Close queue so pop() returns None instead of waiting
                await self._queue.close()
                # Cancel all pending tasks
                stats.cancelled = await self._cancel_pending()

            # Wait for workers to finish current tasks
            await self._wait_for_workers(timeout, stats)

            # Stop the workers too: idle ones block on queue.pop() forever otherwise.
            await self._queue.close()
            await self._worker_pool.shutdown(worker_timeout=min(timeout, 2.0))

            success = not stats.timed_out and len(errors) == 0

            logger.info(
                f"Drain shutdown complete: "
                f"completed={stats.completed_during_drain}, cancelled={stats.cancelled}, "
                f"timed_out={stats.timed_out}, success={success}"
            )

            return ShutdownResult(
                success=success,
                timed_out=stats.timed_out,
                cancelled_count=stats.cancelled,
                errors=errors,
            )

        except asyncio.CancelledError:
            logger.warning("Drain shutdown cancelled")
            raise
        except Exception:
            logger.exception("Drain shutdown error")
            errors.append("Drain shutdown error")
            return ShutdownResult(
                success=False, timed_out=False, cancelled_count=stats.cancelled, errors=errors
            )

    async def _wait_for_drain(self, drain_timeout: float, stats: DrainStats) -> None:
        """Wait for queue to fully drain."""
        start_time = asyncio.get_event_loop().time()

        while True:
            queued = self._queue.queued_count
            wrapped = self._queue.wrapped_count
            active_workers = self._worker_pool.active_count

            if queued == 0 and wrapped == 0 and active_workers == 0:
                logger.debug("Queue fully drained")
                break

            # Check timeout
            elapsed = asyncio.get_event_loop().time() - start_time
            if elapsed >= drain_timeout:
                stats.timed_out = True
                logger.warning(
                    f"Drain timeout after {elapsed:.1f}s: "
                    f"queued={queued}, wrapped={wrapped}, active={active_workers}"
                )
                break

            # Wait a bit and check again
            await asyncio.sleep(0.1)

            # Update completed count
            stats.completed_during_drain = (stats.queued_at_start + stats.wrapped_at_start) - (
                queued + wrapped
            )

    async def _wait_for_workers(self, worker_timeout: float, stats: DrainStats) -> None:
        """Wait for all workers to finish current tasks."""
        start_time = asyncio.get_event_loop().time()

        while self._worker_pool.active_count > 0:
            elapsed = asyncio.get_event_loop().time() - start_time
            if elapsed >= worker_timeout:
                stats.timed_out = True
                logger.warning(
                    f"Worker drain timeout: {self._worker_pool.active_count} workers still active"
                )
                break

            await asyncio.sleep(0.1)

    async def _cancel_pending(self) -> int:
        """Cancel all pending (queued) tasks."""
        cancelled = 0

        # Cancel queued tasks
        while True:
            task = await self._queue.pop()
            if task is None:
                break

            # Mark as cancelled in registry
            task_info = self._registry.get(task.task_id)
            if task_info:
                task_info.status = TaskStatus.CANCELLED
                cancelled += 1

        logger.info(f"Cancelled {cancelled} queued tasks")
        return cancelled
