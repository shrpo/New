"""SHRP Core - Module Manager with Init Lock & Rollback."""

import asyncio
import logging
from collections.abc import Callable
from typing import Any

from shrp.core.config import ModulesConfig
from shrp.core.exceptions import (
    ModuleAlreadyInitializingError,
    ModuleAlreadyShuttingDownError,
    ModuleInitError,
    ModuleInitTimeoutError,
    ModuleNotFoundError,
    ModuleNotRegisteredError,
    ModuleShutdownError,
    ModuleShutdownErrorsError,
    ModuleShutdownTimeoutError,
)

from .lifecycle import ModuleState
from .registry import ModuleRegistry

logger = logging.getLogger(__name__)


class ModuleManager:
    """
    Module manager with initialization lock and guaranteed rollback.

    Fixes from error log:
    - C-08: Initialization lock prevents concurrent init
    - C-08: Rollback on failure including BaseException (CancelledError, KeyboardInterrupt)
    - C-08: Partial init cleanup via try/finally
    """

    def __init__(self, config: ModulesConfig):
        self._config = config
        self._registry = ModuleRegistry()
        self._init_lock = asyncio.Lock()
        self._initialized = False

    def register(
        self,
        module_id: str,
        instance: Any,
        initialize_fn: Callable,
        shutdown_fn: Callable,
        dependencies: list[str] | None = None,
    ) -> None:
        """Register a module."""
        self._registry.register(module_id, instance, initialize_fn, shutdown_fn, dependencies)

    def unregister(self, module_id: str) -> bool:
        """Unregister a module."""
        return self._registry.unregister(module_id)

    def get_module(self, module_id: str) -> Any:
        """Get module instance."""
        instance = self._registry.get_instance(module_id)
        if instance is None:
            raise ModuleNotFoundError(module_id)
        return instance

    async def initialize_all(self) -> None:
        """
        Initialize all modules in dependency order.

        Uses async lock to prevent concurrent initialization.
        Guarantees rollback on any failure (including BaseException).
        """
        async with self._init_lock:
            if self._initialized:
                logger.info("Modules already initialized")
                return

            order = self._registry.get_initialization_order()
            logger.info(f"Initializing modules in order: {order}")

            initialized_modules = []

            try:
                for module_id in order:
                    await self._initialize_module(module_id)
                    initialized_modules.append(module_id)

                self._initialized = True
                logger.info("All modules initialized successfully")

            except BaseException:  # Catches CancelledError, KeyboardInterrupt, etc.
                logger.exception("Initialization failed at %s", module_id)
                # Rollback in reverse order
                await self._rollback_modules(initialized_modules)
                raise

    async def _initialize_module(self, module_id: str) -> None:
        """Initialize a single module."""
        info = self._registry.get(module_id)
        if not info:
            raise ModuleNotRegisteredError(module_id)

        if info.state == ModuleState.INITIALIZED:
            logger.debug(f"Module {module_id} already initialized")
            return

        if info.state == ModuleState.INITIALIZING:
            raise ModuleAlreadyInitializingError(module_id)

        self._registry.set_state(module_id, ModuleState.INITIALIZING)

        try:
            # Call initialize function with timeout
            await asyncio.wait_for(
                info.initialize_fn(info.instance), timeout=self._config.init_timeout
            )
            self._registry.set_state(module_id, ModuleState.INITIALIZED)
            logger.info(f"Module {module_id} initialized")

        except TimeoutError:
            self._registry.set_state(
                module_id,
                ModuleState.ERROR,
                ModuleInitTimeoutError(module_id),
            )
            raise ModuleInitTimeoutError(module_id) from None

        except BaseException as e:
            self._registry.set_state(
                module_id,
                ModuleState.ERROR,
                e if isinstance(e, Exception) else ModuleInitError(str(e)),
            )
            raise

    async def _rollback_modules(self, initialized_modules: list[str]) -> None:
        """Rollback initialized modules in reverse order."""
        logger.warning(f"Rolling back modules: {initialized_modules[::-1]}")

        for module_id in reversed(initialized_modules):
            info = self._registry.get(module_id)
            if not info:
                continue

            try:
                if info.state in (ModuleState.INITIALIZED, ModuleState.INITIALIZING):
                    await asyncio.wait_for(
                        info.shutdown_fn(info.instance), timeout=self._config.shutdown_timeout
                    )
                    logger.info(f"Rolled back module {module_id}")
            except BaseException:
                logger.exception("Rollback failed for %s", module_id)

            self._registry.set_state(module_id, ModuleState.UNINITIALIZED)

    async def initialize(self, module_id: str) -> None:
        """Initialize a single module (and its dependencies)."""
        async with self._init_lock:
            if self._initialized:
                # If already fully initialized, just init this one
                await self._initialize_module(module_id)
                return

        # Not initialized yet: initialize_all() takes the lock itself, and
        # asyncio.Lock is not re-entrant, so it must be called outside the lock.
        await self.initialize_all()

    async def shutdown_all(self) -> None:
        """Shutdown all modules in reverse initialization order."""
        if not self._initialized:
            logger.info("No modules to shutdown")
            return

        order = self._registry.get_initialization_order()
        logger.info(f"Shutting down modules in reverse order: {order[::-1]}")

        errors = []

        for module_id in reversed(order):
            try:
                await self.shutdown(module_id)
            except BaseException as e:
                logger.exception("Shutdown failed for %s", module_id)
                errors.append(f"{module_id}: {e}")

        self._initialized = False

        if errors:
            raise ModuleShutdownErrorsError(errors)

    async def shutdown(self, module_id: str) -> None:
        """Shutdown a single module."""
        info = self._registry.get(module_id)
        if not info:
            raise ModuleNotFoundError(module_id)

        if info.state == ModuleState.SHUTDOWN:
            logger.debug(f"Module {module_id} already shutdown")
            return

        if info.state == ModuleState.SHUTTING_DOWN:
            raise ModuleAlreadyShuttingDownError(module_id)

        self._registry.set_state(module_id, ModuleState.SHUTTING_DOWN)

        try:
            await asyncio.wait_for(
                info.shutdown_fn(info.instance), timeout=self._config.shutdown_timeout
            )
            self._registry.set_state(module_id, ModuleState.SHUTDOWN)
            logger.info(f"Module {module_id} shutdown")

        except TimeoutError:
            self._registry.set_state(
                module_id,
                ModuleState.ERROR,
                ModuleShutdownTimeoutError(module_id),
            )
            raise ModuleShutdownTimeoutError(module_id) from None

        except BaseException as e:
            self._registry.set_state(
                module_id,
                ModuleState.ERROR,
                e if isinstance(e, Exception) else ModuleShutdownError(str(e)),
            )
            raise

    def health_check(self) -> dict[str, bool]:
        """Check health of all modules."""
        result = {}
        for module_id, info in self._registry.all_modules().items():
            result[module_id] = info.state == ModuleState.INITIALIZED
        return result

    @property
    def is_initialized(self) -> bool:
        return self._initialized
