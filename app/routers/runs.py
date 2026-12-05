from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.comparison_service import launch_comparison
from app.db import get_session
from app.deps import get_memory_store
from app.memory.store import MemoryStore
from app.models import Company, Finding, NewsSignal, Report, Run
from app.schemas import RunCreate

router = APIRouter(tags=["runs"])


@router.post("/runs", status_code=202)
async def create_run(
    body: RunCreate,
    session: AsyncSession = Depends(get_session),
    store: MemoryStore = Depends(get_memory_store),
) -> dict:
    """Start a competitive-comparison run in the background."""
    company = await session.get(Company, body.baseline_company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="baseline company not found")

    run = Run(baseline_company_id=company.id, competitor_names=body.competitors)
    session.add(run)
    await session.commit()
    await session.refresh(run)

    launch_comparison(run.id, company.name, body.competitors, None, store)

    return {"run_id": run.id, "status": run.status, "competitors": run.competitor_names}


@router.get("/runs")
async def list_runs(session: AsyncSession = Depends(get_session)) -> list[Run]:
    return (
        await session.execute(select(Run).order_by(Run.created_at.desc()))
    ).scalars().all()


@router.get("/runs/{run_id}")
async def get_run(run_id: str, session: AsyncSession = Depends(get_session)) -> Run:
    run = await session.get(Run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    return run


@router.get("/runs/{run_id}/report")
async def get_report(run_id: str, session: AsyncSession = Depends(get_session)) -> dict:
    report = (
        await session.execute(select(Report).where(Report.run_id == run_id))
    ).scalars().first()
    if report is None:
        raise HTTPException(status_code=404, detail="report not ready")
    return {"run_id": run_id, "markdown": report.markdown, "created_at": report.created_at}


@router.get("/runs/{run_id}/findings")
async def get_findings(run_id: str, session: AsyncSession = Depends(get_session)) -> dict:
    findings = (
        await session.execute(select(Finding).where(Finding.run_id == run_id))
    ).scalars().all()
    news = (
        await session.execute(select(NewsSignal).where(NewsSignal.run_id == run_id))
    ).scalars().all()
    return {"run_id": run_id, "findings": findings, "news": news}
