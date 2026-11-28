"""SHRP Core - Memory Manager with SQLite Locking."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import aiosqlite

from shrp.core.config import MemoryConfig

from .models import MemoryEntry, MemoryQuery
from .serialization import safe_json_dumps, safe_json_loads

logger = logging.getLogger(__name__)


SCHEMA = """
CREATE TABLE IF NOT EXISTS memories (
    id TEXT PRIMARY KEY,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    tags TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_memories_key ON memories(key);
CREATE INDEX IF NOT EXISTS idx_memories_tags ON memories(tags);
CREATE INDEX IF NOT EXISTS idx_memories_created ON memories(created_at);
"""


class MemoryManager:
    """
    Memory manager with SQLite backend.

    Features:
    - Connection pool with per-connection locking
    - BEGIN IMMEDIATE transactions for write safety
    - Safe JSON serialization (handles tuples, non-str keys, datetime)
    - No import-time side effects (DB initialized on demand)
    """

    def __init__(self, config: MemoryConfig):
        self._config = config
        self._pool: list[aiosqlite.Connection] = []
        self._pool_lock = asyncio.Lock()
        self._initialized = False
        self._db_path: Path | None = None

    async def initialize(self) -> None:
        """Initialize database and connection pool."""
        if self._initialized:
            return

        self._db_path = Path(self._config.database_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)

        # Create initial connection to set up schema
        async with aiosqlite.connect(self._db_path) as conn:
            conn.row_factory = aiosqlite.Row
            await conn.executescript(SCHEMA)
            await conn.commit()

        # Create connection pool
        for _ in range(self._config.connection_pool_size):
            conn = await aiosqlite.connect(self._db_path, timeout=self._config.transaction_timeout)
            conn.row_factory = aiosqlite.Row
            self._pool.append(conn)

        self._initialized = True
        logger.info(f"MemoryManager initialized with {len(self._pool)} connections")

    @asynccontextmanager
    async def _connection(self) -> AsyncIterator[aiosqlite.Connection]:
        """Get a connection from the pool."""
        if not self._initialized:
            await self.initialize()
        assert self._db_path is not None

        async with self._pool_lock:
            if not self._pool:
                # Create new connection if pool exhausted
                conn = await aiosqlite.connect(
                    self._db_path, timeout=self._config.transaction_timeout
                )
                conn.row_factory = aiosqlite.Row
            else:
                conn = self._pool.pop()

        try:
            yield conn
        finally:
            async with self._pool_lock:
                if len(self._pool) < self._config.connection_pool_size:
                    self._pool.append(conn)
                else:
                    await conn.close()

    @asynccontextmanager
    async def _transaction(self, immediate: bool = True) -> AsyncIterator[aiosqlite.Connection]:
        """Execute a transaction with proper locking."""
        async with self._connection() as conn:
            # Per-connection lock for write serialization
            lock = getattr(conn, "_write_lock", None)
            if lock is None:
                lock = asyncio.Lock()
                object.__setattr__(conn, "_write_lock", lock)

            async with lock:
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

    async def store(self, entry: MemoryEntry) -> MemoryEntry:
        """Store a memory entry."""
        async with self._transaction() as conn:
            value_json = safe_json_dumps(entry.value)
            tags_json = safe_json_dumps(entry.tags)

            await conn.execute(
                """INSERT OR REPLACE INTO memories (id, key, value, tags, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    entry.id,
                    entry.key,
                    value_json,
                    tags_json,
                    entry.created_at.isoformat(),
                    entry.updated_at.isoformat(),
                ),
            )
        return entry

    async def get(self, key: str) -> MemoryEntry | None:
        """Get a memory entry by key."""
        async with self._transaction(immediate=False) as conn:
            cursor = await conn.execute(
                "SELECT * FROM memories WHERE key = ? ORDER BY updated_at DESC LIMIT 1", (key,)
            )
            row = await cursor.fetchone()
            if row:
                return self._row_to_entry(row)
        return None

    async def query(self, query: MemoryQuery) -> list[MemoryEntry]:
        """Query memory entries."""
        sql = "SELECT * FROM memories WHERE 1=1"
        params: list[Any] = []

        if query.key is not None:
            sql += " AND key = ?"
            params.append(query.key)

        if query.tags:
            # Simple tag matching - all tags must be present
            for tag in query.tags:
                sql += " AND tags LIKE ?"
                params.append(f"%{tag}%")

        sql += " ORDER BY updated_at DESC LIMIT ? OFFSET ?"
        params.extend([query.limit, query.offset])

        async with self._transaction(immediate=False) as conn:
            cursor = await conn.execute(sql, params)
            rows = await cursor.fetchall()
            return [self._row_to_entry(row) for row in rows]

    async def delete(self, key: str) -> bool:
        """Delete a memory entry by key."""
        async with self._transaction() as conn:
            cursor = await conn.execute("DELETE FROM memories WHERE key = ?", (key,))
            return bool(cursor.rowcount > 0)

    async def clear(self) -> int:
        """Clear all memories."""
        async with self._transaction() as conn:
            cursor = await conn.execute("DELETE FROM memories")
            return int(cursor.rowcount)

    async def count(self) -> int:
        """Count total memories."""
        async with self._transaction(immediate=False) as conn:
            cursor = await conn.execute("SELECT COUNT(*) FROM memories")
            row = await cursor.fetchone()
            return row[0] if row else 0

    def _row_to_entry(self, row: aiosqlite.Row) -> MemoryEntry:
        """Convert database row to MemoryEntry."""
        return MemoryEntry(
            id=row["id"],
            key=row["key"],
            value=safe_json_loads(row["value"]),
            tags=safe_json_loads(row["tags"]) if row["tags"] else [],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    async def shutdown(self) -> None:
        """Close all connections."""
        async with self._pool_lock:
            for conn in self._pool:
                await conn.close()
            self._pool.clear()
        self._initialized = False
        logger.info("MemoryManager shutdown complete")

    def health_check(self) -> bool:
        """Check if memory manager is healthy."""
        return self._initialized and len(self._pool) > 0
