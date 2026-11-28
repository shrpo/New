"""SHRP Core - Module Manager Tests."""

import asyncio

import pytest

from shrp.modules import ModuleManager


class TestModuleManager:
    """Test ModuleManager lifecycle."""

    @pytest.mark.asyncio
    async def test_register_and_initialize(self, test_config):
        """Test module registration and initialization."""
        manager = ModuleManager(test_config.modules)

        init_called = []
        shutdown_called = []

        async def init_fn(instance):
            init_called.append(instance)

        async def shutdown_fn(instance):
            shutdown_called.append(instance)

        class TestModule:
            def __init__(self):
                self.value = "test"

        module = TestModule()
        manager.register("test_module", module, init_fn, shutdown_fn)

        await manager.initialize_all()

        assert manager.is_initialized
        assert len(init_called) == 1
        assert init_called[0] is module

        info = manager.get_module("test_module")
        assert info is module

        await manager.shutdown_all()
        assert len(shutdown_called) == 1

    @pytest.mark.asyncio
    async def test_module_dependencies(self, test_config):
        """Test module initialization order respects dependencies."""
        manager = ModuleManager(test_config.modules)

        init_order = []

        async def make_init(name):
            async def init_fn(_instance):
                init_order.append(name)

            return init_fn

        async def shutdown_fn(instance):
            pass

        manager.register("module_a", "a", await make_init("a"), shutdown_fn)
        manager.register(
            "module_b", "b", await make_init("b"), shutdown_fn, dependencies=["module_a"]
        )
        manager.register(
            "module_c", "c", await make_init("c"), shutdown_fn, dependencies=["module_b"]
        )

        await manager.initialize_all()

        # Should be in dependency order
        assert init_order == ["a", "b", "c"]

        await manager.shutdown_all()

    @pytest.mark.asyncio
    async def test_rollback_on_failure(self, test_config):
        """Test rollback when initialization fails."""
        manager = ModuleManager(test_config.modules)

        init_called = []
        shutdown_called = []

        async def init_ok(_instance):
            init_called.append("ok")

        async def init_fail(_instance):
            init_called.append("fail")
            raise RuntimeError("Init failed")  # noqa: TRY003

        async def shutdown_fn(instance):
            shutdown_called.append(instance)

        manager.register("module_ok", "ok", init_ok, shutdown_fn)
        manager.register("module_fail", "fail", init_fail, shutdown_fn)

        with pytest.raises(RuntimeError, match="Init failed"):
            await manager.initialize_all()

        # Both should have been attempted, but rollback should have happened
        assert "ok" in init_called
        assert "fail" in init_called

        # The ok module should have been rolled back
        assert "ok" in shutdown_called

    @pytest.mark.asyncio
    async def test_concurrent_initialize_lock(self, test_config):
        """Test initialization lock prevents concurrent init."""
        manager = ModuleManager(test_config.modules)

        init_count = 0

        async def slow_init(_instance):
            nonlocal init_count
            init_count += 1
            await asyncio.sleep(0.1)

        async def shutdown_fn(instance):
            pass

        manager.register("slow_module", "slow", slow_init, shutdown_fn)

        # Try to initialize concurrently
        await asyncio.gather(
            manager.initialize_all(),
            manager.initialize_all(),
        )

        # Should only initialize once
        assert init_count == 1
        assert manager.is_initialized

        await manager.shutdown_all()

    @pytest.mark.asyncio
    async def test_health_check(self, test_config):
        """Test module health check."""
        manager = ModuleManager(test_config.modules)

        async def init_fn(instance):
            pass

        async def shutdown_fn(instance):
            pass

        manager.register("mod1", "1", init_fn, shutdown_fn)
        manager.register("mod2", "2", init_fn, shutdown_fn)

        health = manager.health_check()
        assert health == {"mod1": False, "mod2": False}

        await manager.initialize_all()

        health = manager.health_check()
        assert health == {"mod1": True, "mod2": True}

        await manager.shutdown_all()


