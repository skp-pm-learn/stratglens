"""Seed a demo comparison against a running StratGlens server.

Usage (server must be running, e.g. uvicorn app.main:app):
    python scripts/seed_demo.py --competitors "Databricks,Snowflake"

Creates the sample NorthStar baseline company from samples/northstar_capabilities.md
and starts a comparison run. A live run requires the server to be configured with
an Anthropic API key + the Claude CLI.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "samples" / "northstar_capabilities.md"


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed a StratGlens demo run.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--name", default="NorthStar Analytics")
    parser.add_argument("--competitors", default="Databricks,Snowflake")
    args = parser.parse_args()

    competitors = [c.strip() for c in args.competitors.split(",") if c.strip()]
    doc = SAMPLE.read_text(encoding="utf-8")

    with httpx.Client(base_url=args.base_url, timeout=30) as client:
        co = client.post(
            "/companies",
            json={"name": args.name, "capability_doc": doc, "domain": "northstar.example"},
        )
        co.raise_for_status()
        company_id = co.json()["id"]
        print(f"created company {args.name} ({company_id})")

        run = client.post(
            "/runs",
            json={"baseline_company_id": company_id, "competitors": competitors},
        )
        run.raise_for_status()
        data = run.json()
        print(f"started run {data['run_id']} vs {competitors}")
        print(f"watch: {args.base_url}/ui  (Run tab, run id {data['run_id']})")
        print(f"report when ready: {args.base_url}/runs/{data['run_id']}/report")
    return 0


if __name__ == "__main__":
    sys.exit(main())
