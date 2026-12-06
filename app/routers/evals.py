from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.db import get_session
from app.evals.runner import DATASETS_DIR, load_dataset, run_eval
from app.models import EvalResult, EvalRun

# Dataset names are read-only lookups into DATASETS_DIR; constrain them so a
# name can never traverse out of that directory.
_SAFE_NAME = re.compile(r"[A-Za-z0-9_-]+")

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


@router.get("/evals/datasets")
async def list_datasets() -> dict:
    """List the available golden eval dataset names."""
    names = sorted(p.stem for p in DATASETS_DIR.glob("*.json"))
    return {"datasets": names}


@router.get("/evals/datasets/{name}")
async def get_dataset(name: str) -> dict:
    """Read-only view of a golden eval dataset (its reference cases / ground truth)."""
    if not _SAFE_NAME.fullmatch(name):
        raise HTTPException(status_code=400, detail="invalid dataset name")
    try:
        data = load_dataset(name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"dataset '{name}' not found")
    cases = data.get("cases", data) if isinstance(data, dict) else data
    return {"name": name, "cases": cases}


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