import pytest
from shrp.core.exceptions import (
    ModuleNotFoundError,
    ModuleNotRegisteredError,
    ModuleAlreadyInitializingError,
    ModuleInitTimeoutError,
    ModuleInitError,
    ModuleAlreadyShuttingDownError,
    ModuleShutdownTimeoutError,
    ModuleShutdownError,
    ModuleShutdownErrorsError,
)
from shrp.modules.lifecycle import ModuleState


import pytest
from shrp.core.exceptions import (
    ModuleNotFoundError,
    ModuleNotRegisteredError,
    ModuleAlreadyInitializingError,
    ModuleInitTimeoutError,
    ModuleInitError,
    ModuleAlreadyShuttingDownError,
    ModuleShutdownTimeoutError,
    ModuleShutdownError,
    ModuleShutdownErrorsError,
)
from shrp.modules.lifecycle import ModuleState


class TestModuleManagerErrors:
    """Test ModuleManager error handling."""

    @pytest.mark.asyncio
    async def test_unregister_module(self, test_config):
        """Test unregistering a module."""
        manager = ModuleManager(test_config.modules)

        async def init_fn(instance):
            pass

        async def shutdown_fn(instance):
            pass

        manager.register("test_module", "instance", init_fn, shutdown_fn)
        result = manager.unregister("test_module")
        assert result is True

        result = manager.unregister("nonexistent")
        assert result is False

    @pytest.mark.asyncio
    async def test_get_module_not_found(self, test_config):
        """Test get_module raises ModuleNotFoundError."""
        manager = ModuleManager(test_config.modules)

        with pytest.raises(ModuleNotFoundError, match="Module nonexistent not found"):
            manager.get_module("nonexistent")

    @pytest.mark.asyncio
    async def test_initialize_module_already_initializing(self, test_config):
        """Test ModuleAlreadyInitializingError when module is initializing."""
        manager = ModuleManager(test_config.modules)

        init_started = asyncio.Event()
        init_continue = asyncio.Event()

        async def slow_init(_instance):
            init_started.set()
            await init_continue.wait()

        async def shutdown_fn(instance):
            pass

        manager.register("slow_module", "slow", slow_init, shutdown_fn)

        init_task = asyncio.create_task(manager.initialize_all())
        await init_started.wait()

        with pytest.raises(ModuleAlreadyInitializingError, match="slow_module already initializing"):
            await manager._initialize_module("slow_module")

        init_continue.set()
        await init_task
        await manager.shutdown_all()

    @pytest.mark.asyncio
    async def test_initialize_module_not_registered(self, test_config):
        """Test ModuleNotRegisteredError for unregistered module."""
        manager = ModuleManager(test_config.modules)

        with pytest.raises(ModuleNotRegisteredError, match="Module unknown not registered"):
            await manager._initialize_module("unknown")

    @pytest.mark.asyncio
    async def test_initialize_module_timeout(self, test_config):
        """Test ModuleInitTimeoutError when initialization times out."""
        config = test_config.modules
        config.init_timeout = 0.01
        manager = ModuleManager(config)

        async def very_slow_init(_instance):
            await asyncio.sleep(1.0)

        async def shutdown_fn(instance):
            pass

        manager.register("slow_module", "slow", very_slow_init, shutdown_fn)

        with pytest.raises(ModuleInitTimeoutError, match="Initialization timeout for slow_module"):
            await manager.initialize_all()

    @pytest.mark.asyncio
    async def test_initialize_module_base_exception(self, test_config):
        """Test BaseException during initialization is handled."""
        manager = ModuleManager(test_config.modules)

        async def init_fail_base(_instance):
            raise KeyboardInterrupt()

        async def shutdown_fn(instance):
            pass

        manager.register("fail_module", "fail", init_fail_base, shutdown_fn)

        with pytest.raises(KeyboardInterrupt):
            await manager.initialize_all()

        info = manager._registry.get("fail_module")
        assert info.state == ModuleState.ERROR

    @pytest.mark.asyncio
    async def test_initialize_single_module_after_full_init(self, test_config):
        """Test initialize() for single module after full initialization."""
        manager = ModuleManager(test_config.modules)

        init_called = []

        async def init_fn(_instance):
            init_called.append("init")

        async def shutdown_fn(instance):
            pass

        manager.register("mod1", "1", init_fn, shutdown_fn)
        await manager.initialize_all()
        init_called.clear()

        await manager.initialize("mod1")
        assert len(init_called) == 0

        await manager.shutdown_all()

    @pytest.mark.asyncio
    async def test_shutdown_all_not_initialized(self, test_config):
        """Test shutdown_all when not initialized."""
        manager = ModuleManager(test_config.modules)
        await manager.shutdown_all()

    @pytest.mark.asyncio
    async def test_shutdown_module_not_found(self, test_config):
        """Test shutdown raises ModuleNotFoundError."""
        manager = ModuleManager(test_config.modules)

        with pytest.raises(ModuleNotFoundError, match="Module nonexistent not found"):
            await manager.shutdown("nonexistent")

    @pytest.mark.asyncio
    async def test_shutdown_module_already_shutting_down(self, test_config):
        """Test ModuleAlreadyShuttingDownError when module is shutting down."""
        manager = ModuleManager(test_config.modules)

        shutdown_started = asyncio.Event()
        shutdown_continue = asyncio.Event()

        async def init_fn(_instance):
            pass

        async def slow_shutdown(_instance):
            shutdown_started.set()
            await shutdown_continue.wait()

        manager.register("slow_module", "slow", init_fn, slow_shutdown)
        await manager.initialize_all()

        shutdown_task = asyncio.create_task(manager.shutdown("slow_module"))
        await shutdown_started.wait()

        with pytest.raises(ModuleAlreadyShuttingDownError, match="slow_module already shutting down"):
            await manager.shutdown("slow_module")

        shutdown_continue.set()
        await shutdown_task
        await manager.shutdown_all()

    @pytest.mark.asyncio
    async def test_shutdown_module_timeout(self, test_config):
        """Test ModuleShutdownTimeoutError when shutdown times out."""
        config = test_config.modules
        config.shutdown_timeout = 0.01
        manager = ModuleManager(config)

        async def init_fn(_instance):
            pass

        async def very_slow_shutdown(_instance):
            await asyncio.sleep(1.0)

        manager.register("slow_module", "slow", init_fn, very_slow_shutdown)
        await manager.initialize_all()

        with pytest.raises(ModuleShutdownTimeoutError, match="Shutdown timeout for slow_module"):
            await manager.shutdown("slow_module")

    @pytest.mark.asyncio
    async def test_shutdown_module_base_exception(self, test_config):
        """Test BaseException during shutdown is handled."""
        manager = ModuleManager(test_config.modules)

        async def init_fn(_instance):
            pass

        async def shutdown_fail_base(_instance):
            raise KeyboardInterrupt()

        manager.register("fail_module", "fail", init_fn, shutdown_fail_base)
        await manager.initialize_all()

        with pytest.raises(KeyboardInterrupt):
            await manager.shutdown("fail_module")

        info = manager._registry.get("fail_module")
        assert info.state == ModuleState.ERROR

    @pytest.mark.asyncio
    async def test_shutdown_all_with_errors(self, test_config):
        """Test shutdown_all raises ModuleShutdownErrorsError when errors occur."""
        manager = ModuleManager(test_config.modules)

        async def init_fn(_instance):
            pass

        async def shutdown_fail(_instance):
            raise RuntimeError("Shutdown failed")

        manager.register("mod1", "1", init_fn, shutdown_fail)
        manager.register("mod2", "2", init_fn, shutdown_fail)
        await manager.initialize_all()

        with pytest.raises(ModuleShutdownErrorsError) as exc_info:
            await manager.shutdown_all()

        assert len(exc_info.value.errors) == 2
        assert all("mod1" in e or "mod2" in e for e in exc_info.value.errors)

    @pytest.mark.asyncio
    async def test_shutdown_module_already_shutdown(self, test_config):
        """Test shutdown returns early for already shutdown module."""
        manager = ModuleManager(test_config.modules)

        async def init_fn(_instance):
            pass

        async def shutdown_fn(_instance):
            pass

        manager.register("mod1", "1", init_fn, shutdown_fn)
        await manager.initialize_all()
        await manager.shutdown("mod1")

        await manager.shutdown("mod1")

        await manager.shutdown_all()