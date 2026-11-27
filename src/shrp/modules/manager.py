"""SHRP Core - Module Manager with Init Lock & Rollback."""

import asyncio
import logging
from typing import Any, Callable, Optional

from .lifecycle import ModuleState
from .registry import ModuleRegistry, ModuleInfo
from ..core.config import ModulesConfig
from ..core.exceptions import ModuleInitError, ModuleShutdownError, ModuleStateError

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
        dependencies: list[str] | None = None
    ) -> None:
        """Register a module."""
        self._registry.register(
            module_id, instance, initialize_fn, shutdown_fn, dependencies
        )
    
    def unregister(self, module_id: str) -> bool:
        """Unregister a module."""
        return self._registry.unregister(module_id)
    
    def get_module(self, module_id: str) -> Any:
        """Get module instance."""
        instance = self._registry.get_instance(module_id)
        if instance is None:
            raise ModuleStateError(f"Module {module_id} not found")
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
            
            except BaseException as e:  # Catches CancelledError, KeyboardInterrupt, etc.
                logger.error(f"Initialization failed at {module_id}: {e}")
                # Rollback in reverse order
                await self._rollback_modules(initialized_modules)
                raise
    
    async def _initialize_module(self, module_id: str) -> None:
        """Initialize a single module."""
        info = self._registry.get(module_id)
        if not info:
            raise ModuleInitError(f"Module {module_id} not registered")
        
        if info.state == ModuleState.INITIALIZED:
            logger.debug(f"Module {module_id} already initialized")
            return
        
        if info.state == ModuleState.INITIALIZING:
            raise ModuleInitError(f"Module {module_id} already initializing")
        
        self._registry.set_state(module_id, ModuleState.INITIALIZING)
        
        try:
            # Call initialize function with timeout
            await asyncio.wait_for(
                info.initialize_fn(info.instance),
                timeout=self._config.init_timeout
            )
            self._registry.set_state(module_id, ModuleState.INITIALIZED)
            logger.info(f"Module {module_id} initialized")
        
        except asyncio.TimeoutError:
            self._registry.set_state(module_id, ModuleState.ERROR, 
                                   ModuleInitError(f"Initialization timeout for {module_id}"))
            raise ModuleInitError(f"Initialization timeout for {module_id}")
        
        except BaseException as e:
            self._registry.set_state(module_id, ModuleState.ERROR, e)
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
                        info.shutdown_fn(info.instance),
                        timeout=self._config.shutdown_timeout
                    )
                    logger.info(f"Rolled back module {module_id}")
            except BaseException as e:
                logger.error(f"Rollback failed for {module_id}: {e}")
            
            self._registry.set_state(module_id, ModuleState.UNINITIALIZED)
    
    async def initialize(self, module_id: str) -> None:
        """Initialize a single module (and its dependencies)."""
        async with self._init_lock:
            if self._initialized:
                # If already fully initialized, just init this one
                await self._initialize_module(module_id)
                return
            
            # Otherwise initialize all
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
                logger.error(f"Shutdown failed for {module_id}: {e}")
                errors.append(f"{module_id}: {e}")
        
        self._initialized = False
        
        if errors:
            raise ModuleShutdownError(f"Shutdown errors: {errors}")
    
    async def shutdown(self, module_id: str) -> None:
        """Shutdown a single module."""
        info = self._registry.get(module_id)
        if not info:
            raise ModuleStateError(f"Module {module_id} not found")
        
        if info.state == ModuleState.SHUTDOWN:
            logger.debug(f"Module {module_id} already shutdown")
            return
        
        if info.state == ModuleState.SHUTTING_DOWN:
            raise ModuleShutdownError(f"Module {module_id} already shutting down")
        
        self._registry.set_state(module_id, ModuleState.SHUTTING_DOWN)
        
        try:
            await asyncio.wait_for(
                info.shutdown_fn(info.instance),
                timeout=self._config.shutdown_timeout
            )
            self._registry.set_state(module_id, ModuleState.SHUTDOWN)
            logger.info(f"Module {module_id} shutdown")
        
        except asyncio.TimeoutError:
            self._registry.set_state(module_id, ModuleState.ERROR,
                                   ModuleShutdownError(f"Shutdown timeout for {module_id}"))
            raise ModuleShutdownError(f"Shutdown timeout for {module_id}")
        
        except BaseException as e:
            self._registry.set_state(module_id, ModuleState.ERROR, e)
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