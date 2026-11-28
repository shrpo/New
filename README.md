# SHRP Core

**AI Infrastructure Kernel** - A modular, extensible foundation for building AI systems.

[![Python](https://img.shields.io/badge/python-3.11+-blue.svg)](https://python.org)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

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
pip install -e ".[dev]"
```

> **Note:** `./scripts/dev-setup.sh` is Bash-only (Linux/macOS/WSL). The cross-platform install command above works on Windows too.

### Requirements

- **Python 3.11+** (from `pyproject.toml` `requires-python`)

### Usage

**Example 1 - Basic Usage:**
```python
import asyncio
from shrp import CoreEngine
from shrp.tasks import Priority

async def main():
    async with CoreEngine() as engine:
        async def my_task():
            return "Hello, SHRP!"
        
        task_info = await engine.get_component("tasks").submit(
            my_task(), 
            task_id="greeting",
            priority=Priority.HIGH
        )
        
        # Wait for task to complete by polling status
        for _ in range(50):
            task = engine.get_component("tasks").get_task("greeting")
            if task and task.status.value == "completed":
                break
            await asyncio.sleep(0.05)
        else:
            raise TimeoutError("Task did not complete in time")
        
        result = engine.get_component("tasks").get_result("greeting")
        print(result)  # "Hello, SHRP!"

asyncio.run(main())
```

**Example 2 - Using Memory:**
```python
import asyncio
from shrp import CoreEngine
from shrp.memory import MemoryEntry

async def main():
    async with CoreEngine() as engine:
        memory = engine.get_component("memory")
        
        entry = MemoryEntry(key="user:1", value={"name": "Alice"}, tags=["user"])
        await memory.store(entry)
        
        retrieved = await memory.get("user:1")
        print(retrieved.value)  # {"name": "Alice"}

asyncio.run(main())
```

## Project Layout

```
src/shrp/
├── adapters/        # External integrations
├── api/             # FastAPI HTTP interface
├── core/            # Engine, config, exceptions
├── decision/        # Pluggable decision backends
├── events/          # Async event bus
├── memory/          # SQLite + connection pool
├── modules/         # Lifecycle + dependencies + rollback
├── pipeline/        # Multi-stage processing
└── tasks/           # Priority queue + workers + drain shutdown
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

## Status / Limitations

SHRP Core is an **infrastructure layer** — it does not include any ML model yet.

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

## Verification Suite

Run the full verification suite (9 gates) with:

```bash
./scripts/verify.sh
```

Gates: **mypy, ruff check, ruff format, unit tests, integration tests, contract tests, coverage ≥90%, docs existence, test count**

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

# Full verification (9 gates)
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

Installed automatically by `pip install -e ".[dev]"`. Runs on every commit.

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