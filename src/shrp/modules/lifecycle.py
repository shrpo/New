"""SHRP Core - Module Lifecycle States."""

from enum import Enum


class ModuleState(Enum):
    """Module lifecycle states."""

    UNINITIALIZED = "uninitialized"
    INITIALIZING = "initializing"
    INITIALIZED = "initialized"
    SHUTTING_DOWN = "shutting_down"
    SHUTDOWN = "shutdown"
    ERROR = "error"
