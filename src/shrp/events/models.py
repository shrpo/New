"""SHRP Core - Event Models."""

from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4


@dataclass
class Event:
    """Base event class."""

    event_type: str
    data: Any = None
    source: str = ""
    event_id: str = field(default_factory=lambda: str(uuid4()))

    def __post_init__(self) -> None:
        if not self.event_type:
            self.event_type = self.__class__.__name__


# Common event types
@dataclass
class TaskStartedEvent(Event):
    task_id: str = ""
    worker_id: str = ""

    def __post_init__(self) -> None:
        super().__post_init__()
        self.event_type = "task.started"


@dataclass
class TaskCompletedEvent(Event):
    task_id: str = ""
    result: Any = None

    def __post_init__(self) -> None:
        super().__post_init__()
        self.event_type = "task.completed"


@dataclass
class TaskFailedEvent(Event):
    task_id: str = ""
    error: str = ""

    def __post_init__(self) -> None:
        super().__post_init__()
        self.event_type = "task.failed"


@dataclass
class ModuleInitializedEvent(Event):
    module_id: str = ""

    def __post_init__(self) -> None:
        super().__post_init__()
        self.event_type = "module.initialized"


@dataclass
class ModuleShutdownEvent(Event):
    module_id: str = ""

    def __post_init__(self) -> None:
        super().__post_init__()
        self.event_type = "module.shutdown"


@dataclass
class EngineShutdownEvent(Event):
    reason: str = ""

    def __post_init__(self) -> None:
        super().__post_init__()
        self.event_type = "engine.shutdown"
