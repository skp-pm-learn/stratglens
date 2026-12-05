from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.db import get_session
from app.models import GuardrailEvent

router = APIRouter(tags=["guardrails"])


@router.get("/runs/{run_id}/guardrails")
async def run_guardrails(
    run_id: str, session: AsyncSession = Depends(get_session)
) -> dict:
    events = (
        await session.execute(
            select(GuardrailEvent)
            .where(GuardrailEvent.run_id == run_id)
            .order_by(GuardrailEvent.created_at)
        )
    ).scalars().all()
    return {
        "run_id": run_id,
        "events": events,
        "violations": sum(1 for e in events if not e.passed),
    }
