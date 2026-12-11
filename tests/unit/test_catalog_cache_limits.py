"""Ограничения локального кеша независимо от содержимого PostgreSQL."""

import pytest

from interview_app.modules.catalog import cache


def test_memory_bounds_and_expiry(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 1
    monkeypatch.setattr(cache, "monotonic", lambda: now)
    store = cache.CatalogCache(max_bytes=15, max_entries=2, ttl=10)
    a, b, c = (("v", p) for p in "abc")
    store.put(a, b"123")
    store.put(b, b"456")
    assert store.get(a)
    store.put(c, b"567")
    assert store.get(b) is None and store.used == 6
    store.put(b, b"x" * 15)
    assert store.used == 15 and store.get(a) is None
    store.put(c, b"oversized" * 10)
    assert store.get(c) is None
    now += 10
    assert store.get(b) is None and store.used == 0
