"""SHRP Core - Module Manager Tests."""

import asyncio
import pytest

from shrp.modules import ModuleManager, ModuleState
from shrp.core.config import ModulesConfig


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
            async def init_fn(instance):
                init_order.append(name)
            return init_fn
        
        async def shutdown_fn(instance):
            pass
        
        manager.register("module_a", "a", await make_init("a"), shutdown_fn)
        manager.register("module_b", "b", await make_init("b"), shutdown_fn, dependencies=["module_a"])
        manager.register("module_c", "c", await make_init("c"), shutdown_fn, dependencies=["module_b"])
        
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
        
        async def init_ok(instance):
            init_called.append("ok")
        
        async def init_fail(instance):
            init_called.append("fail")
            raise RuntimeError("Init failed")
        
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
        
        async def slow_init(instance):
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