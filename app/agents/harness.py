"""The StratGlens agentic harness.

Wraps ``claude_agent_sdk.query`` with the orchestrator + subagents + memory
tools + Skills, consumes the message stream, and translates it into a flat list
of :class:`HarnessEvent` plus a :class:`HarnessResult`. The stream translation
uses attribute duck-typing so unit tests can feed plain stand-in objects without
constructing real SDK message dataclasses, and so it survives SDK field churn.
"""

from __future__ import annotations

from collections.abc import AsyncIterable, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from claude_agent_sdk import ClaudeAgentOptions

from app.agents.prompts import ORCHESTRATOR_SYSTEM
from app.agents.subagents import WEB_FETCH, WEB_SEARCH, build_subagents
from app.agents.tools import (
    MEMORY_SERVER_NAME,
    TOOL_MEMORY_SEARCH,
    TOOL_MEMORY_WRITE,
    build_memory_server,
)
from app.config import ROOT_DIR, settings
from app.memory.store import MemoryStore

QueryFn = Callable[..., AsyncIterable[Any]]
EventSink = Callable[["HarnessEvent"], Awaitable[None]]


@dataclass
class HarnessEvent:
    kind: str  # text | thinking | tool_use | tool_result | system | result | unknown
    name: str | None = None
    data: dict[str, Any] = field(default_factory=dict)
    parent_tool_use_id: str | None = None  # set => emitted by a subagent


@dataclass
class HarnessResult:
    text: str = ""
    events: list[HarnessEvent] = field(default_factory=list)
    total_cost_usd: float = 0.0
    total_tokens: int = 0
    num_turns: int = 0
    duration_ms: int | None = None
    is_error: bool = False
    session_id: str | None = None
    errors: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# Options
# --------------------------------------------------------------------------- #
def build_options(
    *,
    store: MemoryStore,
    system_prompt: str = ORCHESTRATOR_SYSTEM,
    model: str | None = None,
    worker_model: str | None = None,
    synthesis_model: str | None = None,
    hooks: dict[str, Any] | None = None,
    guardrails: Any = None,
    can_use_tool: Callable[..., Any] | None = None,
    permission_mode: str = "bypassPermissions",
    max_turns: int | None = None,
    max_budget_usd: float | None = None,
    cwd: Any = ROOT_DIR,
    extra_allowed_tools: list[str] | None = None,
) -> ClaudeAgentOptions:
    """Assemble the ClaudeAgentOptions for a comparison run."""
    memory_server = build_memory_server(store)
    agents = build_subagents(worker_model, synthesis_model)

    allowed = [
        "Task",  # lets the orchestrator invoke subagents
        WEB_SEARCH,
        WEB_FETCH,
        TOOL_MEMORY_WRITE,
        TOOL_MEMORY_SEARCH,
    ]
    if extra_allowed_tools:
        allowed.extend(extra_allowed_tools)

    env: dict[str, str] = {}
    if settings.anthropic_api_key:
        env["ANTHROPIC_API_KEY"] = settings.anthropic_api_key

    # Claude Code native OpenTelemetry (Layer A). The SDK merges this env over
    # the parent process environment, so these reach the CLI subprocess and it
    # emits token/cost/tool metrics + events to the configured exporter.
    if settings.otel_enabled:
        env["CLAUDE_CODE_ENABLE_TELEMETRY"] = "1"
        env["OTEL_METRICS_EXPORTER"] = settings.otel_metrics_exporter
        env["OTEL_LOGS_EXPORTER"] = settings.otel_logs_exporter
        env["OTEL_METRIC_EXPORT_INTERVAL"] = str(settings.otel_metric_export_interval_ms)
        # Console exporter needs no endpoint; otlp/others point at a collector.
        if settings.otel_metrics_exporter not in ("console",) and settings.otel_exporter_otlp_endpoint:
            env["OTEL_EXPORTER_OTLP_ENDPOINT"] = settings.otel_exporter_otlp_endpoint
            env["OTEL_EXPORTER_OTLP_PROTOCOL"] = settings.otel_exporter_otlp_protocol

    options = ClaudeAgentOptions(
        model=model or settings.orchestrator_model,
        system_prompt=system_prompt,
        agents=agents,
        mcp_servers={MEMORY_SERVER_NAME: memory_server},
        allowed_tools=allowed,
        setting_sources=["project"],  # load .claude/skills from cwd
        skills="all",
        cwd=str(cwd),
        permission_mode=permission_mode,  # headless; guardrails enforce via hooks
        max_turns=max_turns,
        max_budget_usd=(
            max_budget_usd if max_budget_usd is not None else settings.max_usd_per_run
        ),
        include_hook_events=True,
        env=env,
    )
    # A GuardrailEngine supplies the hooks unless explicit hooks are given.
    if hooks is None and guardrails is not None:
        hooks = guardrails.build_hooks()
    if hooks is not None:
        options.hooks = hooks
    if can_use_tool is not None:
        options.can_use_tool = can_use_tool
    return options


def compose_comparison_prompt(
    baseline_name: str,
    competitors: list[str],
    baseline_profile_text: str | None = None,
) -> str:
    comp = ", ".join(competitors)
    parts = [
        f"Compare the baseline company '{baseline_name}' against these "
        f"competitors: {comp}."
    ]
    if baseline_profile_text:
        parts.append(
            "The baseline capability profile should be in memory "
            '(kind="capability_profile"). If you cannot find it, use this '
            "document text as the baseline:\n\n" + baseline_profile_text
        )
    else:
        parts.append(
            'Recall the baseline capability profile from memory '
            '(kind="capability_profile").'
        )
    parts.append(
        "Research each competitor and recent news, synthesize overlaps, "
        "whitespace, and market position, then write the full cited report."
    )
    return "\n\n".join(parts)


