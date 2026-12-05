import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlmodel import SQLModel, select

from app.db import get_session
from app.deps import get_memory_store
from app.main import app
from app.memory.store import MemoryStore
from app.models import CapabilityProfile, Company, Finding, FindingType, Report


@pytest.fixture
async def maker(tmp_path):
    url = f"sqlite+aiosqlite:///{(tmp_path / 'api.db').as_posix()}"
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    sm = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    yield sm
    await engine.dispose()


@pytest.fixture
def client(maker, monkeypatch):
    store = MemoryStore(collection_name=f"api_{uuid.uuid4().hex}")

    async def override_session():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_memory_store] = lambda: store
    # Never launch a real background agent run in these tests.
    monkeypatch.setattr("app.routers.runs.launch_comparison", lambda *a, **k: None)
    try:
        yield TestClient(app), maker, store
    finally:
        app.dependency_overrides.clear()


def test_create_company_seeds_profile_and_memory(client):
    c, maker, store = client
    resp = c.post(
        "/companies",
        json={"name": "MyCo", "capability_doc": "We do realtime analytics and dashboards.", "domain": "myco.com"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["name"] == "MyCo"
    assert body["profile_id"]
    assert store.count() == 1  # capability_profile seeded into memory


async def test_create_run_validates_and_launches(client):
    c, maker, store = client
    # Seed a baseline company.
    async with maker() as s:
        s.add(Company(id="co1", name="MyCo"))
        await s.commit()

    # Too many competitors -> 422.
    bad = c.post("/runs", json={"baseline_company_id": "co1", "competitors": ["a", "b", "c", "d"]})
    assert bad.status_code == 422
    # None -> 422.
    none = c.post("/runs", json={"baseline_company_id": "co1", "competitors": []})
    assert none.status_code == 422

    # Valid -> 202, run row created pending.
    ok = c.post("/runs", json={"baseline_company_id": "co1", "competitors": ["Acme", "Globex"]})
    assert ok.status_code == 202
    data = ok.json()
    assert data["status"] in ("pending", "RunStatus.pending", "pending")
    assert data["competitors"] == ["Acme", "Globex"]

    # Unknown baseline -> 404.
    missing = c.post("/runs", json={"baseline_company_id": "nope", "competitors": ["Acme"]})
    assert missing.status_code == 404


async def test_report_and_findings_endpoints(client):
    c, maker, store = client
    async with maker() as s:
        s.add(Company(id="co1", name="MyCo"))
        from app.models import Run

        s.add(Run(id="r1", baseline_company_id="co1", competitor_names=["Acme"]))
        await s.commit()

    # No report yet -> 404.
    assert c.get("/runs/r1/report").status_code == 404

    # Seed report + a finding.
    async with maker() as s:
        s.add(Report(run_id="r1", markdown="# Report\nOverlaps..."))
        s.add(Finding(run_id="r1", type=FindingType.whitespace, statement="No offline sync", evidence=["https://x"]))
        await s.commit()

    rep = c.get("/runs/r1/report")
    assert rep.status_code == 200
    assert "Report" in rep.json()["markdown"]

    fnd = c.get("/runs/r1/findings")
    assert fnd.status_code == 200
    body = fnd.json()
    assert len(body["findings"]) == 1
    assert body["findings"][0]["type"] == "whitespace"
