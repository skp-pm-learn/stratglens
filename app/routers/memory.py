from __future__ import annotations

from fastapi import APIRouter, Depends

from app.deps import get_memory_store
from app.memory.store import MemoryStore

router = APIRouter(tags=["memory"])


@router.get("/memory/search")
async def search_memory(
    q: str,
    kind: str | None = None,
    k: int = 5,
    store: MemoryStore = Depends(get_memory_store),
) -> dict:
    hits = store.search(q, kind=kind, k=k)
    return {
        "query": q,
        "kind": kind,
        "hits": [
            {"id": h.id, "kind": h.kind, "key": h.key, "score": h.score, "text": h.text}
            for h in hits
        ],
    }


@router.get("/memory/stats")
async def memory_stats(store: MemoryStore = Depends(get_memory_store)) -> dict:
    return {"count": store.count()}
