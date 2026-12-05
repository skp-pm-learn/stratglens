import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlmodel import SQLModel

from app.db import get_session
from app.deps import get_memory_store
from app.main import app
from app.memory.store import MemoryStore
from app.models import GuardrailEvent


@pytest.fixture
async def maker(tmp_path):
    url = f"sqlite+aiosqlite:///{(tmp_path / 'p7.db').as_posix()}"
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    sm = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    yield sm
    await engine.dispose()


def test_ui_is_served():
    client = TestClient(app)
    resp = client.get("/ui/")
    assert resp.status_code == 200
    assert "StratGlens" in resp.text


def test_memory_endpoints():
    store = MemoryStore(collection_name=f"p7_{uuid.uuid4().hex}")
    store.write("competitor_dossier", "Acme", "Acme offers a cloud data warehouse with SQL analytics.")
    app.dependency_overrides[get_memory_store] = lambda: store
    try:
        client = TestClient(app)
        stats = client.get("/memory/stats")
        assert stats.status_code == 200 and stats.json()["count"] == 1
        res = client.get("/memory/search", params={"q": "data warehouse analytics", "k": 3})
        assert res.status_code == 200
        hits = res.json()["hits"]
        assert hits and hits[0]["key"] == "Acme"
    finally:
        app.dependency_overrides.clear()


async def test_guardrails_endpoint(maker):
    async with maker() as s:
        s.add(GuardrailEvent(run_id="r1", check="domain_policy", stage="tool", passed=False, detail="blocked"))
        s.add(GuardrailEvent(run_id="r1", check="content_scan", stage="output", passed=True))
        await s.commit()

    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    try:
        client = TestClient(app)
        resp = client.get("/runs/r1/guardrails")
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["events"]) == 2
        assert body["violations"] == 1
    finally:
        app.dependency_overrides.clear()
