"""SHRP Core - Memory Manager Tests."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from shrp.memory import MemoryEntry, MemoryManager, MemoryQuery

COUNT_FIVE = 5
COUNT_THREE = 3


class TestMemoryManager:
    """Test MemoryManager operations."""

    @pytest.mark.asyncio
    async def test_initialize(self, test_config):
        """Test memory manager initialization."""
        memory = MemoryManager(test_config.memory)

        await memory.initialize()
        assert memory.health_check()

        await memory.shutdown()
        assert not memory.health_check()

    @pytest.mark.asyncio
    async def test_store_and_get(self, test_config):
        """Test storing and retrieving memory."""
        memory = MemoryManager(test_config.memory)
        await memory.initialize()

        entry = MemoryEntry(key="test_key", value={"data": "test_value"}, tags=["tag1"])
        await memory.store(entry)

        retrieved = await memory.get("test_key")
        assert retrieved is not None
        assert retrieved.key == "test_key"
        assert retrieved.value == {"data": "test_value"}
        assert retrieved.tags == ["tag1"]

        await memory.shutdown()

    @pytest.mark.asyncio
    async def test_query(self, test_config):
        """Test memory query."""
        memory = MemoryManager(test_config.memory)
        await memory.initialize()

        # Store multiple entries
        for i in range(COUNT_FIVE):
            entry = MemoryEntry(key=f"key_{i}", value={"index": i}, tags=["common", f"tag_{i}"])
            await memory.store(entry)

        # Query by key
        results = await memory.query(MemoryQuery(key="key_2", limit=10))
        assert len(results) == 1
        assert results[0].key == "key_2"

        # Query by tag
        results = await memory.query(MemoryQuery(tags=["common"], limit=10))
        assert len(results) == COUNT_FIVE

        # Query with limit
        results = await memory.query(MemoryQuery(tags=["common"], limit=COUNT_THREE))
        assert len(results) == COUNT_THREE

        await memory.shutdown()

    @pytest.mark.asyncio
    async def test_delete(self, test_config):
        """Test memory deletion."""
        memory = MemoryManager(test_config.memory)
        await memory.initialize()

        entry = MemoryEntry(key="to_delete", value="data")
        await memory.store(entry)

        assert await memory.get("to_delete") is not None

        deleted = await memory.delete("to_delete")
        assert deleted is True

        assert await memory.get("to_delete") is None

        # Delete non-existent
        deleted = await memory.delete("nonexistent")
        assert deleted is False

        await memory.shutdown()

    @pytest.mark.asyncio
    async def test_clear(self, test_config):
        """Test clearing all memories."""
        memory = MemoryManager(test_config.memory)
        await memory.initialize()

        for i in range(COUNT_THREE):
            entry = MemoryEntry(key=f"key_{i}", value=i)
            await memory.store(entry)

        assert await memory.count() == COUNT_THREE

        cleared = await memory.clear()
        assert cleared == COUNT_THREE
        assert await memory.count() == 0

        await memory.shutdown()

    @pytest.mark.asyncio
    async def test_safe_serialization(self, test_config):
        """Test safe JSON serialization handles special types."""
        memory = MemoryManager(test_config.memory)
        await memory.initialize()

        # Test various types that SafeJSONEncoder handles
        entry = MemoryEntry(
            key="special_types",
            value={
                "datetime": datetime(2024, 1, 1, 12, 0, 0, tzinfo=UTC),
                "uuid": uuid4(),
                "tuple": (1, 2, 3),
                "set": {4, 5, 6},
                "bytes": b"test",
            },
            tags=["serialization_test"],
        )

        await memory.store(entry)
        retrieved = await memory.get("special_types")

        # Values should be serializable
        assert isinstance(retrieved.value["datetime"], str)
        assert isinstance(retrieved.value["uuid"], str)
        assert isinstance(retrieved.value["tuple"], list)
        assert isinstance(retrieved.value["set"], list)
        assert isinstance(retrieved.value["bytes"], str)

        await memory.shutdown()
