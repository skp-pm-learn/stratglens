from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select
from sse_starlette.sse import EventSourceResponse

from app.db import get_session
from app.models import GuardrailEvent, Span
from app.observability.events import bus, sse_format

router = APIRouter(tags=["traces"])


@router.get("/runs/{run_id}/traces")
async def get_traces(run_id: str, session: AsyncSession = Depends(get_session)) -> dict:
    """Persisted trace timeline for a run: spans + guardrail events."""
    spans = (
        await session.execute(
            select(Span).where(Span.run_id == run_id).order_by(Span.started_at)
        )
    ).scalars().all()
    guardrails = (
        await session.execute(
            select(GuardrailEvent)
            .where(GuardrailEvent.run_id == run_id)
            .order_by(GuardrailEvent.created_at)
        )
    ).scalars().all()
    return {
        "run_id": run_id,
        "spans": spans,
        "guardrails": guardrails,
        "span_count": len(spans),
        "guardrail_violations": sum(1 for g in guardrails if not g.passed),
    }


@router.get("/runs/{run_id}/events")
async def stream_events(run_id: str) -> EventSourceResponse:
    """Live SSE stream of a run's timeline (trace + guardrail events)."""
    q = bus.subscribe(run_id)
    return EventSourceResponse(sse_format(q, run_id, bus))
