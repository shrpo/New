"""SHRP Core - Test Configuration."""

import asyncio
import shutil
import tempfile
from pathlib import Path

import pytest

from shrp.core.config import Config, MemoryConfig, ModulesConfig, TasksConfig
from shrp.text.config import TextConfig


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
        text=TextConfig(storage_path=str(temp_dir / "text_datasets")),
    )


@pytest.fixture
def task_config():
    """Create a default TasksConfig for contract tests."""

    return TasksConfig(
        max_workers=1,
        queue_size=10,
        default_task_timeout=5.0,
        result_ttl=3600.0,
        max_results=10000,
    )


@pytest.fixture
def task_config_factory():
    """Factory for creating custom TasksConfig."""

    def _create(**kwargs):
        defaults = {
            "max_workers": 1,
            "queue_size": 10,
            "default_task_timeout": 5.0,
            "result_ttl": 3600.0,
            "max_results": 10000,
        }
        defaults.update(kwargs)
        return TasksConfig(**defaults)

    return _create
