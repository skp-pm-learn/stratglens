import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlmodel import SQLModel, select

from app import models  # noqa: F401  (registers tables)
from app.models import Company, CompanyRole, Finding, FindingType, Run, RunStatus


@pytest.fixture
async def session(tmp_path):
    url = f"sqlite+aiosqlite:///{(tmp_path / 'test.db').as_posix()}"
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with maker() as s:
        yield s
    await engine.dispose()


async def test_create_company_and_run(session: AsyncSession):
    baseline = Company(name="MyCo", role=CompanyRole.baseline, domain="myco.com")
    session.add(baseline)
    await session.commit()

    run = Run(
        baseline_company_id=baseline.id,
        competitor_names=["Acme", "Globex"],
        status=RunStatus.pending,
    )
    session.add(run)
    await session.commit()

    fetched = (await session.execute(select(Run))).scalars().first()
    assert fetched is not None
    assert fetched.competitor_names == ["Acme", "Globex"]  # JSON column round-trips
    assert fetched.status == RunStatus.pending


async def test_finding_evidence_json(session: AsyncSession):
    baseline = Company(name="MyCo", role=CompanyRole.baseline)
    session.add(baseline)
    await session.commit()
    run = Run(baseline_company_id=baseline.id, competitor_names=["Acme"])
    session.add(run)
    await session.commit()

    finding = Finding(
        run_id=run.id,
        type=FindingType.whitespace,
        competitor="Acme",
        statement="No offline-first mobile sync.",
        evidence=["https://acme.com/docs", "https://news.example/acme"],
        confidence=0.72,
    )
    session.add(finding)
    await session.commit()

    got = (await session.execute(select(Finding))).scalars().first()
    assert got.type == FindingType.whitespace
    assert len(got.evidence) == 2
    assert got.confidence == 0.72
