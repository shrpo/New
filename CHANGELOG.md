# Changelog

All notable changes to SHRP Core are documented here.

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
- Transactional shutdown with proper ordering (tasks â†' modules â†' memory)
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
- Ghost task prevention: validate â†' reserve ID â†' queue with full rollback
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