# --------------------------------------------------------------------------- #
# Stream translation
# --------------------------------------------------------------------------- #
def _translate_block(block: Any, parent: str | None) -> HarnessEvent | None:
    if hasattr(block, "thinking"):
        return HarnessEvent("thinking", data={"text": block.thinking}, parent_tool_use_id=parent)
    if hasattr(block, "name") and hasattr(block, "input"):
        return HarnessEvent(
            "tool_use",
            name=getattr(block, "name", None),
            data={"id": getattr(block, "id", None), "input": getattr(block, "input", {})},
            parent_tool_use_id=parent,
        )
    if hasattr(block, "tool_use_id"):
        return HarnessEvent(
            "tool_result",
            data={
                "tool_use_id": block.tool_use_id,
                "content": _summarize(getattr(block, "content", None)),
                "is_error": bool(getattr(block, "is_error", False)),
            },
            parent_tool_use_id=parent,
        )
    if hasattr(block, "text"):
        return HarnessEvent("text", data={"text": block.text}, parent_tool_use_id=parent)
    return None


_USAGE_TOKEN_KEYS = (
    "input_tokens",
    "output_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
)


def _sum_usage_tokens(usage: Any) -> int:
    """Total tokens across input/output/cache from a ResultMessage usage dict."""
    if not usage:
        return 0
    get = usage.get if isinstance(usage, dict) else lambda k, d=0: getattr(usage, k, d)
    total = 0
    for k in _USAGE_TOKEN_KEYS:
        try:
            total += int(get(k, 0) or 0)
        except (TypeError, ValueError):
            pass
    return total


def _translate_message(msg: Any) -> list[HarnessEvent]:
    # ResultMessage: carries the run-level rollups.
    if hasattr(msg, "num_turns") and hasattr(msg, "total_cost_usd"):
        return [
            HarnessEvent(
                "result",
                data={
                    "total_cost_usd": getattr(msg, "total_cost_usd", None) or 0.0,
                    "usage": getattr(msg, "usage", None) or {},
                    "num_turns": getattr(msg, "num_turns", 0),
                    "duration_ms": getattr(msg, "duration_ms", None),
                    "is_error": bool(getattr(msg, "is_error", False)),
                    "result": getattr(msg, "result", None),
                    "session_id": getattr(msg, "session_id", None),
                    "errors": getattr(msg, "errors", None) or [],
                },
            )
        ]
    # SystemMessage: init + lifecycle metadata.
    if hasattr(msg, "subtype") and hasattr(msg, "data") and not hasattr(msg, "content"):
        return [HarnessEvent("system", name=msg.subtype, data=dict(msg.data or {}))]
    # Assistant / User messages: unpack content blocks.
    content = getattr(msg, "content", None)
    if content is not None:
        parent = getattr(msg, "parent_tool_use_id", None)
        if isinstance(content, str):
            return [HarnessEvent("text", data={"text": content}, parent_tool_use_id=parent)]
        out: list[HarnessEvent] = []
        for block in content:
            ev = _translate_block(block, parent)
            if ev is not None:
                out.append(ev)
        return out
    return [HarnessEvent("unknown", data={"repr": repr(msg)[:200]})]


def _summarize(content: Any, limit: int = 500) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content[:limit]
    if isinstance(content, list):
        texts = []
        for item in content:
            if isinstance(item, dict):
                texts.append(str(item.get("text", item)))
            else:
                texts.append(str(item))
        return "\n".join(texts)[:limit]
    return str(content)[:limit]


async def run_agent(
    prompt: str,
    options: ClaudeAgentOptions,
    *,
    query_fn: QueryFn | None = None,
    on_event: EventSink | None = None,
) -> HarnessResult:
    """Run the harness to completion, returning a structured result.

    ``query_fn`` defaults to ``claude_agent_sdk.query``; inject a fake in tests.
    ``on_event`` is awaited for every event (used later for the SSE/trace sink).
    """
    if query_fn is None:
        from claude_agent_sdk import query as query_fn  # lazy: needs CLI at call time

    result = HarnessResult()
    top_level_text: list[str] = []
    final_result_text: str | None = None

    async for msg in query_fn(prompt=prompt, options=options):
        for ev in _translate_message(msg):
            result.events.append(ev)
            if on_event is not None:
                await on_event(ev)
            if ev.kind == "text" and ev.parent_tool_use_id is None:
                top_level_text.append(ev.data.get("text", ""))
            elif ev.kind == "result":
                result.total_cost_usd = ev.data.get("total_cost_usd", 0.0) or 0.0
                result.total_tokens = _sum_usage_tokens(ev.data.get("usage"))
                result.num_turns = ev.data.get("num_turns", 0) or 0
                result.duration_ms = ev.data.get("duration_ms")
                result.is_error = bool(ev.data.get("is_error"))
                result.session_id = ev.data.get("session_id")
                result.errors = list(ev.data.get("errors") or [])
                final_result_text = ev.data.get("result")

    result.text = final_result_text or "\n".join(t for t in top_level_text if t).strip()
    return result
