import uuid

from app.agents.tools import (
    TOOL_MEMORY_SEARCH,
    TOOL_MEMORY_WRITE,
    build_memory_server,
    build_memory_tools,
)
from app.memory.store import MemoryStore


def make_store() -> MemoryStore:
    return MemoryStore(collection_name=f"tools_{uuid.uuid4().hex}")


def _text(result: dict) -> str:
    return result["content"][0]["text"]


async def test_memory_write_then_search_roundtrip():
    store = make_store()
    memory_write, memory_search = build_memory_tools(store)

    res = await memory_write.handler(
        {
            "kind": "competitor_dossier",
            "key": "Acme",
            "text": "Acme offers a cloud data warehouse with SQL analytics and BI dashboards.",
        }
    )
    assert "stored memory id=" in _text(res)
    assert store.count() == 1

    hits = await memory_search.handler({"query": "data warehouse analytics", "k": 3})
    body = _text(hits)
    assert "Acme" in body
    assert "data warehouse" in body


async def test_memory_write_rejects_invalid_kind():
    store = make_store()
    memory_write, _ = build_memory_tools(store)
    res = await memory_write.handler({"kind": "bogus", "key": "x", "text": "y"})
    assert "invalid kind" in _text(res)
    assert store.count() == 0


async def test_memory_search_kind_filter():
    store = make_store()
    memory_write, memory_search = build_memory_tools(store)
    await memory_write.handler(
        {"kind": "capability_profile", "key": "self", "text": "Realtime streaming ingestion."}
    )
    await memory_write.handler(
        {"kind": "competitor_dossier", "key": "rival", "text": "Realtime streaming ingestion."}
    )
    hits = await memory_search.handler(
        {"query": "streaming ingestion", "kind": "competitor_dossier", "k": 5}
    )
    body = _text(hits)
    assert "rival" in body
    assert "self" not in body


def test_build_memory_server_and_tool_names():
    store = make_store()
    server = build_memory_server(store)
    assert server is not None
    assert TOOL_MEMORY_WRITE == "mcp__memory__memory_write"
    assert TOOL_MEMORY_SEARCH == "mcp__memory__memory_search"
