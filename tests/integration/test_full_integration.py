"""SHRP Core - Integration Tests."""

import asyncio
import contextlib
from pathlib import Path

import pytest

from shrp.core import CoreEngine
from shrp.decision import DecisionRequest
from shrp.memory import MemoryEntry

CONFIDENCE_HALF = 0.5
OUTPUT_DOUBLE = 10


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
            assert engine.get_component("text") is not None

            # Health check
            health = engine.health_check()
            assert health.healthy
            assert all(health.components.values())

    @pytest.mark.asyncio
    async def test_shutdown_completes_while_training_runs(self, test_config):
        """Test engine shutdown completes promptly while training runs."""
        pytest.importorskip("torch")

        from uuid import uuid4  # noqa: PLC0415

        from shrp.text.coroutines import train_text  # noqa: PLC0415

        async with CoreEngine(test_config) as engine:
            text_manager = engine.get_component("text")
            assert text_manager is not None

            dataset_id = uuid4()
            task_id = str(uuid4())

            class FakeDatasetStore:
                def get(self, _entry_id: str) -> str:
                    return "hello world hello world hello world"

            class FakeTrainConfig:
                block_size = 8
                embedding_dim = 4
                num_layers = 1
                num_heads = 2

            training_task = asyncio.create_task(
                train_text(
                    dataset_id=dataset_id,
                    train_config=FakeTrainConfig(),
                    task_manager=None,
                    task_id=task_id,
                    text_manager=text_manager,
                    dataset_store=FakeDatasetStore(),
                    checkpoint_dir=Path(test_config.text.storage_path) / "checkpoints",
                )
            )

            # Give training a moment to start
            await asyncio.sleep(0.1)

            # Shutdown while training is running
            result = await asyncio.wait_for(engine.shutdown(), timeout=5.0)
            assert result.success

            # Text manager should have been shut down (active_training cleared)
            assert text_manager._active_training is None

            # Training task may be cancelled due to event loop shutdown; that's expected
            with contextlib.suppress(asyncio.CancelledError, TimeoutError):
                await asyncio.wait_for(training_task, timeout=2.0)

    @pytest.mark.asyncio
    async def test_memory_through_engine(self, test_config):
        """Test memory operations through engine."""
        async with CoreEngine(test_config) as engine:
            memory = engine.get_component("memory")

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

            await tasks.submit(sample_task(), task_id="test_task")
            await asyncio.sleep(0.1)

            result = tasks.get_result("test_task")
            assert result == "task_result"

    @pytest.mark.asyncio
    async def test_decision_through_engine(self, test_config):
        """Test decision system through engine."""
        async with CoreEngine(test_config) as engine:
            decision = engine.get_component("decision")

            request = DecisionRequest(
                context={"test": True},
                options=["option1", "option2"],
            )

            result = await decision.decide(request)
            assert result.decision == "option1"  # Rule-based picks first
            assert result.confidence == CONFIDENCE_HALF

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
            assert result.data["output"] == OUTPUT_DOUBLE

    @pytest.mark.asyncio
    async def test_event_bus_through_engine(self, test_config):
        """Test event bus through engine."""
        async with CoreEngine(test_config) as engine:
            events = engine.get_component("events")

            received = []

            async def handler(event):
                received.append(event.data)

            events.subscribe("integration.test", handler)
            await events.publish(
                type("Event", (), {"event_type": "integration.test", "data": "hello"})()
            )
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
                entry = MemoryEntry(key=key, value=value)
                await memory.store(entry)
                return f"stored_{key}"

            task_ids = [f"concurrent_{i}" for i in range(10)]
            coros = [task_with_memory(tid, {"index": i}) for i, tid in enumerate(task_ids)]

            for coro, tid in zip(coros, task_ids, strict=False):
                await tasks.submit(coro, task_id=tid)

            # Wait for completion
            await asyncio.sleep(2.0)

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
        assert result.cancelled_tasks >= 0
        assert engine.state.name == "STOPPED"
