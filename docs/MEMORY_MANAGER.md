# Memory Manager

## Overview

The Memory Manager provides persistent key-value storage with:
- SQLite backend with connection pooling
- Safe JSON serialization
- Transaction safety with `BEGIN IMMEDIATE`
- Per-connection locking for write serialization

## Schema

```sql
CREATE TABLE memories (
    id TEXT PRIMARY KEY,
    key TEXT NOT NULL,
    value TEXT NOT NULL,  -- JSON encoded
    tags TEXT,            -- JSON array
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_memories_key ON memories(key);
CREATE INDEX idx_memories_tags ON memories(tags);
CREATE INDEX idx_memories_created ON memories(created_at);
```

## Connection Pool

```python
class MemoryManager:
    def __init__(self, config: MemoryConfig):
        self._pool: list[aiosqlite.Connection] = []
        self._pool_lock = asyncio.Lock()
        self._pool_size = config.connection_pool_size  # Default 5
```

Connections are reused from pool. Each connection has its own write lock.

## Transaction Safety

### BEGIN IMMEDIATE

Uses `BEGIN IMMEDIATE` for write transactions:

```python
@asynccontextmanager
async def _transaction(self, immediate=True):
    async with self._connection() as conn:
        async with conn._write_lock:  # Per-connection lock
            if immediate:
                await conn.execute("BEGIN IMMEDIATE")
            else:
                await conn.execute("BEGIN")
            try:
                yield conn
                await conn.commit()
            except Exception:
                await conn.rollback()
                raise
```

`BEGIN IMMEDIATE` acquires a reserved lock immediately, preventing:
- Other writers from starting
- Readers from seeing uncommitted changes
- Deadlocks in high-contention scenarios

## Safe Serialization

### SafeJSONEncoder

Handles types not natively supported by JSON:

| Python Type | JSON Representation |
|-------------|---------------------|
| `datetime` | ISO 8601 string |
| `UUID` | String |
| `tuple` | List |
| `set` | List |
| `bytes` | UTF-8 string (lossy) |
| Objects with `__dict__` | Dict |

```python
class SafeJSONEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, UUID):
            return str(obj)
        if isinstance(obj, (tuple, set)):
            return list(obj)
        if isinstance(obj, bytes):
            return obj.decode("utf-8", errors="replace")
        if hasattr(obj, "__dict__"):
            return obj.__dict__
        return str(obj)
```

## Operations

### Store

```python
async def store(self, entry: MemoryEntry) -> MemoryEntry:
    async with self._transaction() as conn:
        value_json = safe_json_dumps(entry.value)
        tags_json = safe_json_dumps(entry.tags)
        
        await conn.execute(
            """INSERT OR REPLACE INTO memories 
               (id, key, value, tags, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (entry.id, entry.key, value_json, tags_json,
             entry.created_at.isoformat(), entry.updated_at.isoformat())
        )
    return entry
```

### Get

```python
async def get(self, key: str) -> Optional[MemoryEntry]:
    async with self._transaction(immediate=False) as conn:
        cursor = await conn.execute(
            "SELECT * FROM memories WHERE key = ? ORDER BY updated_at DESC LIMIT 1",
            (key,)
        )
        row = await cursor.fetchone()
        if row:
            return self._row_to_entry(row)
    return None
```

### Query

```python
async def query(self, query: MemoryQuery) -> list[MemoryEntry]:
    sql = "SELECT * FROM memories WHERE 1=1"
    params = []
    
    if query.key:
        sql += " AND key = ?"
        params.append(query.key)
    
    if query.tags:
        for tag in query.tags:
            sql += " AND tags LIKE ?"
            params.append(f"%{tag}%")
    
    sql += " ORDER BY updated_at DESC LIMIT ? OFFSET ?"
    params.extend([query.limit, query.offset])
    
    async with self._transaction(immediate=False) as conn:
        cursor = await conn.execute(sql, params)
        rows = await cursor.fetchall()
        return [self._row_to_entry(row) for row in rows]
```

## Configuration

| Parameter | Default | Description |
|-----------|---------|-------------|
| `database_path` | `data/shrp_memory.db` | SQLite file path |
| `connection_pool_size` | 5 | Pool size (1-20) |
| `transaction_timeout` | 5.0 | Transaction timeout (seconds) |
| `result_ttl` | 3600 | Result TTL for result store |
| `max_results` | 10000 | Max results in result store |

## No Import-Time Side Effects

Database is initialized on first use, not at module import:

```python
async def initialize(self):
    if self._initialized:
        return
    
    # Create directory
    self._db_path.parent.mkdir(parents=True, exist_ok=True)
    
    # Initialize schema
    async with aiosqlite.connect(self._db_path) as conn:
        await conn.executescript(SCHEMA)
    
    # Create pool
    for _ in range(self._config.connection_pool_size):
        conn = await aiosqlite.connect(self._db_path)
        self._pool.append(conn)
    
    self._initialized = True
```

## Health Check

```python
def health_check(self) -> bool:
    return self._initialized and len(self._pool) > 0
```

## Testing

Key test scenarios:
1. Basic CRUD operations
2. Query with key and tags
3. Safe serialization of special types
4. Concurrent access (multiple connections)
5. Transaction rollback on error
6. Connection pool exhaustion handling