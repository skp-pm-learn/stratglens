"""Subagent definitions for the StratGlens harness.

Each maps to an :class:`AgentDefinition` the orchestrator can invoke via the
Task tool. Research subagents run on the cheaper worker model; synthesis
subagents run on the orchestrator model for quality.
"""

from __future__ import annotations

from claude_agent_sdk import AgentDefinition

from app.agents import prompts
from app.agents.tools import TOOL_MEMORY_SEARCH, TOOL_MEMORY_WRITE
from app.config import settings

WEB_SEARCH = "WebSearch"
WEB_FETCH = "WebFetch"


def build_subagents(
    worker_model: str | None = None,
    synthesis_model: str | None = None,
) -> dict[str, AgentDefinition]:
    worker = worker_model or settings.worker_model
    synth = synthesis_model or settings.orchestrator_model

    return {
        "baseline-profiler": AgentDefinition(
            description="Parse the baseline company's capability document into a "
            "structured capability profile and store it in memory.",
            prompt=prompts.BASELINE_PROFILER,
            tools=[TOOL_MEMORY_WRITE, TOOL_MEMORY_SEARCH],
            model=worker,
        ),
        "competitor-researcher": AgentDefinition(
            description="Research ONE competitor from the public web and store a "
            "sourced dossier in memory. Invoke once per competitor.",
            prompt=prompts.COMPETITOR_RESEARCHER,
            tools=[WEB_SEARCH, WEB_FETCH, TOOL_MEMORY_WRITE, TOOL_MEMORY_SEARCH],
            model=worker,
        ),
        "news-analyst": AgentDefinition(
            description="Gather recent public news/signals about the competitors "
            "that may affect their roadmap, with sources.",
            prompt=prompts.NEWS_ANALYST,
            tools=[WEB_SEARCH, WEB_FETCH, TOOL_MEMORY_WRITE],
            model=worker,
        ),
        "comparison-analyst": AgentDefinition(
            description="Map competitor capabilities onto the baseline taxonomy "
            "and derive overlaps, whitespace, and market position.",
            prompt=prompts.COMPARISON_ANALYST,
            tools=[TOOL_MEMORY_SEARCH, TOOL_MEMORY_WRITE],
            model=synth,
        ),
        "report-synthesizer": AgentDefinition(
            description="Write the final cited comparison report from the stored "
            "findings and dossiers.",
            prompt=prompts.REPORT_SYNTHESIZER,
            tools=[TOOL_MEMORY_SEARCH],
            model=synth,
        ),
    }
