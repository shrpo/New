"""SHRP Core - Domain Exceptions."""

from typing import Any


class SHRPError(Exception):
    """Base exception for all SHRP errors."""
    
    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ConfigurationError(SHRPError):
    """Raised when configuration is invalid or missing."""
    pass


class InitializationError(SHRPError):
    """Raised when component initialization fails."""
    pass


class ModuleError(SHRPError):
    """Base exception for module-related errors."""
    pass


class ModuleInitError(ModuleError):
    """Raised when module initialization fails."""
    pass


class ModuleShutdownError(ModuleError):
    """Raised when module shutdown fails."""
    pass


class ModuleStateError(ModuleError):
    """Raised when module is in invalid state for operation."""
    pass


class TaskError(SHRPError):
    """Base exception for task-related errors."""
    pass


class TaskSubmitError(TaskError):
    """Raised when task submission fails."""
    pass


class TaskExecutionError(TaskError):
    """Raised when task execution fails."""
    pass


class TaskIdConflictError(TaskSubmitError):
    """Raised when task ID already exists."""
    pass


class QueueFullError(TaskSubmitError):
    """Raised when task queue is at capacity."""
    pass


class InvalidPriorityError(TaskSubmitError):
    """Raised when priority value is invalid."""
    pass


class MemoryError(SHRPError):
    """Raised when memory operations fail."""
    pass


class ShutdownError(SHRPError):
    """Raised when shutdown operations fail."""
    pass


class AdapterError(SHRPError):
    """Raised when adapter operations fail."""
    pass


class EventBusError(SHRPError):
    """Raised when event bus operations fail."""
    pass


class PipelineError(SHRPError):
    """Raised when pipeline operations fail."""
    pass