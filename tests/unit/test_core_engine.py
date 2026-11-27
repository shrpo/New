"""SHRP Core - Core Engine Tests."""

import asyncio
import pytest

from shrp.core.engine import CoreEngine, EngineState
from shrp.core.config import Config


class TestCoreEngine:
    """Test CoreEngine lifecycle."""
    
    @pytest.mark.asyncio
    async def test_initialize_and_shutdown(self, test_config):
        """Test basic initialize and shutdown."""
        engine = CoreEngine(test_config)
        
        assert engine.state == EngineState.UNINITIALIZED
        
        await engine.initialize()
        assert engine.state == EngineState.RUNNING
        assert engine.is_running
        
        result = await engine.shutdown()
        assert result.success
        assert engine.state == EngineState.STOPPED
    
    @pytest.mark.asyncio
    async def test_double_initialize(self, test_config):
        """Test idempotent initialize."""
        engine = CoreEngine(test_config)
        
        await engine.initialize()
        await engine.initialize()  # Should not raise
        
        assert engine.state == EngineState.RUNNING
        await engine.shutdown()
    
    @pytest.mark.asyncio
    async def test_reinitialize_after_shutdown(self, test_config):
        """Test reinitialize after clean shutdown."""
        engine = CoreEngine(test_config)
        
        await engine.initialize()
        await engine.shutdown()
        
        # Should be able to reinitialize
        await engine.reinitialize()
        assert engine.state == EngineState.RUNNING
        
        await engine.shutdown()
    
    @pytest.mark.asyncio
    async def test_context_manager(self, test_config):
        """Test async context manager."""
        async with CoreEngine(test_config) as engine:
            assert engine.state == EngineState.RUNNING
        assert engine.state == EngineState.STOPPED
    
    @pytest.mark.asyncio
    async def test_health_check(self, test_config):
        """Test health check."""
        engine = CoreEngine(test_config)
        
        health = engine.health_check()
        assert health.healthy is False
        assert health.state == EngineState.UNINITIALIZED
        
        await engine.initialize()
        health = engine.health_check()
        assert health.healthy is True
        assert health.state == EngineState.RUNNING
        
        await engine.shutdown()


class TestEngineStateMachine:
    """Test engine state transitions."""
    
    @pytest.mark.asyncio
    async def test_state_transitions(self, test_config):
        """Test all state transitions."""
        engine = CoreEngine(test_config)
        
        assert engine.state == EngineState.UNINITIALIZED
        
        await engine.initialize()
        assert engine.state == EngineState.RUNNING
        
        await engine.shutdown()
        assert engine.state == EngineState.STOPPED