"""SHRP Core - Core Engine with State Machine."""

import asyncio
import logging
from dataclasses import dataclass, field
from enum import Enum
from types import TracebackType
from typing import Any, cast

from shrp.adapters.base import AdapterRegistry
from shrp.core.exceptions import (
    InitializationFailedError,
    InitializationInProgressError,
    InitializationShutdownError,
)
from shrp.decision.system import DecisionSystem
from shrp.events.bus import EventBus
from shrp.memory.manager import MemoryManager
from shrp.modules.manager import ModuleManager
from shrp.pipeline.engine import InferencePipeline
from shrp.tasks.manager import TaskManager
from shrp.tasks.models import ShutdownResult
from shrp.tasks.registry import CoroutineRegistry
from shrp.text import TextManager

from .config import Config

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


class CoreEngine:
    """
    Core engine coordinating all SHRP components.

    Manages lifecycle: UNINITIALIZED -> INITIALIZING -> RUNNING -> SHUTTING_DOWN -> STOPPED
    Implements transactional shutdown and re-initialization guard.
    """

    def __init__(self, config: Config | None = None):
        self._config = config or Config.load()
        self._state = EngineState.UNINITIALIZED
        self._state_lock = asyncio.Lock()
        self._shutdown_lock = asyncio.Lock()
        self._shutdown_task: asyncio.Task | None = None
        self._components: dict[str, Any] = {}
        self._initialized = False
        self._shutdown_complete = asyncio.Event()
        self._shutdown_complete.set()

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
                raise InitializationInProgressError
            if self._state == EngineState.RUNNING:
                logger.info("Engine already initialized")
                return
            if self._state in (EngineState.SHUTTING_DOWN, EngineState.SHUTDOWN_FAILED):
                raise InitializationShutdownError

            self._state = EngineState.INITIALIZING
            logger.info("Initializing CoreEngine...")

        try:
            memory = MemoryManager(self._config.memory)
            await memory.initialize()
            self._components["memory"] = memory

            modules = ModuleManager(self._config.modules)
            await modules.initialize_all()
            self._components["modules"] = modules

            tasks = TaskManager(self._config.tasks)
            await tasks.start()
            self._components["tasks"] = tasks

            text = TextManager(self._config.text.storage_path)
            await text.initialize()
            self._components["text"] = text

            registry = CoroutineRegistry(self._config.tasks.registry_config)
            registry.attach_task_manager(tasks)
            await registry.initialize()
            self._components["coroutine_registry"] = registry

            await text.register_coroutines(registry, tasks)

            events = EventBus()
            await events.start()
            self._components["events"] = events

            decision = DecisionSystem()
            await decision.initialize()
            self._components["decision"] = decision

            pipeline = InferencePipeline()
            await pipeline.initialize()
            self._components["pipeline"] = pipeline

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
            await self._rollback_initialization()
            raise InitializationFailedError(e) from e

    async def _rollback_initialization(self) -> None:
        """Rollback partially initialized components."""
        logger.warning("Rolling back initialization...")
        for name in reversed(list(self._components.keys())):
            component = self._components[name]
            try:
                if hasattr(component, "shutdown_all"):
                    await component.shutdown_all()
                elif hasattr(component, "shutdown"):
                    await component.shutdown()
                elif hasattr(component, "close"):
                    await component.close()
            except Exception:
                logger.exception("Rollback failed for %s", name)
        self._components.clear()

    async def start(self) -> None:
        """Start the engine (alias for initialize if not done)."""
        if not self._initialized:
            await self.initialize()

    async def shutdown(
        self,
        cancel_queued: bool = False,
        timeout: float | None = None,  # noqa: ASYNC109
    ) -> ShutdownResult:
        """Shutdown engine transactionally."""
        if timeout is None:
            timeout = self._config.engine.shutdown_timeout

        async with self._shutdown_lock:
            task = self._shutdown_task
            if task is None or task.done():
                self._shutdown_complete.clear()
                task = asyncio.create_task(self._perform_shutdown(cancel_queued, timeout))
                task.add_done_callback(self._on_shutdown_done)
                self._shutdown_task = task

        # Await OUTSIDE the lock. Shield protects the task from cancellation,
        # but we must still wait for it to finish before returning.
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            # Wait for shutdown to complete before propagating cancellation
            if not task.done():
                await task
            raise

    def _on_shutdown_done(self, task: "asyncio.Task[ShutdownResult]") -> None:
        if self._shutdown_task is task:
            self._shutdown_task = None
            self._shutdown_complete.set()

    async def _perform_shutdown(
        self, cancel_queued: bool, shutdown_timeout: float
    ) -> ShutdownResult:
        """Internal shutdown implementation."""
        timeout = shutdown_timeout
        async with self._state_lock:
            if self._state in (EngineState.SHUTTING_DOWN, EngineState.STOPPED):
                logger.info("Already shutting down or stopped")
                return ShutdownResult(success=True, timed_out=False, cancelled_count=0)
            if self._state == EngineState.UNINITIALIZED:
                return ShutdownResult(success=True, timed_out=False, cancelled_count=0)
            self._state = EngineState.SHUTTING_DOWN

        errors: list[str] = []
        cancelled_tasks = 0
        timed_out = False

        if "text" in self._components:
            try:
                await self._components["text"].shutdown()
            except Exception as e:
                logger.warning("text shutdown failed: %s", e)
                errors.append(f"Shutdown failed: text: {e}")

        if "tasks" in self._components:
            try:
                self._components["tasks"].stop_accepting()
            except Exception as e:
                logger.warning("stop_accepting failed: %s", e)
                errors.append(f"Shutdown failed: stop_accepting: {e}")

        try:
            cancelled_tasks = await self._shutdown_task_manager(cancel_queued, timeout, errors)

            await self._shutdown_other_components(errors, timeout)
            await self._shutdown_memory(timeout, errors)
        except asyncio.CancelledError:
            errors.append("Shutdown cancelled")
            raise
        finally:
            async with self._state_lock:
                if errors:
                    self._state = EngineState.SHUTDOWN_FAILED
                else:
                    self._state = EngineState.STOPPED
                self._initialized = False

        timed_out = any("timed out" in e for e in errors)
        return ShutdownResult(
            success=len(errors) == 0,
            timed_out=timed_out,
            cancelled_count=cancelled_tasks,
            errors=errors,
        )

    async def _shutdown_task_manager(
        self, cancel_queued: bool, timeout_val: float, errors: list[str]
    ) -> int:
        """Shutdown task manager and capture cancelled count."""
        if "tasks" not in self._components:
            return 0
        try:
            task_result = await asyncio.wait_for(
                self._components["tasks"].shutdown(cancel_queued=cancel_queued),
                timeout=timeout_val * 0.6,
            )
        except TimeoutError:
            errors.append("Task manager shutdown timed out")
            return 0
        except asyncio.CancelledError:
            errors.append("Task manager shutdown cancelled")
            raise
        except Exception as e:
            errors.append(f"Task manager shutdown error: {e}")
            return 0
        else:
            return cast(int, task_result.cancelled_count)

    async def _shutdown_other_components(self, errors: list[str], timeout_val: float) -> None:
        """Shutdown adapters, pipeline, decision, events,
        coroutine_registry, modules sequentially with deadline-based timeout.
        """
        component_order = [
            "adapters",
            "pipeline",
            "decision",
            "events",
            "coroutine_registry",
            "modules",
            "text",
        ]
        # Count only components that HAVE a shutdown method
        components_with_shutdown = [
            n
            for n in component_order
            if n in self._components
            and (
                (n == "modules" and hasattr(self._components[n], "shutdown_all"))
                or hasattr(self._components[n], "shutdown")
            )
        ]
        remaining = len(components_with_shutdown)
        deadline = asyncio.get_running_loop().time() + timeout_val * 0.2

        for name in component_order:
            if name not in self._components:
                continue
            comp = self._components[name]
            if not (
                (name == "modules" and hasattr(comp, "shutdown_all")) or hasattr(comp, "shutdown")
            ):
                continue  # skip components without shutdown method

            remaining -= 1
            # Deadline-based: divide remaining time among remaining components
            time_left = deadline - asyncio.get_running_loop().time()
            component_timeout = time_left / max(remaining + 1, 1)
            component_timeout = max(component_timeout, 0.1)  # minimum floor

            try:
                if name == "modules" and hasattr(comp, "shutdown_all"):
                    await asyncio.wait_for(comp.shutdown_all(), timeout=component_timeout)
                elif hasattr(comp, "shutdown"):
                    await asyncio.wait_for(self._safe_shutdown(comp), timeout=component_timeout)
            except TimeoutError:
                logger.warning("Shutdown of %s timed out", name)
                errors.append(f"{name} shutdown timed out")
            except Exception as e:
                logger.exception("Error shutting down %s", name)
                errors.append(f"{name} shutdown error: {e}")

    async def _shutdown_memory(self, timeout_val: float, errors: list[str]) -> None:
        """Shutdown memory manager."""
        if "memory" not in self._components:
            return
        try:
            memory = self._components["memory"]
            await asyncio.wait_for(memory.shutdown(), timeout=timeout_val * 0.2)
        except TimeoutError:
            errors.append("Memory shutdown timed out")
        except Exception as e:
            errors.append(f"Memory shutdown error: {e}")

    async def _safe_shutdown(self, component: Any) -> None:
        """Safely shutdown a component."""
        if hasattr(component, "shutdown"):
            await component.shutdown()
        elif hasattr(component, "close"):
            await component.close()

    async def reinitialize(self) -> None:
        """Reinitialize engine after shutdown."""
        async with self._state_lock:
            if self._state == EngineState.SHUTDOWN_FAILED:
                raise InitializationShutdownError
            if self._state == EngineState.SHUTTING_DOWN:
                pass
            if self._state == EngineState.RUNNING:
                logger.info("Already running")
                return

        if self._shutdown_task is not None:
            await self._shutdown_complete.wait()

        async with self._state_lock:
            if self._state.value == EngineState.SHUTDOWN_FAILED.value:
                raise InitializationShutdownError

        await self.initialize()

    def health_check(self) -> HealthStatus:
        """Check health of all components."""
        components = {}
        details = {}

        for name, comp in self._components.items():
            try:
                if hasattr(comp, "health_check"):
                    result = comp.health_check()
                    if isinstance(result, dict):
                        components[name] = all(result.values())
                    else:
                        components[name] = bool(result)
                elif hasattr(comp, "is_healthy"):
                    components[name] = comp.is_healthy()
                else:
                    components[name] = True
            except Exception:
                components[name] = False
                details[name] = "unknown error"

        healthy = all(components.values()) and self._state == EngineState.RUNNING

        return HealthStatus(
            healthy=healthy, state=self._state, components=components, details=details
        )

    def get_component(self, name: str) -> Any:
        """Get a component by name."""
        return self._components.get(name)

    async def __aenter__(self) -> "CoreEngine":
        await self.initialize()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        await self.shutdown()
