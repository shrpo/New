"""Tests for the TTL-based ResultStore."""

import time

from shrp.tasks.result_store import ResultStore

COUNT_TWO = 2


def test_set_and_get():
    store = ResultStore()
    store.set("t1", "value")
    assert store.get("t1") == "value"


def test_get_missing_returns_none():
    store = ResultStore()
    assert store.get("missing") is None


def test_get_expired_removes_and_returns_none():
    store = ResultStore(ttl=0.01)
    store.set("t1", "value")
    result, _ = store._store["t1"]
    store._store["t1"] = (result, time.time() - 100)
    assert store.get("t1") is None
    assert "t1" not in store._store


def test_has_reflects_presence():
    store = ResultStore()
    assert store.has("t1") is False
    store.set("t1", "v")
    assert store.has("t1") is True


def test_remove_existing_and_missing():
    store = ResultStore()
    store.set("t1", "v")
    assert store.remove("t1") is True
    assert store.remove("t1") is False


def test_clear_returns_count():
    store = ResultStore()
    store.set("t1", "v")
    store.set("t2", "v")
    assert store.clear() == COUNT_TWO
    assert store.size == 0


def test_cleanup_expired_runs_on_write():
    store = ResultStore(ttl=0.01)
    store.set("old", "v")
    store._store["old"] = ("v", time.time() - 100)
    store.set("new", "v")
    assert "old" not in store._store
    assert "new" in store._store


def test_evict_oldest_when_at_capacity():
    store = ResultStore(max_entries=2)
    store.set("a", "1")
    store._store["a"] = ("1", time.time())
    store.set("b", "2")
    store._store["b"] = ("2", time.time() + 1)
    store.set("c", "3")
    assert store.size == COUNT_TWO
    assert "a" not in store._store
    assert "b" in store._store
    assert "c" in store._store


def test_evict_oldest_on_empty_store_is_noop():
    store = ResultStore()
    store._evict_oldest()
    assert store.size == 0


def test_size_property():
    store = ResultStore()
    assert store.size == 0
    store.set("a", 1)
    assert store.size == 1


def test_stats():
    store = ResultStore(ttl=100.0, max_entries=5)
    assert store.stats() == {"size": 0, "max_entries": 5, "ttl": 100.0}
