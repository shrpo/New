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


class InitializationInProgressError(InitializationError):
    """Raised when initialization is already in progress."""

    def __init__(self) -> None:
        super().__init__("Initialization already in progress")


class InitializationShutdownError(InitializationError):
    """Raised when initializing during or after shutdown."""

    def __init__(self) -> None:
        msg = "Cannot initialize during/after failed shutdown. Create new engine instance."
        super().__init__(msg)


class InitializationFailedError(InitializationError):
    """Raised when initialization fails."""

    def __init__(self, cause: Exception):
        super().__init__(f"Initialization failed: {cause}")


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

    def __init__(self, message: str = "Task submission failed"):
        super().__init__(message)


class TaskSubmitTimeoutError(TaskSubmitError):
    """Raised when task submit timeout is invalid."""

    def __init__(self) -> None:
        super().__init__("Timeout must be positive")


class TaskShuttingDownError(TaskSubmitError):
    """Raised when task manager is shutting down."""

    def __init__(self) -> None:
        super().__init__("Task manager is shutting down")


class TaskTimeoutError(TimeoutError):
    """Raised when waiting for a task times out."""

    def __init__(self, task_id: str):
        super().__init__(f"Timed out waiting for task {task_id}")
        self.task_id = task_id


class TaskExecutionError(TaskError):
    """Raised when task execution fails."""

    pass


class TaskIdConflictError(TaskSubmitError):
    """Raised when task ID already exists."""

    def __init__(self, task_id: str):
        super().__init__(f"Task ID already exists: {task_id}")
        self.task_id = task_id


class QueueFullError(TaskSubmitError):
    """Raised when task queue is at capacity."""

    def __init__(self, queue_size: int):
        super().__init__(f"Queue full (max={queue_size})")
        self.queue_size = queue_size


class InvalidPriorityError(TaskSubmitError):
    """Raised when priority value is invalid."""

    def __init__(self, priority: int):
        super().__init__(f"Invalid priority: {priority}")
        self.priority = priority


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

    def __init__(self, message: str = "Event bus error"):
        super().__init__(message)


class AdapterAlreadyRegisteredError(ValueError):
    """Raised when an adapter ID is already registered."""

    def __init__(self, adapter_id: str):
        super().__init__(f"Adapter {adapter_id} already registered")
        self.adapter_id = adapter_id


class DecisionBackendNotConfiguredError(RuntimeError):
    """Raised when no decision backend is configured."""

    def __init__(self) -> None:
        super().__init__("No decision backend configured")


class PipelineError(SHRPError):
    """Raised when pipeline operations fail."""

    pass


class ModuleNotFoundError(ModuleStateError):
    """Raised when a module is not found."""

    def __init__(self, module_id: str):
        super().__init__(f"Module {module_id} not found")
        self.module_id = module_id


class ModuleNotRegisteredError(ModuleInitError):
    """Raised when a module is not registered."""

    def __init__(self, module_id: str):
        super().__init__(f"Module {module_id} not registered")
        self.module_id = module_id


class ModuleAlreadyInitializingError(ModuleInitError):
    """Raised when a module is already initializing."""

    def __init__(self, module_id: str):
        super().__init__(f"Module {module_id} already initializing")
        self.module_id = module_id


class ModuleInitTimeoutError(ModuleInitError):
    """Raised when module initialization times out."""

    def __init__(self, module_id: str):
        super().__init__(f"Initialization timeout for {module_id}")
        self.module_id = module_id


class ModuleShutdownErrorsError(ModuleShutdownError):
    """Raised when multiple modules fail to shut down."""

    def __init__(self, errors: list[str]):
        super().__init__(f"Shutdown errors: {errors}")
        self.errors = errors


class ModuleAlreadyShuttingDownError(ModuleShutdownError):
    """Raised when a module is already shutting down."""

    def __init__(self, module_id: str):
        super().__init__(f"Module {module_id} already shutting down")
        self.module_id = module_id


class ModuleShutdownTimeoutError(ModuleShutdownError):
    """Raised when module shutdown times out."""

    def __init__(self, module_id: str):
        super().__init__(f"Shutdown timeout for {module_id}")
        self.module_id = module_id


class ModuleAlreadyRegisteredError(ValueError):
    """Raised when a module ID is already registered."""

    def __init__(self, module_id: str):
        super().__init__(f"Module {module_id} already registered")
        self.module_id = module_id


class TaskNotFoundError(TaskError):
    """Raised when a task is not found."""

    def __init__(self, task_id: str):
        super().__init__(f"Task {task_id} not found")
        self.task_id = task_id
