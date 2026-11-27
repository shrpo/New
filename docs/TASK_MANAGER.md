# Task Manager

## Overview

The Task Manager is the execution engine for async tasks with:
- Priority-based scheduling
- Worker pool with readiness handshake
- Drain shutdown guaranteeing task completion
- Ghost task prevention
- Result retention with TTL

## Core Concepts

### Task Priority

```python
class Priority(IntEnum):
    LOW = 0
    NORMAL = 50
    HIGH = 100
    CRITICAL = 200
```

Higher value = higher priority. Workers pull highest priority first.

### Task Status

```python
class TaskStatus(str, Enum):
    PENDING = "pending"       # Submitted, not yet queued
    QUEUED = "queued"         # In priority queue
    RUNNING = "running"       # Executing in worker
    COMPLETED = "completed"   # Finished successfully
    FAILED = "failed"         # Exception raised
    CANCELLED = "cancelled"   # Cancelled before/during execution
    TIMEOUT = "timeout"       # Execution timeout exceeded
```

## Priority Queue with Wrapped-Task Accounting

### The Problem

Without wrapped-task tracking:
```
Queue limit = 3
Submit 3 LOW tasks → all queued
Worker pops all 3 → all wrapped (waiting for semaphore)
Submit 1 HIGH task → queue appears empty, but 3 wrapped
HIGH task queued behind 3 wrapped LOW tasks
```

### The Solution

```python
class PriorityQueue:
    def __init__(self, max_size: int):
        self._max_total = max_size  # queued + wrapped
        self._wrapped_count = 0
    
    def push(self, task) -> bool:
        # Check TOTAL capacity
        if len(self._heap) + self._wrapped_count >= self._max_total:
            return False
        heapq.heappush(self._heap, (-priority, seq, task))
        return True
    
    def pop(self) -> Task:
        task = heapq.heappop(self._heap)
        self._wrapped_count += 1
        return task
    
    def task_started(self):
        self._wrapped_count -= 1
```

Now:
- Queue capacity = queued + wrapped
- HIGH priority task enters queue, gets popped next
- HIGH executes before remaining LOW tasks

## Worker Readiness Handshake

Ensures worker is running before `submit()` returns:

```python
class Worker:
    async def start(self):
        self._ready_event = asyncio.Event()
        self._task = asyncio.create_task(self._run())
        await self._ready_event.wait()  # Blocks here
    
    async def _run(self):
        self._ready_event.set()  # Signal immediately
        while not self._shutdown:
            task = await self._queue.get()
            await self._execute(task)
```

## Drain Shutdown

### Guarantees

1. **No hanging tasks**: Waits for ALL tasks (queued + wrapped + running)
2. **Configurable**: `cancel_queued=False` (drain) or `True` (cancel)
3. **Timeout protection**: Configurable timeout with status reporting

### Algorithm

```python
async def shutdown(cancel_queued=False, timeout=30.0):
    # 1. Stop accepting new tasks
    self._accepting = False
    
    # 2. Wait for drain (queued + wrapped)
    if not cancel_queued:
        await self._wait_for_drain(timeout)
    
    # 3. Cancel remaining if requested
    if cancel_queued:
        await self._cancel_all_pending()
    
    # 4. Wait for workers to finish current tasks
    await self._wait_for_workers(timeout)
```

### Wait for Drain

```python
async def _wait_for_drain(self, timeout, stats):
    start = time.time()
    while True:
        queued = queue.queued_count
        wrapped = queue.wrapped_count
        active = worker_pool.active_count
        
        if queued == 0 and wrapped == 0 and active == 0:
            break  # Fully drained
        
        if time.time() - start >= timeout:
            stats.timed_out = True
            break
        
        await asyncio.sleep(0.1)
```

## Ghost Task Prevention

### The Problem

Task registered but queue fails → orphaned registry entry

### The Solution: Validate → Reserve → Queue with Rollback

