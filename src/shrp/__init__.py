"""SHRP Core - AI Infrastructure Kernel.

SHRP Core provides a modular, extensible foundation for building AI systems
with built-in memory management, task execution, module lifecycle, and more.
"""

__version__ = "0.4.6-dev"

from .adapters import AdapterRegistry
from .api import create_app
from .core import (
    Config,
    CoreEngine,
    EngineState,
    HealthStatus,
)
from .decision import DecisionSystem
from .events import Event, EventBus
from .memory import MemoryEntry, MemoryManager
from .modules import ModuleManager
from .pipeline import InferencePipeline
from .tasks import Priority, Task, TaskManager

__all__ = [
    "CoreEngine",
    "Config",
    "EngineState",
    "HealthStatus",
    "MemoryManager",
    "MemoryEntry",
    "ModuleManager",
    "TaskManager",
    "Task",
    "Priority",
    "EventBus",
    "Event",
    "DecisionSystem",
    "InferencePipeline",
    "AdapterRegistry",
    "create_app",
]
