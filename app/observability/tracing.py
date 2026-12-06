"""Tracing: a SQLite trace sink + an optional Langfuse exporter.

``RunTracer`` consumes the harness ``on_event`` stream and the guardrail event
sink, persists each as a ``Span`` / ``GuardrailEvent`` row, publishes a
JSON-serializable payload to the live event bus, and (when configured) mirrors
the event to Langfuse. ``finalize`` rolls run-level totals up onto the ``Run``
row and closes the stream.

Langfuse 5.x is OTel-based; the integration is best-effort and fully disabled
unless ``langfuse_enabled`` + keys are set, so the default/test path is a no-op.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from app.config import settings
from app.db import async_session_maker
from app.models import GuardrailEvent, Run, RunStatus, Span, SpanType
from app.observability.events import EventBus, bus

logger = logging.getLogger("stratglens.tracing")


def _short(text: str | None, limit: int = 600) -> str | None:
    if text is None:
        return None
    text = str(text)
    return text if len(text) <= limit else text[:limit] + "…"


# --------------------------------------------------------------------------- #
# Langfuse (optional, best-effort)
# --------------------------------------------------------------------------- #
class LangfuseTracer:
    def __init__(self) -> None:
        self.enabled = False
        self.client = None
        self.trace_id: str | None = None
        if not settings.langfuse_enabled:
            return
        if not (settings.langfuse_public_key and settings.langfuse_secret_key):
            logger.warning("Langfuse enabled but keys missing; tracing disabled.")
            return
        try:
            from langfuse import Langfuse

            self.client = Langfuse(
                public_key=settings.langfuse_public_key,
                secret_key=settings.langfuse_secret_key,
                host=settings.langfuse_host,
            )
            self.enabled = True
        except Exception as exc:  # pragma: no cover - env-dependent
            logger.warning("Langfuse init failed (%s); tracing disabled.", exc)
            self.enabled = False

    def _disable(self, exc: Exception) -> None:  # pragma: no cover
        logger.warning("Langfuse error (%s); disabling for this run.", exc)
        self.enabled = False

    def start_run(self, run_id: str, name: str, metadata: dict | None = None) -> None:
        if not self.enabled:
            return
        try:  # pragma: no cover - needs a live Langfuse
            self.trace_id = self.client.create_trace_id(seed=run_id)
            self.client.start_observation(
                trace_context={"trace_id": self.trace_id},
                name=name,
                as_type="agent",
                input=metadata,
            ).end()
        except Exception as exc:
            self._disable(exc)

    def event(self, name, input=None, output=None, metadata=None, level=None) -> None:
        if not self.enabled:
            return
        try:  # pragma: no cover - needs a live Langfuse
            ctx = {"trace_id": self.trace_id} if self.trace_id else None
            self.client.create_event(
                trace_context=ctx,
                name=name,
                input=input,
                output=output,
                metadata=metadata,
                level=level or "DEFAULT",
            )
        except Exception as exc:
            self._disable(exc)

    def end_run(self) -> None:
        if not self.enabled:
            return
        try:  # pragma: no cover
            self.client.flush()
        except Exception as exc:
            self._disable(exc)


def make_langfuse_tracer() -> LangfuseTracer:
    return LangfuseTracer()


# --------------------------------------------------------------------------- #
# Span mapping
# --------------------------------------------------------------------------- #
def _map_event(ev) -> tuple[SpanType | None, str, str | None, str | None, float]:
    """(span_type, name, input_summary, output_summary, cost_usd)."""
    k = ev.kind
    d = ev.data or {}
    if k == "tool_use":
        return SpanType.tool, ev.name or "tool", _short(json.dumps(d.get("input", {}), default=str)), None, 0.0
    if k == "tool_result":
        return SpanType.tool, "tool_result", None, _short(str(d.get("content", ""))), 0.0
    if k == "text":
        if ev.parent_tool_use_id:
            return SpanType.subagent, "subagent_text", None, _short(d.get("text", "")), 0.0
        return SpanType.llm, "assistant_text", None, _short(d.get("text", "")), 0.0
    if k == "thinking":
        return SpanType.llm, "thinking", None, _short(d.get("text", "")), 0.0
    if k == "system":
        return SpanType.run, ev.name or "system", _short(str(d)), None, 0.0
    if k == "result":
        return SpanType.run, "result", None, _short(str(d.get("result", ""))), float(d.get("total_cost_usd") or 0.0)
    return None, k, None, None, 0.0


class RunTracer:
    def __init__(
        self,
        run_id: str,
        session_maker=async_session_maker,
        event_bus: EventBus = bus,
        langfuse: LangfuseTracer | None = None,
    ) -> None:
        self.run_id = run_id
        self.session_maker = session_maker
        self.bus = event_bus
        self.langfuse = langfuse
        self._seq = 0

    # -- harness events --------------------------------------------------- #
    async def handle_harness_event(self, ev) -> None:
        self._seq += 1
        seq = self._seq
        span_type, name, inp, outp, cost = _map_event(ev)

        if span_type is not None:
            async with self.session_maker() as s:
                s.add(
                    Span(
                        run_id=self.run_id,
                        parent_id=ev.parent_tool_use_id,
                        type=span_type,
                        name=name,
                        input_summary=inp,
                        output_summary=outp,
                        cost_usd=cost,
                    )
                )
                await s.commit()

        payload = {
            "category": "trace",
            "seq": seq,
            "kind": ev.kind,
            "name": name,
            "parent": ev.parent_tool_use_id,
            "input": inp,
            "output": outp,
        }
        await self.bus.publish(self.run_id, payload)
        if self.langfuse is not None:
            self.langfuse.event(
                name=f"{ev.kind}:{name}",
                input=inp,
                output=outp,
                metadata={"parent": ev.parent_tool_use_id},
            )

    # -- guardrail events ------------------------------------------------- #
    async def handle_guardrail_event(self, ev) -> None:
        self._seq += 1
        seq = self._seq
        async with self.session_maker() as s:
            s.add(
                GuardrailEvent(
                    run_id=self.run_id,
                    check=ev.check,
                    stage=ev.stage,
                    passed=ev.passed,
                    detail=ev.detail,
                )
            )
            await s.commit()

        payload = {
            "category": "guardrail",
            "seq": seq,
            "check": ev.check,
            "stage": ev.stage,
            "passed": ev.passed,
            "detail": ev.detail,
        }
        await self.bus.publish(self.run_id, payload)
        if self.langfuse is not None:
            self.langfuse.event(
                name=f"guardrail:{ev.check}",
                metadata={"stage": ev.stage, "passed": ev.passed, "detail": ev.detail},
                level="DEFAULT" if ev.passed else "WARNING",
            )

    # -- lifecycle -------------------------------------------------------- #
    def start(self, name: str = "stratglens-run", metadata: dict | None = None) -> None:
        if self.langfuse is not None:
            self.langfuse.start_run(self.run_id, name, metadata)

    async def finalize(self, result, error: str | None = None) -> None:
        async with self.session_maker() as s:
            run = await s.get(Run, self.run_id)
            if run is not None:
                failed = bool(error) or bool(getattr(result, "is_error", False))
                run.status = RunStatus.failed if failed else RunStatus.completed
                run.total_cost_usd = getattr(result, "total_cost_usd", 0.0) or 0.0
                run.total_tokens = int(getattr(result, "total_tokens", 0) or 0)
                run.latency_ms = getattr(result, "duration_ms", None)
                errs = getattr(result, "errors", None) or []
                run.error = error or (errs[0] if errs else None)
                run.completed_at = datetime.now(timezone.utc)
                s.add(run)
                await s.commit()
        if self.langfuse is not None:
            self.langfuse.end_run()
        await self.bus.close(self.run_id)
