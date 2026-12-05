"""Eval runner: score a dataset's reports, persist results, and report
per-metric aggregates plus a regression delta vs the previous run.

The "system under test" (``sut``) maps a case to a report string. By default it
uses the reference report embedded in each golden case (offline, deterministic);
pass a ``sut`` that invokes the live harness to evaluate real runs.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Awaitable, Callable
from pathlib import Path
from statistics import mean

from sqlmodel import select

from app.db import async_session_maker
from app.evals.judges import Judge, default_judges
from app.evals.metrics import DETERMINISTIC_METRICS, MetricResult
from app.models import EvalResult, EvalRun

DATASETS_DIR = Path(__file__).parent / "datasets"

Sut = Callable[[dict], Awaitable[str]]


def load_dataset(name: str) -> dict:
    path = DATASETS_DIR / f"{name}.json"
    if not path.exists():
        raise FileNotFoundError(f"dataset not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


async def _reference_sut(case: dict) -> str:
    return case.get("report", "")


async def run_eval(
    dataset_name: str,
    *,
    dataset: dict | None = None,
    sut: Sut | None = None,
    judges: list[Judge] | None = None,
    label: str | None = None,
    session_maker=async_session_maker,
) -> dict:
    data = dataset or load_dataset(dataset_name)
    cases = data["cases"]
    sut = sut or _reference_sut
    judges = judges if judges is not None else default_judges()

    # Create the EvalRun row up front.
    async with session_maker() as s:
        eval_run = EvalRun(dataset=data.get("name", dataset_name), label=label)
        s.add(eval_run)
        await s.commit()
        await s.refresh(eval_run)
    eval_run_id = eval_run.id

    per_metric: dict[str, list[MetricResult]] = defaultdict(list)
    rows: list[EvalResult] = []

    for case in cases:
        report = await sut(case)
        results: list[MetricResult] = [m(report, case) for m in DETERMINISTIC_METRICS]
        for j in judges:
            jr = await j(report, case)
            if jr is not None:
                results.append(jr)
        for r in results:
            per_metric[r.metric].append(r)
            rows.append(
                EvalResult(
                    eval_run_id=eval_run_id,
                    case_id=case["id"],
                    metric=r.metric,
                    score=r.score,
                    passed=r.passed,
                    detail=r.detail,
                )
            )

    async with session_maker() as s:
        for row in rows:
            s.add(row)
        await s.commit()

    metrics_summary = {
        name: {
            "mean_score": round(mean(r.score for r in rs), 4),
            "pass_rate": round(sum(1 for r in rs if r.passed) / len(rs), 4),
        }
        for name, rs in per_metric.items()
    }
    regression = await _regression(
        session_maker, data.get("name", dataset_name), eval_run_id, metrics_summary
    )

    return {
        "eval_run_id": eval_run_id,
        "dataset": data.get("name", dataset_name),
        "num_cases": len(cases),
        "metrics": metrics_summary,
        "regression": regression,
    }


async def _regression(session_maker, dataset: str, current_id: str, current: dict) -> dict:
    """Delta of each metric's mean vs the most recent prior EvalRun."""
    async with session_maker() as s:
        prior = (
            await s.execute(
                select(EvalRun)
                .where(EvalRun.dataset == dataset, EvalRun.id != current_id)
                .order_by(EvalRun.created_at.desc())
            )
        ).scalars().first()
        if prior is None:
            return {name: None for name in current}
        prior_results = (
            await s.execute(select(EvalResult).where(EvalResult.eval_run_id == prior.id))
        ).scalars().all()

    prior_by_metric: dict[str, list[float]] = defaultdict(list)
    for r in prior_results:
        prior_by_metric[r.metric].append(r.score)

    deltas: dict[str, float | None] = {}
    for name, summary in current.items():
        if name in prior_by_metric:
            deltas[name] = round(summary["mean_score"] - mean(prior_by_metric[name]), 4)
        else:
            deltas[name] = None
    return deltas
