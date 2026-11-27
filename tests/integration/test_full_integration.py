"""SHRP Core - Integration Tests."""

import asyncio
import pytest

from shrp.core import CoreEngine, Config


class TestFullIntegration:
    """Test full engine integration."""
    
    @pytest.mark.asyncio
    async def test_engine_full_lifecycle(self, test_config):
        """Test complete engine lifecycle."""
        async with CoreEngine(test_config) as engine:
            assert engine.is_running
            
            # Check all components initialized
            assert engine.get_component("memory") is not None
            assert engine.get_component("modules") is not None
            assert engine.get_component("tasks") is not None
            assert engine.get_component("events") is not None
            assert engine.get_component("decision") is not None
            assert engine.get_component("pipeline") is not None
            assert engine.get_component("adapters") is not None
            
            # Health check
            health = engine.health_check()
            assert health.healthy
            assert all(health.components.values())
    
    @pytest.mark.asyncio
    async def test_memory_through_engine(self, test_config):
        """Test memory operations through engine."""
        async with CoreEngine(test_config) as engine:
            memory = engine.get_component("memory")
            
            from shrp.memory import MemoryEntry
            entry = MemoryEntry(key="integration_test", value={"data": "test"})
            await memory.store(entry)
            
            retrieved = await memory.get("integration_test")
            assert retrieved is not None
            assert retrieved.value == {"data": "test"}
    
    @pytest.mark.asyncio
    async def test_tasks_through_engine(self, test_config):
        """Test task operations through engine."""
        async with CoreEngine(test_config) as engine:
            tasks = engine.get_component("tasks")
            
            async def sample_task():
                return "task_result"
            
            info = await tasks.submit(sample_task(), task_id="test_task")
            await asyncio.sleep(0.1)
            
            result = tasks.get_result("test_task")
            assert result == "task_result"
    
    @pytest.mark.asyncio
    async def test_decision_through_engine(self, test_config):
        """Test decision system through engine."""
        async with CoreEngine(test_config) as engine:
            decision = engine.get_component("decision")
            
            from shrp.decision import DecisionRequest
            request = DecisionRequest(
                context={"test": True},
                options=["option1", "option2"],
            )
            
            result = await decision.decide(request)
            assert result.decision == "option1"  # Rule-based picks first
            assert result.confidence == 0.5
    
    @pytest.mark.asyncio
    async def test_pipeline_through_engine(self, test_config):
        """Test pipeline through engine."""
        async with CoreEngine(test_config) as engine:
            pipeline = engine.get_component("pipeline")
            
            # Add a simple stage
            async def double_stage(x):
                return x * 2
            
            pipeline.add_stage_fn("double", double_stage)
            
            result = await pipeline.run({"input": 5})
            assert result.success
            assert result.data["output"] == 10
    
    @pytest.mark.asyncio
    async def test_event_bus_through_engine(self, test_config):
        """Test event bus through engine."""
        async with CoreEngine(test_config) as engine:
            events = engine.get_component("events")
            
            received = []
            
            async def handler(event):
                received.append(event.data)
            
            events.subscribe("integration.test", handler)
            await events.publish(type('Event', (), {'event_type': 'integration.test', 'data': 'hello'})())
            await asyncio.sleep(0.01)
            
            assert received == ["hello"]
    
    @pytest.mark.asyncio
    async def test_concurrent_operations(self, test_config):
        """Test concurrent operations work correctly."""
        async with CoreEngine(test_config) as engine:
            tasks = engine.get_component("tasks")
            memory = engine.get_component("memory")
            
            # Submit multiple tasks concurrently
            async def task_with_memory(key, value):
                from shrp.memory import MemoryEntry
                entry = MemoryEntry(key=key, value=value)
                await memory.store(entry)
                return f"stored_{key}"
            
            task_ids = [f"concurrent_{i}" for i in range(10)]
            coros = [task_with_memory(tid, {"index": i}) for i, tid in enumerate(task_ids)]
            
            for coro, tid in zip(coros, task_ids):
                await tasks.submit(coro, task_id=tid)
            
            # Wait for completion
            await asyncio.sleep(0.5)
            
            # All should complete
            for tid in task_ids:
                result = tasks.get_result(tid)
                assert result is not None
                assert tid in result
            
            # Verify all in memory
            for i, tid in enumerate(task_ids):
                entry = await memory.get(tid)
                assert entry is not None
                assert entry.value == {"index": i}


class TestShutdownScenarios:
    """Test various shutdown scenarios."""
    
    @pytest.mark.asyncio
    async def test_graceful_shutdown_with_pending_tasks(self, test_config):
        """Test shutdown waits for pending tasks."""
        engine = CoreEngine(test_config)
        await engine.initialize()
        
        tasks = engine.get_component("tasks")
        
        completed = asyncio.Event()
        
        async def slow_task():
            await asyncio.sleep(0.2)
            completed.set()
            return "done"
        
        await tasks.submit(slow_task(), task_id="slow")
        
        # Shutdown with drain
        result = await engine.shutdown(cancel_queued=False, timeout=5.0)
        
        assert result.success
        assert completed.is_set()
        assert engine.state.name == "STOPPED"
    
    @pytest.mark.asyncio
    async def test_shutdown_cancel_queued(self, test_config):
        """Test shutdown with cancel_queued=True."""
        engine = CoreEngine(test_config)
        await engine.initialize()
        
        tasks = engine.get_component("tasks")
        
        async def slow_task():
            await asyncio.sleep(1.0)
            return "done"
        
        await tasks.submit(slow_task(), task_id="slow")
        
        # Shutdown with cancel
        result = await engine.shutdown(cancel_queued=True, timeout=2.0)
        
        assert result.success
        assert result.cancelled_count >= 0
        assert engine.state.name == "STOPPED"