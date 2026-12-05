import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlmodel import SQLModel, select

from app.agents.harness import HarnessEvent, HarnessResult
from app.guardrails.engine import GuardrailEvent as GREvent
from app.models import Company, CompanyRole, GuardrailEvent, Run, RunStatus, Span
from app.observability.events import EventBus, sse_format
from app.observability.tracing import RunTracer


@pytest.fixture
async def maker(tmp_path):
    url = f"sqlite+aiosqlite:///{(tmp_path / 'obs.db').as_posix()}"
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    sm = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    # Seed a baseline company + run row.
    async with sm() as s:
        co = Company(id="co1", name="MyCo", role=CompanyRole.baseline)
        run = Run(id="r1", baseline_company_id="co1", competitor_names=["Acme"], status=RunStatus.running)
        s.add(co)
        s.add(run)
        await s.commit()
    yield sm
    await engine.dispose()


# --------------------------------------------------------------------------- #
# Event bus + SSE
# --------------------------------------------------------------------------- #
async def test_event_bus_pubsub_and_sentinel():
    b = EventBus()
    q = b.subscribe("r")
    await b.publish("r", {"x": 1})
    assert await q.get() == {"x": 1}
    await b.close("r")
    assert await q.get() is None
    b.unsubscribe("r", q)
    assert b.subscriber_count("r") == 0


async def test_sse_format_yields_open_message_done_and_unsubscribes():
    b = EventBus()
    q = b.subscribe("r")
    await b.publish("r", {"a": 1})
    await b.close("r")
    items = [x async for x in sse_format(q, "r", b)]
    assert items[0]["event"] == "open"
    assert any(i["event"] == "message" and '"a": 1' in i["data"] for i in items)
    assert items[-1]["event"] == "done"
    assert b.subscriber_count("r") == 0  # cleaned up in finally


# --------------------------------------------------------------------------- #
# RunTracer
# --------------------------------------------------------------------------- #
async def test_run_tracer_persists_spans_guardrails_and_publishes(maker):
    b = EventBus()
    q = b.subscribe("r1")
    tracer = RunTracer("r1", session_maker=maker, event_bus=b, langfuse=None)

    await tracer.handle_harness_event(
        HarnessEvent("tool_use", name="WebSearch", data={"input": {"query": "x"}, "id": "t1"})
    )
    await tracer.handle_harness_event(
        HarnessEvent("text", data={"text": "subagent output"}, parent_tool_use_id="task1")
    )
    await tracer.handle_guardrail_event(
        GREvent(check="domain_policy", stage="tool", passed=False, detail="blocked evil.com")
    )

    # Three payloads were published live.
    payloads = [await q.get() for _ in range(3)]
    assert payloads[0]["category"] == "trace" and payloads[0]["kind"] == "tool_use"
    assert payloads[1]["parent"] == "task1"
    assert payloads[2]["category"] == "guardrail" and payloads[2]["passed"] is False

    # Rows persisted.
    async with maker() as s:
        spans = (await s.execute(select(Span).where(Span.run_id == "r1"))).scalars().all()
        grs = (await s.execute(select(GuardrailEvent).where(GuardrailEvent.run_id == "r1"))).scalars().all()
    assert len(spans) == 2
    assert {sp.name for sp in spans} == {"WebSearch", "subagent_text"}
    assert len(grs) == 1 and grs[0].passed is False

    # Finalize rolls up onto the Run and closes the stream.
    await tracer.finalize(HarnessResult(total_cost_usd=0.5, duration_ms=1234, is_error=False))
    assert await q.get() is None  # sentinel
    async with maker() as s:
        run = await s.get(Run, "r1")
    assert run.status == RunStatus.completed
    assert run.total_cost_usd == 0.5
    assert run.latency_ms == 1234
    assert run.completed_at is not None


async def test_run_tracer_finalize_marks_failed_on_error(maker):
    tracer = RunTracer("r1", session_maker=maker, event_bus=EventBus())
    await tracer.finalize(HarnessResult(is_error=True, errors=["boom"]))
    async with maker() as s:
        run = await s.get(Run, "r1")
    assert run.status == RunStatus.failed
    assert run.error == "boom"


# --------------------------------------------------------------------------- #
# Traces endpoint
# --------------------------------------------------------------------------- #
async def test_traces_endpoint_returns_persisted_rows(maker):
    # Seed spans + a guardrail event for run r1.
    async with maker() as s:
        s.add(Span(run_id="r1", type="tool", name="WebSearch"))
        s.add(Span(run_id="r1", type="run", name="result", output_summary="done"))
        s.add(GuardrailEvent(run_id="r1", check="content_scan", stage="output", passed=False, detail="injection"))
        await s.commit()

    from app.db import get_session
    from app.main import app

    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    try:
        client = TestClient(app)
        resp = client.get("/runs/r1/traces")
        assert resp.status_code == 200
        body = resp.json()
        assert body["run_id"] == "r1"
        assert body["span_count"] == 2
        assert body["guardrail_violations"] == 1
        names = {sp["name"] for sp in body["spans"]}
        assert {"WebSearch", "result"} <= names
    finally:
        app.dependency_overrides.clear()
