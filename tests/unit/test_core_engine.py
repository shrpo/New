"""SHRP Core - Core Engine Tests."""

import asyncio
import contextlib
import types
from unittest.mock import AsyncMock, MagicMock

import pytest

from shrp.core.engine import CoreEngine, EngineState, ShutdownResult
from shrp.core.exceptions import InitializationError, InitializationFailedError
from shrp.memory.manager import MemoryManager
from shrp.modules.manager import ModuleManager
from shrp.tasks.manager import TaskManager
from shrp.tasks.models import ShutdownResult as TaskShutdownResult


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


class TestEngineProperties:
    """Test engine property accessors."""

    def test_config_property(self, test_config):
        engine = CoreEngine(test_config)
        assert engine.config is test_config

    def test_is_running_property(self, test_config):
        engine = CoreEngine(test_config)
        assert engine.is_running is False
        engine._state = EngineState.RUNNING
        assert engine.is_running is True


class TestInitializeGuards:
    """Test initialize guard branches."""

    @pytest.mark.asyncio
    async def test_initialize_while_initializing_raises(self, test_config):
        engine = CoreEngine(test_config)
        engine._state = EngineState.INITIALIZING
        with pytest.raises(InitializationError):
            await engine.initialize()

    @pytest.mark.asyncio
    async def test_initialize_after_shutdown_failed_raises(self, test_config):
        engine = CoreEngine(test_config)
        engine._state = EngineState.SHUTDOWN_FAILED
        with pytest.raises(InitializationError):
            await engine.initialize()

    @pytest.mark.asyncio
    async def test_start_initializes_when_not_initialized(self, test_config):
        engine = CoreEngine(test_config)
        await engine.start()
        assert engine.state == EngineState.RUNNING
        await engine.shutdown()


class TestInitializeRollback:
    """Test rollback of partially initialized components."""

    @pytest.mark.asyncio
    async def test_initialize_failure_rolls_back(self, test_config, monkeypatch):

        async def boom(_self):
            raise RuntimeError("boom")  # noqa: TRY003

        monkeypatch.setattr(MemoryManager, "initialize", boom)

        engine = CoreEngine(test_config)
        fake = MagicMock(spec=["shutdown"])
        fake.shutdown = AsyncMock()
        engine._components["fake"] = fake

        with pytest.raises(InitializationError):
            await engine.initialize()

        assert engine.state == EngineState.ERROR
        fake.shutdown.assert_awaited_once()
        assert engine._components == {}

    @pytest.mark.asyncio
    async def test_rollback_handles_shutdown_all_and_errors(self, test_config, monkeypatch):

        async def boom(_self):
            raise RuntimeError("boom")  # noqa: TRY003

        monkeypatch.setattr(MemoryManager, "initialize", boom)

        engine = CoreEngine(test_config)
        bad = MagicMock(spec=["shutdown"])
        bad.shutdown = AsyncMock(side_effect=RuntimeError("fail"))
        closer = types.SimpleNamespace(shutdown_all=AsyncMock())
        engine._components["bad"] = bad
        engine._components["closer"] = closer

        with pytest.raises(InitializationError):
            await engine.initialize()

        bad.shutdown.assert_awaited_once()
        closer.shutdown_all.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_rollback_uses_close_when_no_shutdown(self, test_config, monkeypatch):
        async def boom(_self):
            raise RuntimeError("boom")  # noqa: TRY003

        monkeypatch.setattr(MemoryManager, "initialize", boom)

        engine = CoreEngine(test_config)
        closer = types.SimpleNamespace(close=AsyncMock())
        engine._components["closer"] = closer

        with pytest.raises(InitializationError):
            await engine.initialize()

        closer.close.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_rollback_shuts_down_module_manager(self, test_config, monkeypatch):
        """ModuleManager.shutdown_all() is called during rollback when init fails after modules."""
        calls = []
        original = ModuleManager.shutdown_all

        async def spy(self_):
            calls.append("shutdown_all")
            await original(self_)

        async def boom(_self):
            raise RuntimeError("boom")  # noqa: TRY003

        monkeypatch.setattr(ModuleManager, "shutdown_all", spy)
        monkeypatch.setattr(TaskManager, "start", boom)  # fails AFTER modules init

        engine = CoreEngine(test_config)
        with pytest.raises(InitializationFailedError):
            await engine.initialize()
        assert calls == ["shutdown_all"]


CANCELLED_COUNT = 5


