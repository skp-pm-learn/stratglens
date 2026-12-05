"""Run orchestration: tie the harness, guardrails, and tracer together behind a
single ``run_comparison`` coroutine, and a fire-and-forget ``launch_comparison``
for the API to kick off a run in the background.
"""

from __future__ import annotations

import asyncio
import logging

from app.agents.harness import (
    HarnessResult,
    build_options,
    compose_comparison_prompt,
    run_agent,
)
from app.comparison import parse_report
from app.db import async_session_maker
from app.guardrails import GuardrailConfig, GuardrailEngine
from app.memory.store import MemoryStore
from app.models import Finding, FindingType, NewsSignal, Report, Run, RunStatus, Source
from app.observability.events import EventBus, bus
from app.observability.tracing import RunTracer, make_langfuse_tracer

logger = logging.getLogger("stratglens.run")


async def run_comparison(
    run_id: str,
    baseline_name: str,
    competitors: list[str],
    *,
    store: MemoryStore,
    session_maker=async_session_maker,
    event_bus: EventBus = bus,
    baseline_doc: str | None = None,
    query_fn=None,
    langfuse=None,
) -> HarnessResult | None:
    """Execute one comparison run end to end, persisting its results.

    Returns the HarnessResult, or None if the run failed before producing one.
    """
    engine = GuardrailEngine(GuardrailConfig.from_settings())
    tracer = RunTracer(run_id, session_maker, event_bus, langfuse)
    engine.on_event = tracer.handle_guardrail_event
    tracer.start(name=f"compare:{baseline_name}", metadata={"competitors": competitors})

    await _set_status(session_maker, run_id, RunStatus.running)

    options = build_options(store=store, guardrails=engine)
    prompt = compose_comparison_prompt(baseline_name, competitors, baseline_doc)

    try:
        result = await run_agent(
            prompt, options, query_fn=query_fn, on_event=tracer.handle_harness_event
        )
    except Exception as exc:  # pragma: no cover - defensive
        logger.exception("run %s failed", run_id)
        await tracer.finalize(HarnessResult(is_error=True, errors=[str(exc)]), error=str(exc))
        return None

    await _persist_results(session_maker, run_id, result.text)
    await tracer.finalize(result)
    return result


async def _set_status(session_maker, run_id: str, status: RunStatus) -> None:
    async with session_maker() as s:
        run = await s.get(Run, run_id)
        if run is not None:
            run.status = status
            s.add(run)
            await s.commit()


async def _persist_results(session_maker, run_id: str, report_text: str) -> None:
    parsed = parse_report(report_text)
    async with session_maker() as s:
        s.add(Report(run_id=run_id, markdown=report_text or ""))
        for f in parsed.findings:
            s.add(
                Finding(
                    run_id=run_id,
                    type=FindingType(f["type"]),
                    statement=f["statement"],
                    evidence=f["evidence"],
                )
            )
        for n in parsed.news:
            s.add(NewsSignal(run_id=run_id, headline=n["headline"], url=n.get("url")))
        for url in parsed.sources:
            s.add(Source(run_id=run_id, url=url))
        await s.commit()


def launch_comparison(
    run_id: str,
    baseline_name: str,
    competitors: list[str],
    baseline_doc: str | None,
    store: MemoryStore,
) -> asyncio.Task:
    """Start a comparison run in the background and return its asyncio Task."""

    async def _runner() -> None:
        try:
            await run_comparison(
                run_id,
                baseline_name,
                competitors,
                store=store,
                baseline_doc=baseline_doc,
                langfuse=make_langfuse_tracer(),
            )
        except Exception:  # pragma: no cover - defensive
            logger.exception("background run %s crashed", run_id)

    return asyncio.create_task(_runner())
