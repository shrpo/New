"""SHRP Core - Core Engine with State Machine."""

import asyncio
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

from .config import Config
from .exceptions import InitializationError, ShutdownError

logger = logging.getLogger(__name__)


class EngineState(Enum):
    """Engine lifecycle states."""
    UNINITIALIZED = "uninitialized"
    INITIALIZING = "initializing"
    RUNNING = "running"
    SHUTTING_DOWN = "shutting_down"
    STOPPED = "stopped"
    ERROR = "error"
    SHUTDOWN_FAILED = "shutdown_failed"


@dataclass
class HealthStatus:
    """Health check result."""
    healthy: bool
    state: EngineState
    components: dict[str, bool]
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class ShutdownResult:
    """Result of shutdown operation."""
    success: bool
    timed_out: bool
    cancelled_tasks: int
    errors: list[str] = field(default_factory=list)


class CoreEngine:
    """
    Core engine coordinating all SHRP components.
    
    Manages lifecycle: UNINITIALIZED -> INITIALIZING -> RUNNING -> SHUTTING_DOWN -> STOPPED
    Implements transactional shutdown and re-initialization guard.
    """
    
    def __init__(self, config: Optional[Config] = None):
        self._config = config or Config.load()
        self._state = EngineState.UNINITIALIZED
        self._state_lock = asyncio.Lock()
        self._shutdown_lock = asyncio.Lock()
        self._shutdown_task: Optional[asyncio.Task] = None
        self._components: dict[str, Any] = {}
        self._initialized = False
        self._shutdown_complete = asyncio.Event()
        self._shutdown_complete.set()  # Initially "complete" (not shutting down)
    
    @property
    def state(self) -> EngineState:
        return self._state
    
    @property
    def is_running(self) -> bool:
        return self._state == EngineState.RUNNING
    
    @property
    def config(self) -> Config:
        return self._config
    
    async def initialize(self) -> None:
        """Initialize all components. Idempotent if already initialized."""
        async with self._state_lock:
            if self._state == EngineState.INITIALIZING:
                raise InitializationError("Initialization already in progress")
            if self._state == EngineState.RUNNING:
                logger.info("Engine already initialized")
                return
            if self._state in (EngineState.SHUTTING_DOWN, EngineState.SHUTDOWN_FAILED):
                raise InitializationError(
                    "Cannot initialize during/after failed shutdown. "
                    "Create new engine instance."
                )
            
            self._state = EngineState.INITIALIZING
            logger.info("Initializing CoreEngine...")
        
        try:
            # Initialize components in order
            # Memory first (others may depend on it)
            from ..memory.manager import MemoryManager
            memory = MemoryManager(self._config.memory)
            await memory.initialize()
            self._components["memory"] = memory
            
            # Module manager
            from ..modules.manager import ModuleManager
            modules = ModuleManager(self._config.modules)
            await modules.initialize_all()
            self._components["modules"] = modules
            
            # Task manager
            from ..tasks.manager import TaskManager
            tasks = TaskManager(self._config.tasks)
            await tasks.start()
            self._components["tasks"] = tasks
            
            # Event bus
            from ..events.bus import EventBus
            events = EventBus()
            await events.start()
            self._components["events"] = events
            
            # Decision system (placeholder)
            from ..decision.system import DecisionSystem
            decision = DecisionSystem()
            await decision.initialize()
            self._components["decision"] = decision
            
            # Pipeline (placeholder)
            from ..pipeline.engine import InferencePipeline
            pipeline = InferencePipeline()
            await pipeline.initialize()
            self._components["pipeline"] = pipeline
            
            # Adapters (placeholder)
            from ..adapters.registry import AdapterRegistry
            adapters = AdapterRegistry()
            await adapters.initialize()
            self._components["adapters"] = adapters
            
            async with self._state_lock:
                self._state = EngineState.RUNNING
                self._initialized = True
                logger.info("CoreEngine initialized successfully")
        
        except Exception as e:
            async with self._state_lock:
                self._state = EngineState.ERROR
            # Attempt rollback
            await self._rollback_initialization()
            raise InitializationError(f"Initialization failed: {e}") from e
    
    async def _rollback_initialization(self) -> None:
        """Rollback partially initialized components."""
        logger.warning("Rolling back initialization...")
        for name in reversed(list(self._components.keys())):
            component = self._components[name]
            try:
                if hasattr(component, "shutdown"):
                    await component.shutdown()
                elif hasattr(component, "close"):
                    await component.close()
            except Exception as e:
                logger.error(f"Rollback failed for {name}: {e}")
        self._components.clear()
    
    async def start(self) -> None:
        """Start the engine (alias for initialize if not done)."""
        if not self._initialized:
            await self.initialize()
    
    async def shutdown(
        self,
        cancel_queued: bool = False,
        timeout: Optional[float] = None
    ) -> ShutdownResult:
        """
        Shutdown engine transactionally.
        
        Args:
            cancel_queued: If True, cancel queued tasks. If False, wait for drain.
            timeout: Override default shutdown timeout.
        
        Returns:
            ShutdownResult with success status and details.
        """
        timeout = timeout or self._config.engine.shutdown_timeout
        
        async with self._shutdown_lock:
            if self._shutdown_task is not None:
                # Another shutdown in progress - wait for it
                logger.warning("Shutdown already in progress, waiting...")
                try:
                    return await asyncio.wait_for(self._shutdown_task, timeout=timeout)
                except asyncio.TimeoutError:
                    pass  # Fall through to force shutdown
            
            self._shutdown_task = asyncio.current_task()
            self._shutdown_complete.clear()
        
        try:
            return await self._perform_shutdown(cancel_queued, timeout)
        finally:
            self._shutdown_task = None
            self._shutdown_complete.set()
    
    async def _perform_shutdown(
        self,
        cancel_queued: bool,
        timeout: float
    ) -> ShutdownResult:
        """Internal shutdown implementation."""
        async with self._state_lock:
            if self._state in (EngineState.SHUTTING_DOWN, EngineState.STOPPED):
                logger.info("Already shutting down or stopped")
                return ShutdownResult(success=True, timed_out=False, cancelled_tasks=0)
            if self._state == EngineState.UNINITIALIZED:
                return ShutdownResult(success=True, timed_out=False, cancelled_tasks=0)
            
            self._state = EngineState.SHUTTING_DOWN
        
        errors = []
        cancelled_tasks = 0
        timed_out = False
        
        try:
            # 1. Stop accepting new tasks
            if "tasks" in self._components:
                self._components["tasks"].stop_accepting()
            
            # 2. Shutdown task manager (drains queue, waits for workers)
            if "tasks" in self._components:
                try:
                    task_result = await asyncio.wait_for(
                        self._components["tasks"].shutdown(cancel_queued=cancel_queued),
                        timeout=timeout * 0.6  # Reserve time for other components
                    )
                    cancelled_tasks = task_result.cancelled_count
                except asyncio.TimeoutError:
                    timed_out = True
                    errors.append("Task manager shutdown timed out")
                except Exception as e:
                    errors.append(f"Task manager shutdown error: {e}")
            
            # 3. Shutdown other components (parallel where safe)
            shutdown_tasks = []
            for name in ["adapters", "pipeline", "decision", "events", "modules"]:
                if name in self._components:
                    comp = self._components[name]
                    if hasattr(comp, "shutdown"):
                        shutdown_tasks.append(self._safe_shutdown(name, comp))
            
            if shutdown_tasks:
                results = await asyncio.gather(*shutdown_tasks, return_exceptions=True)
                for name, result in zip(
                    [n for n in ["adapters", "pipeline", "decision", "events", "modules"] if n in self._components],
                    results
                ):
                    if isinstance(result, Exception):
                        errors.append(f"{name} shutdown error: {result}")
            
            # 4. Close memory LAST (after all tasks done)
            if "memory" in self._components:
                try:
                    await asyncio.wait_for(
                        self._components["memory"].shutdown(),
                        timeout=timeout * 0.2
                    )
                except asyncio.TimeoutError:
                    timed_out = True
                    errors.append("Memory shutdown timed out")
                except Exception as e:
                    errors.append(f"Memory shutdown error: {e}")
            
            async with self._state_lock:
                if errors or timed_out:
                    self._state = EngineState.SHUTDOWN_FAILED
                else:
                    self._state = EngineState.STOPPED
                self._initialized = False
            
            return ShutdownResult(
                success=len(errors) == 0 and not timed_out,
                timed_out=timed_out,
                cancelled_tasks=cancelled_tasks,
                errors=errors
            )
        
        except Exception as e:
            async with self._state_lock:
                self._state = EngineState.SHUTDOWN_FAILED
            errors.append(f"Shutdown failed: {e}")
            return ShutdownResult(
                success=False,
                timed_out=False,
                cancelled_tasks=cancelled_tasks,
                errors=errors
            )
    
    async def _safe_shutdown(self, name: str, component: Any) -> None:
        """Safely shutdown a component."""
        try:
            if hasattr(component, "shutdown"):
                await component.shutdown()
            elif hasattr(component, "close"):
                await component.close()
        except Exception as e:
            logger.error(f"Error shutting down {name}: {e}")
            raise
    
    async def reinitialize(self) -> None:
        """
        Reinitialize engine after shutdown.
        
        Raises:
            InitializationError: If previous shutdown was incomplete.
        """
        async with self._state_lock:
            if self._state == EngineState.SHUTDOWN_FAILED:
                raise InitializationError(
                    "Cannot reinitialize after failed shutdown. "
                    "Create new engine instance."
                )
            if self._state == EngineState.SHUTTING_DOWN:
                # Wait for shutdown to complete
                pass  # Will be handled by shutdown lock
            if self._state == EngineState.RUNNING:
                logger.info("Already running")
                return
        
        # Wait for any ongoing shutdown
        if self._shutdown_task is not None:
            await self._shutdown_complete.wait()
        
        # Verify we can proceed
        async with self._state_lock:
            if self._state == EngineState.SHUTDOWN_FAILED:
                raise InitializationError(
                    "Previous shutdown failed. Create new engine instance."
                )
        
        # Reinitialize
        await self.initialize()
    
    def health_check(self) -> HealthStatus:
        """Check health of all components."""
        components = {}
        details = {}
        
        for name, comp in self._components.items():
            try:
                if hasattr(comp, "health_check"):
                    components[name] = comp.health_check()
                elif hasattr(comp, "is_healthy"):
                    components[name] = comp.is_healthy()
                else:
                    components[name] = True  # Assume healthy if no check
            except Exception as e:
                components[name] = False
                details[name] = str(e)
        
        healthy = all(components.values()) and self._state == EngineState.RUNNING
        
        return HealthStatus(
            healthy=healthy,
            state=self._state,
            components=components,
            details=details
        )
    
    def get_component(self, name: str) -> Any:
        """Get a component by name."""
        return self._components.get(name)
    
    async def __aenter__(self) -> "CoreEngine":
        await self.initialize()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.shutdown()