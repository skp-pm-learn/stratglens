"""CLI: python -m app.evals <dataset> [--label LABEL]

Runs the eval against the dataset's reference reports (plus LLM judges when an
API key is configured) and prints the JSON summary. Writes results to the
configured database.
"""

from __future__ import annotations

import argparse
import asyncio
import json

from app.config import DATA_DIR
from app.db import init_db
from app.evals.runner import run_eval


async def _main(dataset: str, label: str | None) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    await init_db()
    summary = await run_eval(dataset, label=label)
    print(json.dumps(summary, indent=2, default=str))


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a StratGlens eval dataset.")
    parser.add_argument("dataset", nargs="?", default="competitive_golden")
    parser.add_argument("--label", default=None)
    args = parser.parse_args()
    asyncio.run(_main(args.dataset, args.label))


if __name__ == "__main__":
    main()
