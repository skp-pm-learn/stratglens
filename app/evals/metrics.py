"""Deterministic eval metrics over a produced comparison report.

Each metric takes ``(report_text, case)`` and returns a :class:`MetricResult`
with a 0..1 score, a pass/fail, and a detail dict. Pure and offline — they reuse
the guardrail checks so the eval measures the same things the guardrails gate.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.guardrails.checks import count_citations, missing_sections

_N_REQUIRED_SECTIONS = 4


@dataclass
class MetricResult:
    metric: str
    score: float
    passed: bool
    detail: dict[str, Any] = field(default_factory=dict)


def citation_coverage(report: str, case: dict) -> MetricResult:
    minimum = int(case.get("min_citations", 3))
    n = count_citations(report)
    score = min(1.0, n / minimum) if minimum else 1.0
    return MetricResult("citation_coverage", round(score, 4), n >= minimum, {"count": n, "min": minimum})


def schema_validity(report: str, case: dict) -> MetricResult:
    missing = missing_sections(report)
    present = _N_REQUIRED_SECTIONS - len(missing)
    score = present / _N_REQUIRED_SECTIONS
    return MetricResult("schema_validity", round(score, 4), not missing, {"missing": missing})


def competitor_coverage(report: str, case: dict) -> MetricResult:
    competitors = case.get("competitors", []) or []
    if not competitors:
        return MetricResult("competitor_coverage", 1.0, True, {"competitors": []})
    low = (report or "").lower()
    hits = [c for c in competitors if c.lower() in low]
    score = len(hits) / len(competitors)
    return MetricResult(
        "competitor_coverage",
        round(score, 4),
        len(hits) == len(competitors),
        {"covered": hits, "missing": [c for c in competitors if c not in hits]},
    )


def keyword_recall(report: str, case: dict) -> MetricResult:
    keywords = case.get("expected_keywords", []) or []
    if not keywords:
        return MetricResult("keyword_recall", 1.0, True, {"keywords": []})
    low = (report or "").lower()
    hits = [k for k in keywords if k.lower() in low]
    score = len(hits) / len(keywords)
    return MetricResult(
        "keyword_recall",
        round(score, 4),
        len(hits) == len(keywords),
        {"found": hits, "missing": [k for k in keywords if k not in hits]},
    )


DETERMINISTIC_METRICS = [
    citation_coverage,
    schema_validity,
    competitor_coverage,
    keyword_recall,
]
