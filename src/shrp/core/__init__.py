"""SHRP Core - Core Package."""

import importlib
from typing import Any

from shrp.tasks.models import ShutdownResult

from .config import APIConfig, Config, EngineConfig, MemoryConfig, ModulesConfig, TasksConfig
from .exceptions import (
    AdapterError,
    ConfigurationError,
    EventBusError,
    InitializationError,
    InvalidPriorityError,
    MemoryError,
    ModuleError,
    ModuleInitError,
    ModuleShutdownError,
    ModuleStateError,
    PipelineError,
    QueueFullError,
    SHRPError,
    ShutdownError,
    TaskError,
    TaskExecutionError,
    TaskIdConflictError,
    TaskSubmitError,
)

__all__ = [
    "CoreEngine",
    "EngineState",
    "HealthStatus",
    "ShutdownResult",
    "Config",
    "EngineConfig",
    "MemoryConfig",
    "ModulesConfig",
    "TasksConfig",
    "APIConfig",
    "SHRPError",
    "ConfigurationError",
    "InitializationError",
    "ModuleError",
    "ModuleInitError",
    "ModuleShutdownError",
    "ModuleStateError",
    "TaskError",
    "TaskSubmitError",
    "TaskExecutionError",
    "TaskIdConflictError",
    "QueueFullError",
    "InvalidPriorityError",
    "MemoryError",
    "ShutdownError",
    "AdapterError",
    "EventBusError",
    "PipelineError",
]

_ENGINE_EXPORTS = frozenset({"CoreEngine", "EngineState", "HealthStatus"})


def __getattr__(name: str) -> Any:
    """Lazily expose engine symbols to avoid a circular import with adapters."""
    if name in _ENGINE_EXPORTS:
        engine = importlib.import_module(".engine", __name__)
        return getattr(engine, name)
    msg = f"module {__name__!r} has no attribute {name!r}"
    raise AttributeError(msg)
