"""In-process pub/sub event bus for live SSE streaming of a run's timeline.

Each run has a set of subscriber queues. Publishers (the RunTracer) push
JSON-serializable event dicts; a ``None`` sentinel signals end-of-stream. Full
history is persisted to SQLite (see tracing.py), so late subscribers can read
the backlog via the ``/runs/{id}/traces`` endpoint and then stream live here.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

SENTINEL = None


class EventBus:
    def __init__(self) -> None:
        self._subs: dict[str, set[asyncio.Queue]] = {}

    def subscribe(self, run_id: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self._subs.setdefault(run_id, set()).add(q)
        return q

    def unsubscribe(self, run_id: str, q: asyncio.Queue) -> None:
        subs = self._subs.get(run_id)
        if subs is not None:
            subs.discard(q)
            if not subs:
                self._subs.pop(run_id, None)

    def subscriber_count(self, run_id: str) -> int:
        return len(self._subs.get(run_id, ()))

    async def publish(self, run_id: str, event: dict) -> None:
        for q in list(self._subs.get(run_id, ())):
            await q.put(event)

    async def close(self, run_id: str) -> None:
        for q in list(self._subs.get(run_id, ())):
            await q.put(SENTINEL)


# Process-wide bus used by the app.
bus = EventBus()


async def sse_format(
    q: asyncio.Queue, run_id: str, event_bus: EventBus
) -> AsyncIterator[dict]:
    """Format queued events as sse-starlette event dicts until the sentinel."""
    try:
        yield {"event": "open", "data": json.dumps({"run_id": run_id})}
        while True:
            item = await q.get()
            if item is SENTINEL:
                yield {"event": "done", "data": "{}"}
                return
            yield {"event": "message", "data": json.dumps(item, default=str)}
    finally:
        event_bus.unsubscribe(run_id, q)
