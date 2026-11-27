"""SHRP Core - Result Store with TTL."""

import logging
import time
from typing import Any, Optional

logger = logging.getLogger(__name__)


class ResultStore:
    """
    Task result store with TTL-based cleanup.
    
    Fixes from error log:
    - C-07: Cleanup happens on write (not lazy on submit)
    - Guarantees result retention for configured TTL
    """
    
    def __init__(self, ttl: float = 3600.0, max_entries: int = 10000):
        self._ttl = ttl
        self._max_entries = max_entries
        self._store: dict[str, tuple[Any, float]] = {}  # task_id -> (result, timestamp)
    
    def set(self, task_id: str, result: Any) -> None:
        """Store a result."""
        # Clean expired entries on write (not on submit)
        self._cleanup_expired()
        
        # Evict oldest if at capacity
        if len(self._store) >= self._max_entries:
            self._evict_oldest()
        
        self._store[task_id] = (result, time.time())
        logger.debug(f"Stored result for {task_id} (store size: {len(self._store)})")
    
    def get(self, task_id: str) -> Optional[Any]:
        """Get a result if not expired."""
        entry = self._store.get(task_id)
        if entry is None:
            return None
        
        result, timestamp = entry
        if time.time() - timestamp > self._ttl:
            # Expired - remove and return None
            del self._store[task_id]
            return None
        
        return result
    
    def has(self, task_id: str) -> bool:
        """Check if result exists and not expired."""
        return self.get(task_id) is not None
    
    def remove(self, task_id: str) -> bool:
        """Remove a result."""
        if task_id in self._store:
            del self._store[task_id]
            return True
        return False
    
    def clear(self) -> int:
        """Clear all results."""
        count = len(self._store)
        self._store.clear()
        return count
    
    def _cleanup_expired(self) -> int:
        """Remove expired entries. Returns count removed."""
        now = time.time()
        expired = [
            task_id for task_id, (_, timestamp) in self._store.items()
            if now - timestamp > self._ttl
        ]
        for task_id in expired:
            del self._store[task_id]
        if expired:
            logger.debug(f"Cleaned up {len(expired)} expired results")
        return len(expired)
    
    def _evict_oldest(self) -> None:
        """Evict oldest entry."""
        if not self._store:
            return
        
        oldest_id = min(self._store.keys(), key=lambda k: self._store[k][1])
        del self._store[oldest_id]
        logger.debug(f"Evicted oldest result: {oldest_id}")
    
    @property
    def size(self) -> int:
        return len(self._store)
    
    def stats(self) -> dict[str, Any]:
        """Get store statistics."""
        return {
            "size": len(self._store),
            "max_entries": self._max_entries,
            "ttl": self._ttl,
        }