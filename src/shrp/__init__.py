"""SHRP Core - AI Infrastructure Kernel.

SHRP Core provides a modular, extensible foundation for building AI systems
with built-in memory management, task execution, module lifecycle, and more.
"""

__version__ = "0.4.6-dev"

from .core import (
    CoreEngine,
    Config,
    EngineState,
    HealthStatus,
)
from .memory import MemoryManager, MemoryEntry
from .modules import ModuleManager
from .tasks import TaskManager, Task, Priority
from .events import EventBus, Event
from .decision import DecisionSystem
from .pipeline import InferencePipeline
from .adapters import AdapterRegistry
from .api import create_app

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