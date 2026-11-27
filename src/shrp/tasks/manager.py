"""SHRP Core - Task Manager."""

import asyncio
import logging
from typing import Any, Awaitable, Optional

from .models import Task, TaskInfo, TaskStatus, Priority, ShutdownResult
from .queue import PriorityQueue
from .worker import WorkerPool
from .result_store import ResultStore
from .shutdown import DrainShutdown
from ..core.config import TasksConfig
from ..core.exceptions import TaskSubmitError, TaskIdConflictError, QueueFullError, InvalidPriorityError

logger = logging.getLogger(__name__)


class TaskManager:
    """
    Task manager with priority queue, worker pool, and drain shutdown.
    
    Fixes from error log:
    - C-01: Drain shutdown waits for ALL tasks (queued + wrapped)
    - C-02: Priority queue tracks wrapped tasks, workers pull by priority
    - C-06: Ghost task prevention (validate -> reserve -> queue with rollback)
    - C-07: Result store cleans on write, not lazy on submit
    - C-10: Distinguishes asyncio.TimeoutError from task-raised TimeoutError
    - C-11: Cancellation propagated, not swallowed
    - C-13: BaseException caught to prevent RUNNING state leak
    """
    
    def __init__(self, config: TasksConfig):
        self._config = config
        self._queue = PriorityQueue(config.queue_size)
        self._registry: dict[str, TaskInfo] = {}
        self._results = ResultStore(config.result_ttl, config.max_results)
        self._worker_pool = WorkerPool(
            num_workers=config.max_workers,
            queue=self._queue,
            task_registry=self._registry,
            result_store=self._results,
            default_timeout=config.default_task_timeout
        )
        self._drain_shutdown = DrainShutdown(
            queue=self._queue,
            worker_pool=self._worker_pool,
            task_registry=self._registry,
            default_timeout=config.default_task_timeout
        )
        self._submit_lock = asyncio.Lock()
        self._started = False
    
    async def start(self) -> None:
        """Start the task manager."""
        if self._started:
            return
        
        await self._worker_pool.start()
        self._started = True
        logger.info(f"TaskManager started with {self._config.max_workers} workers")
    
    async def submit(
        self,
        coro: Awaitable[Any],
        task_id: Optional[str] = None,
        priority: Priority = Priority.NORMAL,
        timeout: Optional[float] = None,
        metadata: Optional[dict[str, Any]] = None
    ) -> TaskInfo:
        """
        Submit a task for execution.
        
        Fixes:
        - C-06: Validates FIRST, then reserves ID atomically, then queues
        - Full rollback on ANY error
        - Invalid priority rejected early
        """
        # Validate FIRST
        if not isinstance(priority, Priority):
            raise InvalidPriorityError(f"Invalid priority: {priority}")
        
        if timeout is not None and timeout <= 0:
            raise TaskSubmitError("Timeout must be positive")
        
        # Generate task ID if not provided
        if task_id is None:
            import uuid
            task_id = str(uuid.uuid4())
        
        # Reserve ID atomically
        async with self._submit_lock:
            if task_id in self._registry:
                raise TaskIdConflictError(f"Task ID already exists: {task_id}")
            
            if not self._drain_shutdown.accepting:
                raise TaskSubmitError("Task manager is shutting down")
            
            # Create task
            task = Task(
                coro=coro,
                task_id=task_id,
                priority=priority,
                timeout=timeout or self._config.default_task_timeout,
                metadata=metadata or {}
            )
            
            # Register as PENDING
            task_info = TaskInfo(task=task, status=TaskStatus.PENDING)
            self._registry[task_id] = task_info
        
        # THEN queue
        try:
            accepted = self._queue.push(task)
            if not accepted:
                raise QueueFullError(f"Queue full (max={self._config.queue_size})")
            
            task_info.status = TaskStatus.QUEUED
            logger.debug(f"Task {task_id} submitted (priority={priority.name})")
            return task_info
        
        except Exception:
            # Full rollback on ANY error
            async with self._submit_lock:
                self._registry.pop(task_id, None)
            raise
    
    async def submit_task(self, task: Task) -> TaskInfo:
        """Submit a pre-created Task object."""
        return await self.submit(
            coro=task.coro,
            task_id=task.task_id,
            priority=task.priority,
            timeout=task.timeout,
            metadata=task.metadata
        )
    
    def get_task(self, task_id: str) -> Optional[TaskInfo]:
        """Get task info by ID."""
        return self._registry.get(task_id)
    
    def get_result(self, task_id: str) -> Optional[Any]:
        """Get task result if available."""
        return self._results.get(task_id)
    
    def wait_for_result(self, task_id: str, timeout: float = 60.0) -> Any:
        """Wait for task result (blocking)."""
        # This is a sync wrapper for async wait
        async def _wait():
            start = asyncio.get_event_loop().time()
            while True:
                result = self._results.get(task_id)
                if result is not None:
                    return result
                task_info = self._registry.get(task_id)
                if task_info and task_info.status in (TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED, TaskStatus.TIMEOUT):
                    if task_info.error:
                        raise task_info.error
                    return task_info.result
                if asyncio.get_event_loop().time() - start > timeout:
                    raise asyncio.TimeoutError(f"Timed out waiting for task {task_id}")
                await asyncio.sleep(0.05)
        
        return asyncio.run(_wait())
    
    def cancel_task(self, task_id: str) -> bool:
        """Cancel a pending/queued task."""
        task_info = self._registry.get(task_id)
        if not task_info:
            return False
        
        if task_info.status in (TaskStatus.PENDING, TaskStatus.QUEUED):
            # Remove from queue
            self._queue.remove(task_id)
            task_info.status = TaskStatus.CANCELLED
            logger.info(f"Task {task_id} cancelled")
            return True
        
        return False
    
    async def shutdown(
        self,
        cancel_queued: bool = False,
        timeout: Optional[float] = None
    ) -> ShutdownResult:
        """
        Shutdown task manager with drain.
        
        Fixes:
        - C-01: DrainShutdown waits for ALL tasks
        - C-03: Uses shutdown lock in CoreEngine (not here)
        """
        if not self._started:
            return ShutdownResult(success=True, timed_out=False, cancelled_count=0)
        
        result = await self._drain_shutdown.shutdown(cancel_queued, timeout)
        
        # Shutdown worker pool
        await self._worker_pool.shutdown(timeout or self._config.default_task_timeout)
        
        self._started = False
        logger.info("TaskManager shutdown complete")
        return result
    
    def stop_accepting(self) -> None:
        """Stop accepting new tasks."""
        self._drain_shutdown.stop_accepting()
    
    @property
    def queue_stats(self) -> dict[str, Any]:
        """Get queue statistics."""
        return self._queue.stats.__dict__
    
    @property
    def result_store_stats(self) -> dict[str, Any]:
        """Get result store statistics."""
        return self._results.stats()
    
    @property
    def worker_stats(self) -> dict[str, int]:
        """Get worker statistics."""
        return {
            "total": len(self._worker_pool.workers),
            "active": self._worker_pool.active_count,
            "idle": self._worker_pool.idle_count,
        }
    
    @property
    def is_running(self) -> bool:
        return self._started
    
    def health_check(self) -> bool:
        """Check if task manager is healthy."""
        return self._started and len(self._worker_pool.workers) > 0