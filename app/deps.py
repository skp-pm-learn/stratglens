"""Shared FastAPI dependencies."""

from __future__ import annotations

from app.memory.store import MemoryStore, default_memory_store

_store: MemoryStore | None = None


def get_memory_store() -> MemoryStore:
    """Process-wide persistent memory store (shared across requests + runs)."""
    global _store
    if _store is None:
        _store = default_memory_store()
    return _store
