"""LLM-as-judge metrics (groundedness, completeness) via the Anthropic Messages
API.

A judge is an async callable ``(report, case) -> MetricResult | None`` (None =
skipped). The default set is empty unless an API key is configured, so the eval
pipeline runs fully offline on its deterministic metrics; the judges layer on
when a key is present. Judges are injectable, so tests pass fakes.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Awaitable, Callable

from app.config import settings
from app.evals.metrics import MetricResult

logger = logging.getLogger("stratglens.evals.judges")

Judge = Callable[[str, dict], Awaitable[MetricResult | None]]

_RUBRICS = {
    "groundedness": (
        "Score how well every factual claim in the report is supported by a "
        "cited source URL (not fabricated). 1.0 = all claims cited and "
        "plausible; 0.0 = unsupported or invented claims."
    ),
    "completeness": (
        "Score how completely the report covers capability overlaps, whitespace/"
        "gaps, market position per competitor, and recent news signals. "
        "1.0 = all four covered with substance; 0.0 = mostly missing."
    ),
}

_JSON_RE = re.compile(r"\{.*\}", re.S)


def _make_judge(metric: str, rubric: str, client, model: str, threshold: float) -> Judge:
    async def judge(report: str, case: dict) -> MetricResult | None:  # pragma: no cover - needs API
        prompt = (
            f"You are grading a competitive-intelligence report.\n\nRUBRIC: {rubric}\n\n"
            f"Competitors: {case.get('competitors')}\n\nREPORT:\n{report}\n\n"
            'Respond ONLY with JSON: {"score": <0..1 float>, "reason": "<one line>"}.'
        )
        try:
            msg = await client.messages.create(
                model=model,
                max_tokens=256,
                messages=[{"role": "user", "content": prompt}],
            )
            text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
            m = _JSON_RE.search(text)
            data = json.loads(m.group(0)) if m else {"score": 0.0, "reason": "unparseable"}
            score = max(0.0, min(1.0, float(data.get("score", 0.0))))
            return MetricResult(
                f"judge_{metric}", round(score, 4), score >= threshold,
                {"reason": data.get("reason", "")},
            )
        except Exception as exc:
            logger.warning("judge %s failed: %s", metric, exc)
            return None

    return judge


def default_judges(threshold: float = 0.7) -> list[Judge]:
    """Build the default judges, or an empty list if no API key is configured."""
    if not settings.anthropic_api_key:
        return []
    try:  # pragma: no cover - needs anthropic + key
        from anthropic import AsyncAnthropic

        client = AsyncAnthropic(api_key=settings.anthropic_api_key)
        return [
            _make_judge(name, rubric, client, settings.judge_model, threshold)
            for name, rubric in _RUBRICS.items()
        ]
    except Exception as exc:  # pragma: no cover
        logger.warning("could not build judges: %s", exc)
        return []
