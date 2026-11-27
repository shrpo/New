"""SHRP Core - Task Models."""

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from enum import IntEnum
from typing import Any, Awaitable, Callable, Optional
from uuid import uuid4


class Priority(IntEnum):
    """Task priority levels (higher = more important)."""
    LOW = 0
    NORMAL = 50
    HIGH = 100
    CRITICAL = 200


class TaskStatus(str, Enum):
    """Task execution status."""
    PENDING = "pending"
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMEOUT = "timeout"


@dataclass
class Task:
    """Task definition."""
    coro: Awaitable[Any]
    task_id: str = field(default_factory=lambda: str(uuid4()))
    priority: Priority = Priority.NORMAL
    timeout: float = 60.0
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=datetime.utcnow)


@dataclass
class TaskInfo:
    """Task runtime information."""
    task: Task
    status: TaskStatus = TaskStatus.PENDING
    result: Any = None
    error: Optional[Exception] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    worker_id: Optional[str] = None


@dataclass
class TaskResult:
    """Task execution result."""
    task_id: str
    status: TaskStatus
    result: Any = None
    error: Optional[Exception] = None
    execution_time: float = 0.0


@dataclass
class ShutdownResult:
    """Task manager shutdown result."""
    success: bool
    timed_out: bool
    cancelled_count: int
    errors: list[str] = field(default_factory=list)


class TaskIdConflictError(Exception):
    """Raised when task ID already exists."""
    pass


class QueueFullError(Exception):
    """Raised when queue is at capacity."""
    pass


class InvalidPriorityError(Exception):
    """Raised when priority value is invalid."""
    pass