class TestShutdownBranches:
    def test_shutdown_result_single_definition(self):
        """ShutdownResult has single canonical definition with both field names accessible."""

        assert TaskShutdownResult is ShutdownResult
        r = TaskShutdownResult(
            success=True, timed_out=False, cancelled_count=CANCELLED_COUNT, errors=[]
        )
        assert r.cancelled_count == CANCELLED_COUNT
        assert r.cancelled_tasks == CANCELLED_COUNT  # backward compat property

    """Test shutdown edge cases and error handling."""

    @pytest.mark.asyncio
    async def test_shutdown_waits_for_in_progress(self, test_config):
        engine = CoreEngine(test_config)

        async def other():
            return ShutdownResult(success=True, timed_out=False, cancelled_count=0)

        engine._shutdown_task = asyncio.create_task(other())
        result = await engine.shutdown()
        assert result.success

    @pytest.mark.asyncio
    async def test_shutdown_timeout_falls_through(self, test_config):
        """When shutdown is in progress, caller timeout does not
        cancel it; waits for actual result."""
        engine = CoreEngine(test_config)
        engine._state = EngineState.RUNNING
        engine._initialized = True

        shutdown_started = asyncio.Event()
        shutdown_complete = asyncio.Event()

        async def slow_shutdown(**_):
            shutdown_started.set()
            await asyncio.sleep(0.2)
            shutdown_complete.set()
            return ShutdownResult(success=True, timed_out=False, cancelled_count=0, errors=[])

        engine._components["tasks"] = MagicMock(stop_accepting=MagicMock())
        engine._components["tasks"].shutdown = slow_shutdown
        engine._components["memory"] = MagicMock(shutdown=AsyncMock())

        # Start shutdown
        task = asyncio.create_task(engine.shutdown(timeout=5.0))

        # Wait for shutdown to actually start
        await asyncio.wait_for(shutdown_started.wait(), 2.0)

        # Call shutdown again with short timeout - should wait for actual shutdown
        result = await engine.shutdown(timeout=0.01)

        # Should get the actual result (not fall through)
        assert result.success is True

        # Wait for actual shutdown to complete
        await asyncio.wait_for(shutdown_complete.wait(), 2.0)
        await asyncio.wait_for(engine._shutdown_complete.wait(), 2.0)

        # Engine should be stopped
        assert engine.state == EngineState.STOPPED

        with contextlib.suppress(asyncio.CancelledError):
            await task

    @pytest.mark.asyncio
    async def test_shutdown_when_stopped(self, test_config):
        engine = CoreEngine(test_config)
        engine._state = EngineState.STOPPED
        result = await engine.shutdown()
        assert result.success
        assert result.cancelled_tasks == 0

    @pytest.mark.asyncio
    async def test_shutdown_task_manager_timeout(self, test_config):
        engine = CoreEngine(test_config)
        engine._state = EngineState.RUNNING
        engine._initialized = True

        tasks = MagicMock()
        tasks.stop_accepting = MagicMock()

        async def slow_shutdown(**_):
            await asyncio.sleep(10)

        tasks.shutdown = slow_shutdown
        engine._components["tasks"] = tasks

        result = await engine.shutdown(timeout=0.05)
        assert result.timed_out is True
        assert result.success is False
        assert engine.state == EngineState.SHUTDOWN_FAILED
        assert any("timed out" in e for e in result.errors)

    @pytest.mark.asyncio
    async def test_shutdown_task_manager_error(self, test_config):
        engine = CoreEngine(test_config)
        engine._state = EngineState.RUNNING
        engine._initialized = True

        tasks = MagicMock()
        tasks.stop_accepting = MagicMock()

        async def err_shutdown(**_):
            raise RuntimeError("task fail")  # noqa: TRY003

        tasks.shutdown = err_shutdown
        engine._components["tasks"] = tasks

        result = await engine.shutdown(timeout=5.0)
        assert result.success is False
        assert any("Task manager shutdown error" in e for e in result.errors)
        assert engine.state == EngineState.SHUTDOWN_FAILED

    @pytest.mark.asyncio
    async def test_shutdown_component_error(self, test_config):
        engine = CoreEngine(test_config)
        engine._state = EngineState.RUNNING
        engine._initialized = True

        events = MagicMock(spec=["shutdown"])

        async def bad():
            raise RuntimeError("events fail")  # noqa: TRY003

        events.shutdown = bad
        engine._components["events"] = events

        result = await engine.shutdown(timeout=5.0)
        assert result.success is False
        assert any("events shutdown error" in e for e in result.errors)

    @pytest.mark.asyncio
    async def test_shutdown_memory_timeout(self, test_config):
        engine = CoreEngine(test_config)
        engine._state = EngineState.RUNNING
        engine._initialized = True

        memory = MagicMock(spec=["shutdown"])

        async def slow():
            await asyncio.sleep(10)

        memory.shutdown = slow
        engine._components["memory"] = memory

        result = await engine.shutdown(timeout=0.05)
        assert result.timed_out is True
        assert any("Memory shutdown timed out" in e for e in result.errors)

    @pytest.mark.asyncio
    async def test_shutdown_memory_error(self, test_config):
        engine = CoreEngine(test_config)
        engine._state = EngineState.RUNNING
        engine._initialized = True

        memory = MagicMock(spec=["shutdown"])

        async def bad():
            raise RuntimeError("mem fail")  # noqa: TRY003

        memory.shutdown = bad
        engine._components["memory"] = memory

        result = await engine.shutdown(timeout=5.0)
        assert result.success is False
        assert any("Memory shutdown error" in e for e in result.errors)

    @pytest.mark.asyncio
    async def test_shutdown_outer_exception(self, test_config):
        engine = CoreEngine(test_config)
        engine._state = EngineState.RUNNING
        engine._initialized = True

        tasks = MagicMock()
        tasks.stop_accepting = MagicMock(side_effect=RuntimeError("stop fail"))
        engine._components["tasks"] = tasks

        result = await engine.shutdown()
        assert result.success is False
        assert engine.state == EngineState.SHUTDOWN_FAILED
        assert any("Shutdown failed" in e for e in result.errors)

    @pytest.mark.asyncio
    async def test_safe_shutdown_close_branch(self, test_config):
        engine = CoreEngine(test_config)
        comp = MagicMock(spec=["close"])
        comp.close = AsyncMock()
        await engine._safe_shutdown(comp)
        comp.close.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_shutdown_order_is_sequential(self, test_config):
        """Components shut down in component_order; each completes before next starts."""
        engine = CoreEngine(test_config)
        engine._state = EngineState.RUNNING
        engine._initialized = True

        order_called = []

        for name in ["adapters", "pipeline", "events", "modules"]:
            mock = types.SimpleNamespace()
            if name == "modules":

                async def shutdown_all(order=order_called, n=name):
                    order.append(f"start:{n}")
                    await asyncio.sleep(0.01)
                    order.append(f"end:{n}")

                mock.shutdown_all = shutdown_all
            else:

                async def shutdown(order=order_called, n=name):
                    order.append(f"start:{n}")
                    await asyncio.sleep(0.01)
                    order.append(f"end:{n}")

                mock.shutdown = shutdown
            engine._components[name] = mock

        await engine.shutdown(timeout=5.0)

        # Verify sequential: each end before next start
        names = ["adapters", "pipeline", "events", "modules"]
        start_indices = {
            name: order_called.index(f"start:{name}")
            for name in names
            if f"start:{name}" in order_called
        }
        end_indices = {
            name: order_called.index(f"end:{name}")
            for name in names
            if f"end:{name}" in order_called
        }
        assert end_indices["adapters"] < start_indices["pipeline"]
        assert end_indices["pipeline"] < start_indices["events"]
        assert end_indices["events"] < start_indices["modules"]

    @pytest.mark.asyncio
    async def test_shutdown_error_attribution_misalignment(self, test_config):
        """Error maps to correct component even when a prior component lacks shutdown method."""
        engine = CoreEngine(test_config)
        engine._state = EngineState.RUNNING
        engine._initialized = True

        # decision has NO shutdown method (tests misalignment)
        engine._components["decision"] = types.SimpleNamespace()

        for name in ["adapters", "pipeline", "events", "modules"]:
            mock = types.SimpleNamespace()
            if name == "modules":

                async def shutdown_all():
                    await asyncio.sleep(0.01)

                mock.shutdown_all = shutdown_all
            else:

                async def shutdown():
                    await asyncio.sleep(0.01)

                mock.shutdown = shutdown
            engine._components[name] = mock

        # Make EVENTS fail (AFTER the component lacking shutdown)
        err_msg = "events fail"

        async def bad_shutdown():
            raise RuntimeError(err_msg)

        engine._components["events"].shutdown = bad_shutdown

        result = await engine.shutdown(timeout=5.0)

        # Verify error mapped to events (not misaligned to decision)
        assert any("events shutdown error" in e for e in result.errors)
        # decision has no shutdown, should not cause error
        assert not any("decision shutdown error" in e for e in result.errors)

    @pytest.mark.asyncio
    async def test_concurrent_shutdown_callers_get_same_result(self, test_config):
        """Multiple concurrent shutdown() calls return the same ShutdownResult."""
        engine = CoreEngine(test_config)
        engine._state = EngineState.RUNNING
        engine._initialized = True

        async def slow_shutdown(**_):
            await asyncio.sleep(0.05)  # overlap the 3 calls
            return ShutdownResult(success=True, timed_out=False, cancelled_count=0, errors=[])

        engine._components["tasks"] = MagicMock(stop_accepting=MagicMock())
        engine._components["tasks"].shutdown = slow_shutdown
        engine._components["memory"] = MagicMock(shutdown=AsyncMock())

        # Call shutdown 3 times concurrently
        results = await asyncio.gather(
            engine.shutdown(timeout=5.0),
            engine.shutdown(timeout=5.0),
            engine.shutdown(timeout=5.0),
        )

        # All three should be the SAME object (same result instance)
        assert results[0] is results[1] is results[2]
        assert results[0].success is True

    @pytest.mark.asyncio
    async def test_caller_cancellation_does_not_cancel_shutdown(self, test_config):
        """Caller timeout/cancellation does not cancel the ongoing shutdown task."""
        engine = CoreEngine(test_config)
        engine._state = EngineState.RUNNING
        engine._initialized = True

        shutdown_started = asyncio.Event()
        shutdown_complete = asyncio.Event()

        async def slow_shutdown(**_):
            shutdown_started.set()
            await asyncio.sleep(0.3)
            shutdown_complete.set()
            return ShutdownResult(success=True, timed_out=False, cancelled_count=0, errors=[])

        engine._components["tasks"] = MagicMock(stop_accepting=MagicMock())
        engine._components["tasks"].shutdown = slow_shutdown
        engine._components["memory"] = MagicMock(shutdown=AsyncMock())

        # Call shutdown
        task = asyncio.create_task(engine.shutdown(timeout=5.0))

        # Wait for shutdown to actually start
        await asyncio.wait_for(shutdown_started.wait(), 2.0)

        # Cancel the caller task (simulating wait_for timeout)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

        # Wait for actual shutdown to complete
        await asyncio.wait_for(shutdown_complete.wait(), 2.0)

        # Wait for engine to finalize state
        await asyncio.wait_for(engine._shutdown_complete.wait(), 2.0)

        # Engine should be stopped
        assert engine.state == EngineState.STOPPED


