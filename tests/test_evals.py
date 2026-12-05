import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlmodel import SQLModel, select

from app.db import get_session
from app.evals import metrics
from app.evals.metrics import MetricResult
from app.evals.runner import load_dataset, run_eval
from app.main import app
from app.models import EvalResult, EvalRun

GOOD = (
    "## Capability overlaps\n- Acme has analytics (https://a.com) (https://b.com).\n"
    "## Whitespace & opportunities\n- a gap.\n"
    "## Market position\nAcme leads (https://a.com).\n"
    "## News signals\n- news item (https://n.com).\n"
)
CASE = {"id": "c1", "competitors": ["Acme"], "expected_keywords": ["analytics"], "min_citations": 2}


# --------------------------------------------------------------------------- #
# Metrics
# --------------------------------------------------------------------------- #
def test_deterministic_metrics_on_good_report():
    assert metrics.citation_coverage(GOOD, CASE).passed  # 3 >= 2
    assert metrics.schema_validity(GOOD, CASE).passed
    assert metrics.competitor_coverage(GOOD, CASE).passed
    assert metrics.keyword_recall(GOOD, CASE).passed


def test_metrics_penalize_missing():
    bad = "Just a paragraph with no sections and https://only.com"
    assert metrics.schema_validity(bad, CASE).score < 1.0
    assert not metrics.citation_coverage(bad, CASE).passed  # 1 < 2
    cov = metrics.competitor_coverage(bad, CASE)
    assert not cov.passed and "Acme" in cov.detail["missing"]


# --------------------------------------------------------------------------- #
# Runner + regression
# --------------------------------------------------------------------------- #
@pytest.fixture
async def maker(tmp_path):
    url = f"sqlite+aiosqlite:///{(tmp_path / 'ev.db').as_posix()}"
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    sm = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    yield sm
    await engine.dispose()


def test_load_golden_dataset_structure():
    data = load_dataset("competitive_golden")
    assert data["name"] == "competitive_golden"
    assert len(data["cases"]) >= 2
    for c in data["cases"]:
        assert c["id"] and c["report"] and c["competitors"]


async def test_run_eval_persists_and_computes_regression(maker):
    dataset = {"name": "unit_ds", "cases": [dict(CASE, report=GOOD)]}

    async def fake_judge(report, case):
        return MetricResult("judge_groundedness", 0.9, True, {"reason": "ok"})

    summary = await run_eval(
        "unit_ds", dataset=dataset, judges=[fake_judge], session_maker=maker, label="first"
    )
    assert summary["num_cases"] == 1
    assert set(summary["metrics"]) == {
        "citation_coverage",
        "schema_validity",
        "competitor_coverage",
        "keyword_recall",
        "judge_groundedness",
    }
    assert summary["metrics"]["judge_groundedness"]["mean_score"] == 0.9
    # First run on this dataset -> no prior, regression all None.
    assert all(v is None for v in summary["regression"].values())

    async with maker() as s:
        runs = (await s.execute(select(EvalRun))).scalars().all()
        results = (await s.execute(select(EvalResult))).scalars().all()
    assert len(runs) == 1
    assert len(results) == 5  # 4 deterministic + 1 judge, one case

    # Second identical run -> regression deltas are 0.0.
    summary2 = await run_eval(
        "unit_ds", dataset=dataset, judges=[fake_judge], session_maker=maker, label="second"
    )
    assert summary2["regression"]["schema_validity"] == 0.0
    assert summary2["regression"]["judge_groundedness"] == 0.0


# --------------------------------------------------------------------------- #
# Endpoints
# --------------------------------------------------------------------------- #
async def test_evals_endpoints(maker, monkeypatch):
    # POST happy path with a stubbed runner (no DB writes from the run itself).
    async def fake_run_eval(dataset_name, **kwargs):
        return {"eval_run_id": "e1", "dataset": dataset_name, "metrics": {}, "regression": {}}

    monkeypatch.setattr("app.routers.evals.run_eval", fake_run_eval)

    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    try:
        client = TestClient(app)

        # Unknown dataset -> 404 (load_dataset raises before run).
        assert client.post("/evals/run", json={"dataset": "does-not-exist"}).status_code == 404

        # Known dataset -> 200 via stub.
        ok = client.post("/evals/run", json={"dataset": "competitive_golden"})
        assert ok.status_code == 200 and ok.json()["eval_run_id"] == "e1"

        # Seed an EvalRun + results and read them back.
        async with maker() as s:
            er = EvalRun(id="er1", dataset="competitive_golden", label="x")
            s.add(er)
            s.add(EvalResult(eval_run_id="er1", case_id="c1", metric="schema_validity", score=1.0, passed=True))
            await s.commit()

        listing = client.get("/evals")
        assert listing.status_code == 200 and any(e["id"] == "er1" for e in listing.json())

        detail = client.get("/evals/er1")
        assert detail.status_code == 200
        assert len(detail.json()["results"]) == 1
        assert client.get("/evals/nope").status_code == 404
    finally:
        app.dependency_overrides.clear()
