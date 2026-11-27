# SHRP Core Architecture

## Overview

SHRP Core is a modular AI infrastructure kernel providing:
- **Memory Management**: Persistent storage with SQLite
- **Task Execution**: Priority-based async task queue with worker pool
- **Module Lifecycle**: Dependency-aware initialization/shutdown with rollback
- **Event System**: Async event bus for component communication
- **Decision Interface**: Pluggable decision-making backends
- **Inference Pipeline**: Multi-stage data processing
- **Adapter System**: External model/tool integration
- **API Layer**: FastAPI-based HTTP interface

## Component Diagram

```
┌─────────────────────────────────────────────────────────────┐
│                      CoreEngine                              │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌────────────────┐  │
│  │ Memory   │ │ Modules  │ │ Tasks    │ │ Events         │  │
│  │ Manager  │ │ Manager  │ │ Manager  │ │ Bus            │  │
│  └──────────┘ └──────────┘ └──────────┘ └────────────────┘  │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌────────────────┐  │
│  │ Decision │ │ Pipeline │ │ Adapters │ │ API Server     │  │
│  │ System   │ │ Engine   │ │ Registry │ │ (FastAPI)      │  │
│  └──────────┘ └──────────┘ └──────────┘ └────────────────┘  │
└─────────────────────────────────────────────────────────────┘
```

## CoreEngine Lifecycle

```
UNINITIALIZED → INITIALIZING → RUNNING → SHUTTING_DOWN → STOPPED
                    ↓              ↓           ↓
               ROLLED_BACK    ERROR      SHUTDOWN_FAILED
```

### States

- **UNINITIALIZED**: Initial state, no components created
- **INITIALIZING**: Components being initialized in order
- **RUNNING**: All components operational
- **SHUTTING_DOWN**: Graceful shutdown in progress
- **STOPPED**: Clean shutdown complete
- **ERROR**: Initialization failed, rollback performed
- **SHUTDOWN_FAILED**: Shutdown incomplete, manual intervention needed

## Memory Manager

- **Backend**: SQLite with connection pooling
- **Concurrency**: Per-connection locks + `BEGIN IMMEDIATE` transactions
- **Serialization**: SafeJSONEncoder handles datetime, UUID, tuples, sets, bytes
- **No import-time side effects**: DB initialized on first use

## Module Manager

- **Initialization Lock**: Prevents concurrent `initialize_all()` calls
- **Dependency Order**: Topological sort of module dependencies
- **Guaranteed Rollback**: Catches `BaseException` (including `CancelledError`, `KeyboardInterrupt`)
- **Partial Cleanup**: `try/finally` ensures cleanup even on failure

## Task Manager

### Priority Queue with Wrapped-Task Accounting

```
Queue Capacity = queued_tasks + wrapped_tasks
```

- Tracks tasks popped from queue but waiting for worker semaphore
- Prevents priority inversion (high-priority tasks don't wait behind wrapped low-priority)
- Queue size limit includes both queued AND wrapped tasks

### Worker Readiness Handshake

```
TaskManager.submit()
    → Queue.push()
    → WorkerPool.start() (waits for ready_event)
    → Worker._run() sets ready_event
    → Submit returns
```

### Drain Shutdown

```
shutdown(cancel_queued=False)
    1. Stop accepting new tasks
    2. Wait for queue to drain (queued + wrapped)
    3. Wait for workers to finish current tasks
    4. Only THEN signal completion
```

Eliminates the 50/50 hanging task reproduction from v0.4.5.

### Ghost Task Prevention

```
Submit Flow:
1. Validate priority, timeout
2. Reserve task_id atomically (with lock)
3. Create TaskInfo in registry (PENDING)
4. Push to queue
5. On ANY error: full rollback (remove from registry)
```

### Result Retention

- TTL-based cleanup on WRITE (not lazy on submit)
- LRU eviction when at capacity
- Guarantees result availability for configured TTL

### Timeout Handling

- `asyncio.TimeoutError` (execution timeout) → `TaskStatus.TIMEOUT`
- Task-raised `TimeoutError` → `TaskStatus.FAILED` with original error
- `BaseException` caught to prevent RUNNING state leak

## Event Bus

- Async publish/subscribe
- **No error swallowing**: Handler errors logged AND re-raised
- Request context management

## Design Principles

1. **Explicit over Implicit**: No magic, clear initialization/shutdown
2. **Fail Fast**: Validate early, rollback completely
3. **Observable**: Health checks, stats, structured logging
4. **Testable**: Contract tests verify behavior, not implementation
5. **Recoverable**: Transactional shutdown, re-initialization guard

## Configuration

All configuration via `Config` class with environment variable overrides:

```bash
SHRP_ENGINE_SHUTDOWN_TIMEOUT=60
SHRP_MEMORY_DATABASE_PATH=/data/memory.db
SHRP_TASKS_MAX_WORKERS=8
SHRP_TASKS_QUEUE_SIZE=500
SHRP_API_HOST=0.0.0.0
SHRP_API_PORT=8080
```

## Testing Strategy

- **Unit Tests**: Single component, mocked dependencies
- **Integration Tests**: Multi-component, real dependencies
- **Contract Tests**: Behavioral contracts (priority, shutdown, etc.)
- **Independent Verification**: `scripts/verify.sh` is source of truth