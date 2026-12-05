import uuid
from types import SimpleNamespace as NS

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlmodel import SQLModel, select

from app.comparison_service import run_comparison
from app.memory.store import MemoryStore
from app.models import Company, CompanyRole, Finding, NewsSignal, Report, Run, RunStatus, Source
from app.observability.events import EventBus

REPORT = """## Capability overlaps
- SQL analytics overlap (https://acme.com/sql).

## Whitespace & opportunities
- No offline-first sync (https://acme.com/docs).

## Market position
Acme is an enterprise warehouse (https://acme.com).

## News signals
- Acme raised a round (https://news.example/acme).
"""


def scripted(markdown):
    async def _q(*, prompt, options, **kwargs):  # noqa: ARG001
        yield NS(subtype="init", data={})
        yield NS(
            content=[NS(id="t1", name="WebSearch", input={"query": "acme"})],
            model="m",
            parent_tool_use_id=None,
        )
        yield NS(content=[NS(text="dossier text")], model="m", parent_tool_use_id="task1")
        yield NS(
            subtype="success",
            num_turns=3,
            total_cost_usd=0.2,
            duration_ms=500,
            is_error=False,
            result=markdown,
            session_id="s",
            errors=None,
        )

    return _q


@pytest.fixture
async def maker(tmp_path):
    url = f"sqlite+aiosqlite:///{(tmp_path / 'svc.db').as_posix()}"
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    sm = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with sm() as s:
        s.add(Company(id="co1", name="MyCo", role=CompanyRole.baseline))
        s.add(Run(id="r1", baseline_company_id="co1", competitor_names=["Acme"], status=RunStatus.pending))
        await s.commit()
    yield sm
    await engine.dispose()


async def test_run_comparison_persists_report_findings_and_completes(maker):
    store = MemoryStore(collection_name=f"svc_{uuid.uuid4().hex}")
    result = await run_comparison(
        "r1",
        "MyCo",
        ["Acme"],
        store=store,
        session_maker=maker,
        event_bus=EventBus(),
        baseline_doc="MyCo does realtime analytics.",
        query_fn=scripted(REPORT),
        langfuse=None,
    )

    assert result is not None
    assert result.text == REPORT
    assert result.total_cost_usd == 0.2

    async with maker() as s:
        report = (await s.execute(select(Report).where(Report.run_id == "r1"))).scalars().first()
        findings = (await s.execute(select(Finding).where(Finding.run_id == "r1"))).scalars().all()
        news = (await s.execute(select(NewsSignal).where(NewsSignal.run_id == "r1"))).scalars().all()
        sources = (await s.execute(select(Source).where(Source.run_id == "r1"))).scalars().all()
        run = await s.get(Run, "r1")

    assert report is not None and report.markdown == REPORT
    types = {f.type.value for f in findings}
    assert {"overlap", "whitespace", "position"} <= types
    assert len(news) == 1
    assert len(sources) >= 3
    assert run.status == RunStatus.completed
    assert run.total_cost_usd == 0.2
    assert run.completed_at is not None
