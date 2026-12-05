"""Opt-in live end-to-end smoke test.

Skipped unless STRATGLENS_RUN_LIVE=1 and an API key are present. Requires
Node.js + the Claude Code CLI installed. This exercises the real harness against
Claude; it costs tokens, so it is never part of the default suite.
"""

import os
import uuid

import pytest

from app.agents.harness import build_options, run_agent
from app.config import settings
from app.memory.store import MemoryStore

RUN_LIVE = os.environ.get("STRATGLENS_RUN_LIVE") == "1"
HAS_KEY = bool(settings.anthropic_api_key or os.environ.get("ANTHROPIC_API_KEY"))

pytestmark = pytest.mark.skipif(
    not (RUN_LIVE and HAS_KEY),
    reason="live test: set STRATGLENS_RUN_LIVE=1 and provide an Anthropic API key",
)


async def test_live_minimal_run():
    store = MemoryStore(collection_name=f"live_{uuid.uuid4().hex}")
    options = build_options(store=store, max_turns=4, max_budget_usd=0.50)
    result = await run_agent(
        "Reply with the single word READY and nothing else. Do not use any tools.",
        options=options,
    )
    assert not result.is_error, result.errors
    assert result.text
    assert result.num_turns >= 1
