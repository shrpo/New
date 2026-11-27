"""SHRP Core - Tasks Package."""

from .manager import TaskManager
from .queue import PriorityQueue, QueueStats
from .worker import Worker, WorkerPool
from .result_store import ResultStore
from .shutdown import DrainShutdown, DrainStats
from .models import (
    Task,
    TaskInfo,
    TaskResult,
    TaskStatus,
    Priority,
    ShutdownResult,
    TaskIdConflictError,
    QueueFullError,
    InvalidPriorityError,
)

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
]