```python
async def submit(self, task) -> TaskInfo:
    # 1. Validate FIRST
    if not isinstance(task.priority, Priority):
        raise InvalidPriorityError()
    
    # 2. Reserve ID atomically
    async with self._submit_lock:
        if task.task_id in self._registry:
            raise TaskIdConflictError()
        self._registry[task.task_id] = TaskInfo(status=PENDING)
    
    # 3. THEN queue
    try:
        accepted = self._queue.push(task)
        if not accepted:
            raise QueueFullError()
    except Exception:
        # FULL ROLLBACK on ANY error
        async with self._submit_lock:
            self._registry.pop(task.task_id, None)
        raise
```

## Result Retention

### TTL-Based Cleanup on WRITE

```python
class ResultStore:
    def set(self, task_id, result):
        # Clean expired on WRITE (not lazy on submit)
        self._cleanup_expired()
        
        if len(self._store) >= self._max_entries:
            self._evict_oldest()  # LRU
        
        self._store[task_id] = (result, time.time())
    
    def get(self, task_id):
        entry = self._store.get(task_id)
        if entry and time.time() - entry[1] <= self._ttl:
            return entry[0]
        return None  # Expired or not found
```

### Guarantees

- Results available for configured TTL after completion
- New submissions don't cause old results to disappear
- LRU eviction only when at capacity

## Timeout Handling

### Distinction: Our Timeout vs Task's TimeoutError

```python
async def _execute(self, task):
    try:
        async with asyncio.timeout(task.timeout):
            result = await task.coro
        self._results.set(task.task_id, result)
        task.status = TaskStatus.COMPLETED
    except TimeoutError as e:
        if isinstance(e, asyncio.TimeoutError):
            task.status = TaskStatus.TIMEOUT      # OUR timeout
        else:
            task.status = TaskStatus.FAILED        # Task raised TimeoutError
            task.error = e
    except BaseException as e:
        task.status = TaskStatus.FAILED
        task.error = e
        if isinstance(e, asyncio.CancelledError):
            raise  # Don't swallow
```

## Cancellation Handling

```python
def cancel_task(self, task_id) -> bool:
    task_info = self._registry.get(task_id)
    if not task_info:
        return False
    
    if task_info.status in (PENDING, QUEUED):
        self._queue.remove(task_id)
        task_info.status = TaskStatus.CANCELLED
        return True
    
    return False  # Already running/completed
```

## BaseException Safety

Catches `BaseException` to prevent RUNNING state leak:

```python
except BaseException as e:
    task.status = TaskStatus.FAILED
    task.error = e
    if isinstance(e, asyncio.CancelledError):
        raise  # Re-raise cancellation
```

This handles:
- `KeyboardInterrupt`
- `SystemExit`
- `asyncio.CancelledError`
- Any custom `BaseException` subclass

## Configuration

| Parameter | Default | Description |
|-----------|---------|-------------|
| `max_workers` | 4 | Worker pool size |
| `queue_size` | 100 | Max queued + wrapped |
| `default_task_timeout` | 60.0 | Task timeout (seconds) |
| `result_ttl` | 3600 | Result retention (seconds) |
| `max_results` | 10000 | Max stored results |

## Monitoring

```python
# Queue stats
manager.queue_stats
# {'queued': 5, 'wrapped': 2, 'total_submitted': 100, ...}

# Result store stats
manager.result_store_stats
# {'size': 50, 'max_entries': 10000, 'ttl': 3600}

# Worker stats
manager.worker_stats
# {'total': 4, 'active': 2, 'idle': 2}
```

## Contract Tests

Verified behaviors:
1. ✅ Drain shutdown: submit → shutdown → task completes
2. ✅ Priority execution: 5 LOW + 1 HIGH → HIGH first
3. ✅ Queue accounting: max=3, 3 wrapped → 4th rejected
4. ✅ Ghost task: duplicate ID → no registry entry
5. ✅ Result retention: complete → new submit → old result kept
6. ✅ Timeout distinction: asyncio.TimeoutError vs raised TimeoutError
7. ✅ Cancellation: CancelledError propagates
8. ✅ BaseException: KeyboardInterrupt → FAILED