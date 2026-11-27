"""SHRP Core - Test Configuration."""

import asyncio
import pytest
import tempfile
import shutil
from pathlib import Path


@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for session."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def temp_dir():
    """Create temporary directory for tests."""
    tmp = Path(tempfile.mkdtemp())
    yield tmp
    shutil.rmtree(tmp, ignore_errors=True)


@pytest.fixture
def test_config(temp_dir):
    """Create test configuration."""
    from shrp.core.config import Config, MemoryConfig, TasksConfig, ModulesConfig
    
    return Config(
        memory=MemoryConfig(
            database_path=str(temp_dir / "test_memory.db"),
            connection_pool_size=2,
        ),
        tasks=TasksConfig(
            max_workers=2,
            queue_size=10,
            default_task_timeout=5.0,
        ),
        modules=ModulesConfig(
            init_timeout=5.0,
            shutdown_timeout=2.0,
        ),
    )