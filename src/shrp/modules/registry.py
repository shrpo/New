"""SHRP Core - Module Registry."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from shrp.core.exceptions import ModuleAlreadyRegisteredError

from .lifecycle import ModuleState


@dataclass
class ModuleInfo:
    """Information about a registered module."""

    module_id: str
    instance: Any
    initialize_fn: Callable
    shutdown_fn: Callable
    dependencies: list[str] = field(default_factory=list)
    state: ModuleState = ModuleState.UNINITIALIZED
    error: Exception | None = None


class ModuleRegistry:
    """Registry for module management."""

    def __init__(self) -> None:
        self._modules: dict[str, ModuleInfo] = {}
        self._init_order: list[str] = []

    def register(
        self,
        module_id: str,
        instance: Any,
        initialize_fn: Callable,
        shutdown_fn: Callable,
        dependencies: list[str] | None = None,
    ) -> None:
        """Register a module."""
        if module_id in self._modules:
            raise ModuleAlreadyRegisteredError(module_id)

        self._modules[module_id] = ModuleInfo(
            module_id=module_id,
            instance=instance,
            initialize_fn=initialize_fn,
            shutdown_fn=shutdown_fn,
            dependencies=dependencies or [],
        )

    def unregister(self, module_id: str) -> bool:
        """Unregister a module."""
        if module_id in self._modules:
            del self._modules[module_id]
            if module_id in self._init_order:
                self._init_order.remove(module_id)
            return True
        return False

    def get(self, module_id: str) -> ModuleInfo | None:
        """Get module info."""
        return self._modules.get(module_id)

    def get_instance(self, module_id: str) -> Any | None:
        """Get module instance."""
        info = self._modules.get(module_id)
        return info.instance if info else None

    def all_modules(self) -> dict[str, ModuleInfo]:
        """Get all modules."""
        return self._modules.copy()

    def set_state(self, module_id: str, state: ModuleState, error: Exception | None = None) -> None:
        """Set module state."""
        if module_id in self._modules:
            self._modules[module_id].state = state
            self._modules[module_id].error = error

    def get_initialization_order(self) -> list[str]:
        """Get modules in initialization order (dependencies first)."""
        # Simple topological sort
        visited = set()
        order = []

        def visit(module_id: str) -> None:
            if module_id in visited:
                return
            visited.add(module_id)
            info = self._modules.get(module_id)
            if info:
                for dep in info.dependencies:
                    if dep in self._modules:
                        visit(dep)
            order.append(module_id)

        for module_id in self._modules:
            visit(module_id)

        self._init_order = order
        return order
