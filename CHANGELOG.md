# Changelog

All notable changes to SHRP Core are documented here.

## [Unreleased]

### Added
- Text module (Phases 1-7): dataset CRUD, char-level GPT training, text generation, HTML page
- `src/shrp/text/` module with config, manager, dataset, schemas, routes, model, trainer, checkpoint, coroutines, validation
- `/text/` HTML page with Data/Train/Try sections
- Torch optional dependency (`[training]` extra) with no-torch fallback (503 on train/generate)
- 259 tests (unit, integration, contract) covering all endpoints and edge cases

## [0.5.0] - 2026-12-02

### Fixed
- Tasks cancelled while queued are no longer executed by workers (`tasks/worker.py`).
- `ModuleManager.initialize(module_id)` no longer deadlocks when modules are not yet initialized (`modules/manager.py`).
- Drain shutdown now stops the workers: it closes the queue and shuts the worker pool down (`tasks/shutdown.py`).

### Added
- `TaskManager.wait_for_completion(task_id, timeout)`: waits for a task to finish, returns its result or raises its error.

### Changed
- After a drain shutdown, workers that are still busy are cancelled after at most 2 s.

### Tests
- Rollback: close-branch coverage restored (`b9ae04d`)
- Drain shutdown: timeout, cancel and error paths covered (`5278c0b`)
- WorkerPool: shutdown timeout and queue-close failure paths covered (`df64e5b`)

### Removed
- Leftover scratch script removed from repo root (`7eaef85`)

### Coverage
- Increased from 93% to 95% (measured: TOTAL 2094 statements, 113 missed = 94.6%)

### Known issues (deferred)
- **WorkerPool.shutdown()** always returns 0 although its docstring says it returns the count of cancelled tasks (`tasks/worker.py:266-281`).
- **DrainShutdown.shutdown** uses `shutdown_timeout or self._default_timeout`, so 0 is treated as `None` (`tasks/shutdown.py:70`).
- **WorkerPool.shutdown** uses `gather(return_exceptions=True)`, so a worker shutdown error is swallowed without logging (`tasks/worker.py:274-276`).
- **Engine shutdown** gives "other components" a shared 20% budget of the shutdown timeout; with the default 30 s the first component (adapters) gets ~1 s and may report a false timeout (`core/engine.py:275,289`).
- **Context cleanup** (audit item F-11) and deeper health checks (e.g. MemoryManager connectivity) were planned but not implemented or verified.
- **Weakest coverage**: `events/models.py` (75%), `pipeline/engine.py` (84%), `api/routes.py` (86%), `core/__init__.py` (85%), `memory/serialization.py` (86%).
- **TaskManager.wait_for_result** is synchronous and does not wait; use `wait_for_completion`.
- **wait_for_completion** returns `None` for a cancelled task instead of raising.
- **Engine shutdown** does not pass its timeout down to `TaskManager.shutdown`.

## [0.4.7] - 2026-11-28

### Fixed
- **Bug a:** Rollback now calls ModuleManager.shutdown_all() when initialization fails after modules
- **Bug b:** Concurrent shutdown calls now return the same ShutdownResult; caller cancellation doesn't cancel shutdown
- **Bug c:** Component shutdown is now sequential in defined order with deadline-based per-component timeout; errors map to correct component even when prior component lacks shutdown method
- **Bug d:** Consolidated ShutdownResult to single definition in 	asks.models.py with backward-compatible cancelled_tasks property

## [0.4.6] - 2026-11-28

### Added
- Complete rewrite of core infrastructure with fixes from v0.4.5 audit
- Persistent development environment (not in %TEMP%)
- Versioned snapshots after each development stage
- Independent verification script (scripts/verify.sh)

### Core Engine
- Transactional shutdown with proper ordering (tasks �' modules �' memory)
- Re-initialization guard preventing restart after failed shutdown
- Concurrent shutdown lock (_shutdown_lock)
- Health monitoring with component-level checks

### Memory Manager
- SQLite with connection pooling and per-connection locks
- BEGIN IMMEDIATE transactions for write safety
- SafeJSONEncoder handling datetime, UUID, tuples, sets, bytes
- No import-time side effects (DB initialized on demand)

### Module Manager
- Initialization lock preventing concurrent initialize_all()
- Dependency-aware topological sort for init order
- Guaranteed rollback catching BaseException (CancelledError, KeyboardInterrupt)
- Partial initialization cleanup via try/finally

### Task Manager
- Priority queue with wrapped-task accounting (queued + wrapped)
- Worker readiness handshake eliminating \"accepted but no worker\"
- Drain shutdown waiting for ALL tasks (eliminates 50/50 hang)
- Ghost task prevention: validate �' reserve ID �' queue with full rollback
- Result store with TTL cleanup on WRITE (not lazy on submit)
- Timeout distinction: asyncio.TimeoutError vs task-raised TimeoutError
- BaseException handling preventing RUNNING state leak

### Event Bus
- No error swallowing - handler errors logged AND re-raised
- Request context management

### Testing
- Contract tests for critical behaviors
- Test count integrity via pytest --collect-only
- 90% coverage requirement

### Documentation
- All docs in docs/ tracked by Git
- Architecture, component, and API documentation
- Markdown formatting fixes (no escaped characters)

## [0.4.5] - 2024-xx-xx

### Known Issues (Fixed in 0.4.6)
- C-01: Drain shutdown leaves tasks hanging (50/50 reproduction)
- C-02: Priority not respected during execution
- C-03: Concurrent shutdown not guaranteed
- C-04: Memory closed while task running
- C-05: Re-init leaves orphaned tasks
- C-06: Ghost tasks on submit failure
- C-07: Results disappear after new submit
- C-08: Module init race conditions, rollback gaps
- C-09-C-16: Various low-severity issues

## [0.4.4] - 2024-xx-xx
- Previous stable release
