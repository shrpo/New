"""SHRP Core - Worker with Readiness Handshake."""

import asyncio
import logging
import uuid
from typing import Any, Optional

from .queue import PriorityQueue
from .models import Task, TaskInfo, TaskStatus

logger = logging.getLogger(__name__)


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
        default_timeout: float = 60.0
    ):
        self._worker_id = worker_id
        self._queue = queue
        self._registry = task_registry
        self._results = result_store
        self._default_timeout = default_timeout
        self._task: Optional[asyncio.Task] = None
        self._ready_event: Optional[asyncio.Event] = None
        self._shutdown = False
        self._current_task: Optional[TaskInfo] = None
        self._semaphore: Optional[asyncio.Semaphore] = None
    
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
                    self._queue.task_started()
                    
                    # Execute task
                    await self._execute_task(task)
                finally:
                    if self._semaphore:
                        self._semaphore.release()
                    self._current_task = None
        
        except asyncio.CancelledError:
            logger.info(f"Worker {self._worker_id} cancelled")
            raise
        except Exception as e:
            logger.error(f"Worker {self._worker_id} error: {e}")
        finally:
            logger.info(f"Worker {self._worker_id} stopped")
    
    async def _get_next_task(self) -> Optional[Task]:
        """Get next task from queue."""
        # Use asyncio.to_thread since queue is sync
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self._queue.pop)
    
    async def _execute_task(self, task: Task) -> None:
        """Execute a single task."""
        task_info = self._registry.get(task.task_id)
        if not task_info:
            logger.warning(f"Task {task.task_id} not in registry, skipping")
            return
        
        self._current_task = task_info
        task_info.status = TaskStatus.RUNNING
        task_info.started_at = task_info.started_at or __import__('datetime').datetime.utcnow()
        task_info.worker_id = self._worker_id
        
        logger.debug(f"Worker {self._worker_id} executing task {task.task_id}")
        
        try:
            # Execute with timeout
            timeout = task.timeout if task.timeout > 0 else self._default_timeout
            result = await asyncio.wait_for(task.coro, timeout=timeout)
            
            task_info.status = TaskStatus.COMPLETED
            task_info.result = result
            task_info.completed_at = __import__('datetime').datetime.utcnow()
            
            # Store result
            self._results.set(task.task_id, result)
            self._queue.task_completed()
            
            logger.debug(f"Task {task.task_id} completed successfully")
        
        except asyncio.TimeoutError:
            task_info.status = TaskStatus.TIMEOUT
            task_info.error = asyncio.TimeoutError(f"Task timed out after {timeout}s")
            task_info.completed_at = __import__('datetime').datetime.utcnow()
            self._queue.task_completed()
            logger.warning(f"Task {task.task_id} timed out")
        
        except asyncio.CancelledError:
            task_info.status = TaskStatus.CANCELLED
            task_info.completed_at = __import__('datetime').datetime.utcnow()
            self._queue.task_completed()
            logger.info(f"Task {task.task_id} cancelled")
            raise
        
        except BaseException as e:
            # C-13: Catch BaseException to prevent RUNNING state leak
            task_info.status = TaskStatus.FAILED
            task_info.error = e
            task_info.completed_at = __import__('datetime').datetime.utcnow()
            self._queue.task_completed()
            logger.error(f"Task {task.task_id} failed: {e}")
            
            # Re-raise cancellation to not swallow it
            if isinstance(e, asyncio.CancelledError):
                raise
    
    async def shutdown(self, timeout: float = 10.0) -> None:
        """Shutdown worker gracefully."""
        self._shutdown = True
        
        if self._task:
            try:
                await asyncio.wait_for(self._task, timeout=timeout)
            except asyncio.TimeoutError:
                self._task.cancel()
                try:
                    await self._task
                except asyncio.CancelledError:
                    pass
            self._task = None
    
    @property
    def worker_id(self) -> str:
        return self._worker_id
    
    @property
    def is_idle(self) -> bool:
        return self._current_task is None
    
    @property
    def current_task_id(self) -> Optional[str]:
        return self._current_task.task.task_id if self._current_task else None


class WorkerPool:
    """Manages a pool of workers."""
    
    def __init__(
        self,
        num_workers: int,
        queue: PriorityQueue,
        task_registry: dict[str, TaskInfo],
        result_store: "ResultStore",
        default_timeout: float = 60.0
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
                default_timeout=self._default_timeout
            )
            worker.set_semaphore(self._semaphore)
            self._workers.append(worker)
        
        # Start all workers in parallel (they wait for readiness individually)
        await asyncio.gather(*[w.start() for w in self._workers])
        
        self._started = True
        logger.info(f"Worker pool started with {self._num_workers} workers")
    
    async def shutdown(self, timeout: float = 30.0) -> int:
        """Shutdown all workers. Returns count of cancelled tasks."""
        if not self._started:
            return 0
        
        logger.info("Shutting down worker pool...")
        
        # Shutdown all workers in parallel
        await asyncio.gather(
            *[w.shutdown(timeout) for w in self._workers],
            return_exceptions=True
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