"""SHRP Core - Tasks Package."""

from .manager import TaskManager
from .models import (
    InvalidPriorityError,
    Priority,
    QueueFullError,
    ShutdownResult,
    Task,
    TaskIdConflictError,
    TaskInfo,
    TaskResult,
    TaskStatus,
)
from .queue import PriorityQueue, QueueStats
from .registry import (
    CoroutineAlreadyRegisteredError,
    CoroutineNotFoundError,
    CoroutineRegistry,
    CoroutineRegistryError,
    CoroutineSpec,
    InvalidCoroutineError,
)
from .result_store import ResultStore
from .shutdown import DrainShutdown, DrainStats
from .worker import Worker, WorkerPool

__all__ = [
    "TaskManager",
    "PriorityQueue",
    "QueueStats",
    "Worker",
    "WorkerPool",
    "ResultStore",
    "DrainShutdown",
    "DrainStats",
    "Task",
    "TaskInfo",
    "TaskResult",
    "TaskStatus",
    "Priority",
    "ShutdownResult",
    "TaskIdConflictError",
    "QueueFullError",
    "InvalidPriorityError",
    "CoroutineRegistry",
    "CoroutineSpec",
    "CoroutineRegistryError",
    "CoroutineAlreadyRegisteredError",
    "CoroutineNotFoundError",
    "InvalidCoroutineError",
]
