from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.db import get_session
from app.evals.runner import load_dataset, run_eval
from app.models import EvalResult, EvalRun

router = APIRouter(tags=["evals"])


class EvalRunRequest(BaseModel):
    dataset: str = "competitive_golden"
    label: str | None = None


@router.post("/evals/run")
async def start_eval(body: EvalRunRequest) -> dict:
    """Run an eval over a dataset's reference reports (and judges if configured)."""
    try:
        load_dataset(body.dataset)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"dataset '{body.dataset}' not found")
    return await run_eval(body.dataset, label=body.label)


@router.get("/evals")
async def list_evals(session: AsyncSession = Depends(get_session)) -> list[EvalRun]:
    return (
        await session.execute(select(EvalRun).order_by(EvalRun.created_at.desc()))
    ).scalars().all()


@router.get("/evals/{eval_run_id}")
async def get_eval(eval_run_id: str, session: AsyncSession = Depends(get_session)) -> dict:
    eval_run = await session.get(EvalRun, eval_run_id)
    if eval_run is None:
        raise HTTPException(status_code=404, detail="eval run not found")
    results = (
        await session.execute(
            select(EvalResult).where(EvalResult.eval_run_id == eval_run_id)
        )
    ).scalars().all()
    return {"eval_run": eval_run, "results": results}