class TestReinitializeBranches:
    """Test reinitialize edge cases."""

    @pytest.mark.asyncio
    async def test_reinitialize_after_failed_shutdown(self, test_config):
        engine = CoreEngine(test_config)
        engine._state = EngineState.SHUTDOWN_FAILED
        with pytest.raises(InitializationError):
            await engine.reinitialize()

    @pytest.mark.asyncio
    async def test_reinitialize_while_shutting_down(self, test_config):
        engine = CoreEngine(test_config)
        engine._state = EngineState.SHUTTING_DOWN
        with pytest.raises(InitializationError):
            await engine.reinitialize()

    @pytest.mark.asyncio
    async def test_reinitialize_when_running(self, test_config):
        engine = CoreEngine(test_config)
        engine._state = EngineState.RUNNING
        await engine.reinitialize()
        assert engine.state == EngineState.RUNNING

    @pytest.mark.asyncio
    async def test_reinitialize_waits_for_shutdown(self, test_config):
        engine = CoreEngine(test_config)
        engine._state = EngineState.STOPPED
        engine._shutdown_complete.clear()

        async def finish():
            await asyncio.sleep(0.05)
            engine._shutdown_complete.set()

        engine._shutdown_task = asyncio.create_task(finish())
        await engine.reinitialize()
        assert engine.state == EngineState.RUNNING
        await engine.shutdown()

    @pytest.mark.asyncio
    async def test_reinitialize_detects_failed_after_wait(self, test_config):
        engine = CoreEngine(test_config)
        engine._state = EngineState.STOPPED
        engine._shutdown_complete.clear()

        async def fail():
            await asyncio.sleep(0.05)
            engine._state = EngineState.SHUTDOWN_FAILED
            engine._shutdown_complete.set()

        engine._shutdown_task = asyncio.create_task(fail())
        with pytest.raises(InitializationError):
            await engine.reinitialize()


class TestHealthCheckComponents:
    """Test health_check component result handling."""

    def test_health_check_component_variants(self, test_config):
        engine = CoreEngine(test_config)
        engine._state = EngineState.RUNNING

        dict_comp = MagicMock()
        dict_comp.health_check.return_value = {"a": True, "b": True}

        bool_comp = MagicMock()
        bool_comp.health_check.return_value = True

        ih_comp = MagicMock(spec=["is_healthy"])
        ih_comp.is_healthy.return_value = False

        plain = MagicMock(spec=[])

        raise_comp = MagicMock()
        raise_comp.health_check.side_effect = RuntimeError("bad")

        engine._components = {
            "dict": dict_comp,
            "bool": bool_comp,
            "ih": ih_comp,
            "plain": plain,
            "raise": raise_comp,
        }

        health = engine.health_check()
        assert health.components["dict"] is True
        assert health.components["bool"] is True
        assert health.components["ih"] is False
        assert health.components["plain"] is True
        assert health.components["raise"] is False
        assert "raise" in health.details
        assert health.healthy is False
