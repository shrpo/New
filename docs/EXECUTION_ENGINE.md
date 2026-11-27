# Execution Engine (TaskManager)

## Overview

The Execution Engine (`TaskManager`) handles asynchronous task execution with:
- Priority-based scheduling
- Worker pool with configurable concurrency
- Graceful drain shutdown
- Result retention with TTL

## Architecture

```
TaskManager
├── PriorityQueue (heapq + wrapped-task counter)
├── WorkerPool (N workers with readiness handshake)
├── TaskRegistry (task_id → TaskInfo)
├── ResultStore (task_id → Result, TTL-based cleanup)
└── DrainShutdown Coordinator
```

## Priority Queue

### Wrapped-Task Accounting

The key innovation is tracking **wrapped tasks** - tasks that have been popped from the queue but are waiting for a worker semaphore:

```python
class PriorityQueue:
    def __init__(self, max_size):
        self._heap = []           # Queued tasks
        self._wrapped_count = 0   # Popped but not started
        self._max_total = max_size # Queue + wrapped limit
    
    def push(self, task):
        if len(self._heap) + self._wrapped_count >= self._max_total:
            return False  # Rejected
        heapq.heappush(self._heap, (-priority, seq, task))
        return True
    
    def pop(self):
        task = heapq.heappop(self._heap)
        self._wrapped_count += 1
        return task
    
    def task_started(self):
        self._wrapped_count -= 1
```

### Priority Inversion Prevention

Without wrapped-task accounting:
1. Submit 5 LOW priority tasks
2. All 5 popped and wrapped (waiting for semaphore)
3. Submit 1 HIGH priority task
4. HIGH waits behind 5 wrapped LOW tasks

With wrapped-task accounting:
1. Queue tracks `total_pending = queued + wrapped`
2. Workers pull by priority from queue
3. HIGH priority task enters queue, gets popped next
4. HIGH executes before remaining LOW tasks

## Worker Pool

### Readiness Handshake

Ensures worker is actually running before `submit()` returns:

```python
class Worker:
    async def start(self):
        self._ready_event = asyncio.Event()
        self._task = asyncio.create_task(self._run())
        await self._ready_event.wait()  # Blocks until ready
    
    async def _run(self):
        self._ready_event.set()  # Signal readiness immediately
        while not self._shutdown:
            task = await self._queue.get()
            await self._execute(task)
```

### Concurrency Control

```python
# Semaphore limits concurrent executions
self._semaphore = asyncio.Semaphore(max_workers)

async def _execute(self, task):
    await self._semaphore.acquire()
    try:
        self._queue.task_started()
        result = await task.coro
    finally:
        self._semaphore.release()
```

## Task Submission

### Ghost Task Prevention

```python
async def submit(self, task):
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
        # Full rollback on ANY error
        del self._registry[task.task_id]
        raise
```

## Drain Shutdown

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
        queued = self._queue.queued_count
        wrapped = self._queue.wrapped_count
        active = self._worker_pool.active_count
        
        if queued == 0 and wrapped == 0 and active == 0:
            break  # Fully drained
        
        if time.time() - start >= timeout:
            stats.timed_out = True
            break
        
        await asyncio.sleep(0.1)
```

## Result Store

### TTL-Based Cleanup on Write

```python
class ResultStore:
    def set(self, task_id, result):
        # Clean expired on WRITE (not lazy on submit)
        self._cleanup_expired()
        
        if len(self._store) >= self._max_entries:
            self._evict_oldest()
        
        self._store[task_id] = (result, time.time())
    
    def get(self, task_id):
        entry = self._store.get(task_id)
        if entry and time.time() - entry[1] <= self._ttl:
            return entry[0]
        return None
```

## Error Handling

### Timeout Distinction

```python
async def _execute(self, task):
    try:
        async with asyncio.timeout(task.timeout):
            result = await task.coro
        self._results.set(task.task_id, result)
        task.status = TaskStatus.COMPLETED
    except TimeoutError as e:
        if isinstance(e, asyncio.TimeoutError):
            task.status = TaskStatus.TIMEOUT      # Our timeout
        else:
            task.status = TaskStatus.FAILED        # Task's own TimeoutError
            task.error = e
    except BaseException as e:  # Catches KeyboardInterrupt, SystemExit
        task.status = TaskStatus.FAILED
        task.error = e
        if isinstance(e, asyncio.CancelledError):
            raise  # Don't swallow cancellation
```

## Configuration

| Parameter | Default | Description |
|-----------|---------|-------------|
| `max_workers` | 4 | Worker pool size |
| `queue_size` | 100 | Max queued + wrapped tasks |
| `default_task_timeout` | 60.0 | Task execution timeout |
| `result_ttl` | 3600 | Result retention (seconds) |
| `max_results` | 10000 | Max stored results |

## Monitoring

```python
# Queue statistics
manager.queue_stats
# {'queued': 5, 'wrapped': 2, 'total_submitted': 100, ...}

# Result store statistics
manager.result_store_stats
# {'size': 50, 'max_entries': 10000, 'ttl': 3600}

# Worker statistics
manager.worker_stats
# {'total': 4, 'active': 2, 'idle': 2}
```

## Contract Tests

Critical behaviors verified by contract tests:

1. **Drain Shutdown**: Submit → immediate shutdown → task completes
2. **Priority Execution**: 5 LOW + 1 HIGH → HIGH executes first
3. **Queue Accounting**: max=3, submit 3 → all wrapped → 4th rejected
4. **Ghost Task**: Duplicate ID → no registry entry on failure
5. **Result Retention**: Complete → submit new → original result accessible
6. **Timeout Handling**: asyncio.TimeoutError vs raised TimeoutError
7. **Cancellation**: CancelledError propagates, not swallowed
8. **BaseException**: KeyboardInterrupt → FAILED, not RUNNING