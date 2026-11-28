"""SHRP Core - Coroutine Registry.

Stores named coroutine functions with metadata so the API layer can execute
registered coroutines by name instead of accepting arbitrary coroutines over
HTTP. Registration validates that the target is a coroutine function and
captures its signature for introspection.
"""

from __future__ import annotations

import asyncio
import builtins
import inspect
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from shrp.core.exceptions import InvalidPriorityError, SHRPError
from shrp.tasks.models import Priority

logger = logging.getLogger(__name__)

CoroutineFunc = Callable[..., Awaitable[Any]]


class CoroutineRegistryError(SHRPError):
    """Base exception for coroutine registry errors."""


class CoroutineAlreadyRegisteredError(CoroutineRegistryError):
    """Raised when a coroutine name is already registered."""

    def __init__(self, name: str):
        super().__init__(f"Coroutine already registered: {name}")
        self.name = name


class CoroutineNotFoundError(CoroutineRegistryError):
    """Raised when a requested coroutine is not registered."""

    def __init__(self, name: str):
        super().__init__(f"Coroutine not found: {name}")
        self.name = name


class InvalidCoroutineError(CoroutineRegistryError):
    """Raised when a coroutine fails registration validation."""

    def __init__(self, name: str, reason: str):
        super().__init__(f"Invalid coroutine '{name}': {reason}")
        self.name = name
        self.reason = reason


def _coerce_priority(value: Any) -> Priority:
    """Coerce an int/Priority/None into a Priority instance."""
    if value is None:
        return Priority.NORMAL
    if isinstance(value, Priority):
        return value
    try:
        return Priority(value)
    except ValueError as exc:
        raise InvalidPriorityError(value) from exc


@dataclass(frozen=True)
class CoroutineSpec:
    """Registered coroutine definition with metadata."""

    name: str
    func: CoroutineFunc
    description: str = ""
    timeout: float | None = None
    priority: Priority = Priority.NORMAL
    signature: inspect.Signature | None = field(default=None, compare=False)

    def describe(self) -> dict[str, Any]:
        """Return a JSON-friendly description of the coroutine."""
        return {
            "name": self.name,
            "description": self.description,
            "timeout": self.timeout,
            "priority": self.priority.name,
            "parameters": (list(self.signature.parameters) if self.signature is not None else []),
        }


class CoroutineRegistry:
    """Registry of named coroutine functions available for execution."""

    def __init__(self, config: Any = None):
        self._config = config
        self._specs: dict[str, CoroutineSpec] = {}
        self._task_manager: Any = None
        self._initialized = False
        self._strict = bool(getattr(config, "strict_signatures", True)) if config else True
        default_timeout = getattr(config, "default_timeout", None) if config else None
        self._default_timeout = default_timeout

    @property
    def is_initialized(self) -> bool:
        return self._initialized

    @property
    def default_timeout(self) -> float | None:
        return self._default_timeout

    def attach_task_manager(self, task_manager: Any) -> None:
        """Attach a task manager used to schedule executed coroutines."""
        self._task_manager = task_manager

    def register(  # noqa: PLR0913
        self,
        name: str,
        func: CoroutineFunc,
        *,
        description: str = "",
        timeout: float | None = None,
        priority: Any = Priority.NORMAL,
        replace: bool = False,
    ) -> CoroutineSpec:
        """Register a coroutine function under a name."""
        if not isinstance(name, str) or not name:
            raise InvalidCoroutineError(str(name), "name must be a non-empty string")
        if not callable(func):
            raise InvalidCoroutineError(name, "object is not callable")
        if not asyncio.iscoroutinefunction(func):
            raise InvalidCoroutineError(name, "object is not a coroutine function")
        if name in self._specs and not replace:
            raise CoroutineAlreadyRegisteredError(name)

        try:
            signature: inspect.Signature | None = inspect.signature(func)
        except (TypeError, ValueError) as exc:
            if self._strict:
                raise InvalidCoroutineError(name, f"cannot inspect signature: {exc}") from exc
            signature = None

        spec = CoroutineSpec(
            name=name,
            func=func,
            description=description,
            timeout=timeout,
            priority=_coerce_priority(priority),
            signature=signature,
        )
        self._specs[name] = spec
        logger.info("Registered coroutine: %s", name)
        return spec

    def register_all(
        self, coroutines: Mapping[str, CoroutineFunc], **kwargs: Any
    ) -> builtins.list[CoroutineSpec]:
        """Register multiple coroutines that share common metadata."""
        return [self.register(name, func, **kwargs) for name, func in coroutines.items()]

    def unregister(self, name: str) -> bool:
        """Unregister a coroutine by name. Returns True if removed."""
        if name in self._specs:
            del self._specs[name]
            logger.info("Unregistered coroutine: %s", name)
            return True
        return False

    def get(self, name: str) -> CoroutineSpec | None:
        """Get a coroutine spec by name."""
        return self._specs.get(name)

    def list(self) -> builtins.list[str]:
        """List registered coroutine names."""
        return list(self._specs.keys())

    def specs(self) -> builtins.list[CoroutineSpec]:
        """Return all registered coroutine specs."""
        return list(self._specs.values())

    def describe(self) -> builtins.list[dict[str, Any]]:
        """Return descriptions for all registered coroutines."""
        return [spec.describe() for spec in self._specs.values()]

    async def execute(  # noqa: PLR0913
        self,
        name: str,
        *args: Any,
        task_manager: Any = None,
        task_id: str | None = None,
        priority: Any = None,
        timeout: float | None = None,  # noqa: ASYNC109
        metadata: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> Any:
        """Execute a registered coroutine by name.

        When a task manager is available (explicitly or attached) the coroutine
        is scheduled through it and the resulting TaskInfo is returned.
        Otherwise the coroutine is awaited directly and its result returned.
        """
        spec = self.get(name)
        if spec is None:
            raise CoroutineNotFoundError(name)

        coro = spec.func(*args, **kwargs)
        if not inspect.isawaitable(coro):
            msg = f"Coroutine '{name}' did not return an awaitable"
            raise CoroutineRegistryError(msg)

        effective_timeout = timeout
        if effective_timeout is None:
            effective_timeout = spec.timeout
        if effective_timeout is None:
            effective_timeout = self._default_timeout

        effective_priority = _coerce_priority(priority if priority is not None else spec.priority)

        manager = task_manager if task_manager is not None else self._task_manager
        if manager is not None:
            return await manager.submit(
                coro,
                task_id=task_id,
                priority=effective_priority,
                timeout=effective_timeout,
                _metadata=metadata,
            )

        try:
            if effective_timeout is not None and effective_timeout > 0:
                return await asyncio.wait_for(coro, timeout=effective_timeout)
            return await coro
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Coroutine %s failed during execution", name)
            raise

    async def initialize(self) -> None:
        """Mark the registry as initialized (called during engine startup)."""
        self._initialized = True
        logger.info("CoroutineRegistry initialized with %d coroutines", len(self._specs))

    async def shutdown(self) -> None:
        """Clear all registered coroutines."""
        self._specs.clear()
        self._task_manager = None
        self._initialized = False
        logger.info("CoroutineRegistry shutdown")

    def health_check(self) -> bool:
        """Health check for engine integration."""
        return self._initialized
