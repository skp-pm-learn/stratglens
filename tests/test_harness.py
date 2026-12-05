"""Harness tests with a fully mocked SDK stream — no network, no Claude CLI."""

import uuid
from types import SimpleNamespace as NS

from app.agents.harness import (
    build_options,
    compose_comparison_prompt,
    run_agent,
)
from app.agents.subagents import WEB_FETCH, WEB_SEARCH
from app.agents.tools import TOOL_MEMORY_SEARCH, TOOL_MEMORY_WRITE
from app.memory.store import MemoryStore


def make_store() -> MemoryStore:
    return MemoryStore(collection_name=f"harness_{uuid.uuid4().hex}")


def scripted_stream():
    """A fake query_fn returning a canned agent run."""

    async def _query(*, prompt, options, **kwargs):  # noqa: ARG001
        # system init
        yield NS(subtype="init", data={"tools": ["WebSearch", "Task"]})
        # orchestrator calls a tool
        yield NS(
            content=[NS(id="tu1", name=TOOL_MEMORY_SEARCH, input={"query": "baseline"})],
            model="claude-opus-5-5",
            parent_tool_use_id=None,
        )
        # a subagent emits text (has a parent tool-use id)
        yield NS(
            content=[NS(text="Acme dossier: cloud warehouse (https://acme.com)")],
            model="claude-sonnet-5-5",
            parent_tool_use_id="task-acme",
        )
        # top-level assistant text (part of the final answer)
        yield NS(
            content=[NS(text="Interim note.")],
            model="claude-opus-5-5",
            parent_tool_use_id=None,
        )
        # result message with the authoritative final text + rollups
        yield NS(
            subtype="success",
            num_turns=7,
            total_cost_usd=0.1234,
            duration_ms=4200,
            is_error=False,
            result="FINAL REPORT TEXT",
            session_id="sess-1",
            errors=None,
        )

    return _query


async def test_run_agent_translates_stream_and_rollups():
    seen = []

    async def sink(ev):
        seen.append(ev)

    result = await run_agent(
        "compare things",
        options=NS(),  # options object is opaque to the mock
        query_fn=scripted_stream(),
        on_event=sink,
    )

    assert result.text == "FINAL REPORT TEXT"  # result.result preferred over stray text
    assert result.total_cost_usd == 0.1234
    assert result.num_turns == 7
    assert result.duration_ms == 4200
    assert result.is_error is False
    assert result.session_id == "sess-1"

    kinds = [e.kind for e in result.events]
    assert "system" in kinds
    assert "tool_use" in kinds
    assert "result" in kinds
    # on_event received every event
    assert len(seen) == len(result.events)

    tool_use = next(e for e in result.events if e.kind == "tool_use")
    assert tool_use.name == TOOL_MEMORY_SEARCH
    assert tool_use.data["id"] == "tu1"

    subagent_text = next(
        e for e in result.events if e.kind == "text" and e.parent_tool_use_id == "task-acme"
    )
    assert "Acme dossier" in subagent_text.data["text"]


async def test_run_agent_falls_back_to_toplevel_text_without_result_field():
    async def _query(*, prompt, options, **kwargs):  # noqa: ARG001
        yield NS(content=[NS(text="Part one.")], model="m", parent_tool_use_id=None)
        yield NS(content=[NS(text="Part two.")], model="m", parent_tool_use_id=None)
        yield NS(
            subtype="success",
            num_turns=1,
            total_cost_usd=0.0,
            duration_ms=10,
            is_error=False,
            result=None,
            session_id="s",
            errors=None,
        )

    result = await run_agent("x", options=NS(), query_fn=_query)
    assert result.text == "Part one.\nPart two."


def test_build_options_wires_subagents_tools_and_memory_server():
    store = make_store()
    opts = build_options(store=store, model="claude-opus-5-5")

    assert opts.model == "claude-opus-5-5"
    assert set(opts.agents.keys()) == {
        "baseline-profiler",
        "competitor-researcher",
        "news-analyst",
        "comparison-analyst",
        "report-synthesizer",
    }
    assert "memory" in opts.mcp_servers
    for t in ("Task", WEB_SEARCH, WEB_FETCH, TOOL_MEMORY_WRITE, TOOL_MEMORY_SEARCH):
        assert t in opts.allowed_tools
    assert opts.skills == "all"
    assert opts.setting_sources == ["project"]


def test_build_options_attaches_guardrail_hooks():
    from app.guardrails import GuardrailConfig, GuardrailEngine

    store = make_store()
    engine = GuardrailEngine(GuardrailConfig())
    opts = build_options(store=store, guardrails=engine)
    assert opts.hooks is not None
    assert set(opts.hooks.keys()) == {"UserPromptSubmit", "PreToolUse", "PostToolUse", "Stop"}


def test_compose_comparison_prompt_mentions_competitors():
    prompt = compose_comparison_prompt("MyCo", ["Acme", "Globex"], baseline_profile_text=None)
    assert "MyCo" in prompt
    assert "Acme" in prompt and "Globex" in prompt
    assert "capability_profile" in prompt
