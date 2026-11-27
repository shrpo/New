# SHRP Core

**AI Infrastructure Kernel** - A modular, extensible foundation for building AI systems.

[![Python](https://img.shields.io/badge/python-3.11+-blue.svg)](https://python.org)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Tests](https://img.shields.io/badge/tests-passing-brightgreen.svg)]()

## Features

- 🧠 **Memory Management** - Persistent SQLite storage with safe serialization
- ⚡ **Task Execution** - Priority-based async queue with worker pool
- 🔧 **Module Lifecycle** - Dependency-aware init/shutdown with guaranteed rollback
- 📡 **Event System** - Async event bus for component communication
- 🤔 **Decision Interface** - Pluggable decision-making backends
- 🔄 **Inference Pipeline** - Multi-stage data processing
- 🔌 **Adapter System** - External model/tool integration
- 🌐 **API Layer** - FastAPI-based HTTP interface

## Quick Start

### Installation

```bash
git clone https://github.com/shrp-ai/shrp-core.git
cd shrp-core
./scripts/dev-setup.sh
```

### Basic Usage

```python
import asyncio
from shrp import CoreEngine, Config

async def main():
    # Create engine with default config
    async with CoreEngine() as engine:
        # Submit a task
        from shrp.tasks import Task, Priority
        
        async def my_task():
            return "Hello, SHRP!"
        
        task_info = await engine.get_component("tasks").submit(
            my_task(), 
            task_id="greeting",
            priority=Priority.HIGH
        )
        
        # Wait for result
        result = await asyncio.wait_for(
            asyncio.sleep(0, result=engine.get_component("tasks").get_result("greeting")),
            timeout=5.0
        )
        print(result)  # "Hello, SHRP!"

asyncio.run(main())
```

### Using Memory

```python
from shrp.memory import MemoryEntry

async with CoreEngine() as engine:
    memory = engine.get_component("memory")
    
    # Store
    entry = MemoryEntry(key="user:1", value={"name": "Alice"}, tags=["user"])
    await memory.store(entry)
    
    # Retrieve
    retrieved = await memory.get("user:1")
    print(retrieved.value)  # {"name": "Alice"}
```

## Architecture

```
CoreEngine
├── MemoryManager      # SQLite + connection pool
├── ModuleManager      # Lifecycle + dependencies + rollback
├── TaskManager        # Priority queue + workers + drain shutdown
├── EventBus           # Async pub/sub
├── DecisionSystem     # Pluggable backends
├── InferencePipeline  # Multi-stage processing
├── AdapterRegistry    # External integrations
└── API Server         # FastAPI HTTP interface
```

## Key Design Principles

1. **Explicit Lifecycle** - Clear initialization/shutdown, no magic
2. **Fail Fast** - Validate early, rollback completely
3. **Observable** - Health checks, stats, structured logging
4. **Testable** - Contract tests verify behavior
5. **Recoverable** - Transactional shutdown, re-init guard

## Configuration

Environment variables (prefix `SHRP_`):

```bash
# Engine
SHRP_ENGINE_SHUTDOWN_TIMEOUT=60

# Memory
SHRP_MEMORY_DATABASE_PATH=/data/memory.db
SHRP_MEMORY_CONNECTION_POOL_SIZE=10

# Tasks
SHRP_TASKS_MAX_WORKERS=8
SHRP_TASKS_QUEUE_SIZE=500
SHRP_TASKS_DEFAULT_TASK_TIMEOUT=30

# API
SHRP_API_HOST=0.0.0.0
SHRP_API_PORT=8080
```

## Testing

```bash
# Run all tests
pytest tests/ -v

# Run specific category
pytest tests/unit -v
pytest tests/integration -v
pytest tests/contract -v

# With coverage
pytest --cov=src/shrp --cov-report=html

# Full verification
./scripts/verify.sh
```

## Contract Tests

Critical behaviors verified:

| Test | Description |
|------|-------------|
| Drain Shutdown | Submit → shutdown → task completes |
| Priority Execution | 5 LOW + 1 HIGH → HIGH executes first |
| Queue Accounting | max=3, 3 wrapped → 4th rejected |
| Ghost Task | Duplicate ID → no registry entry |
| Result Retention | Complete → new submit → old result kept |
| Timeout Handling | asyncio.TimeoutError vs raised TimeoutError |
| Cancellation | CancelledError propagates |
| BaseException | KeyboardInterrupt → FAILED |

## Development

### Creating Snapshots

```bash
./scripts/snapshot.sh stage-A
```

### Code Quality

```bash
# Lint
ruff check src/ tests/

# Format
ruff format src/ tests/

# Type check
mypy src/
```

### Pre-commit Hooks

Installed automatically by `dev-setup.sh`. Runs on every commit.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Execution Engine](docs/EXECUTION_ENGINE.md)
- [Memory Manager](docs/MEMORY_MANAGER.md)
- [Module Manager](docs/MODULE_MANAGER.md)
- [Task Manager](docs/TASK_MANAGER.md)
- [API Reference](docs/API_REFERENCE.md)

## License

MIT License - see [LICENSE](LICENSE) for details.

## Contributing

1. Fork the repository
2. Create feature branch
3. Run `./scripts/verify.sh` before committing
4. Submit PR with description of changes

## Changelog

See [CHANGELOG.md](CHANGELOG.md) for version history.