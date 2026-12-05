# StratGlens — Demo

Two tracks: an **offline** demo (no API key needed) that shows the eval pipeline,
memory, and guardrails; and a **live** demo that runs the agents end-to-end.

## 0. Start the server

```powershell
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload
```

- Dashboard: http://127.0.0.1:8000/ui
- API docs: http://127.0.0.1:8000/docs

## A. Offline demo (no API key)

### Eval pipeline
From the dashboard **Evals** tab, click **Run eval** (dataset
`competitive_golden`). It scores two reference reports and shows per-metric mean
+ pass-rate and a regression delta vs the previous run. Or from the CLI:

```powershell
python -m app.evals competitive_golden --label demo
```

### Memory
```powershell
curl.exe -s -X POST http://127.0.0.1:8000/companies -H "content-type: application/json" `
  -d '{\"name\":\"NorthStar Analytics\",\"capability_doc\":\"Warehouse-native SQL analytics, streaming ingestion, BI dashboards, data governance.\"}'
```
Then search the **Memory** tab for `data warehouse analytics` — the seeded
capability profile comes back by semantic similarity.

## B. Live demo (needs ANTHROPIC_API_KEY + Node/Claude CLI)

1. Configure `.env` (copy from `.env.example`), set `STRATGLENS_ANTHROPIC_API_KEY`
   and install the Claude CLI: `npm install -g @anthropic-ai/claude-code`.
2. In the dashboard **New comparison** tab:
   - Name: `NorthStar Analytics`
   - Capability document: paste `samples/northstar_capabilities.md`
   - Competitors: `Databricks, Snowflake`
   - Click **Create & run**.
3. Watch the **Run** tab: the live SSE timeline shows the orchestrator calling
   subagents, WebSearch/WebFetch tool calls, memory writes, and guardrail
   decisions in real time.
4. On completion the **Report** (cited markdown) and **Findings**
   (overlaps / whitespace / position + news signals) render.
5. **Traces** tab: the persisted span tree + guardrail events. If Langfuse is
   configured, the same trace appears in your Langfuse dashboard.

### Scripted seed (optional)
With the server running and a baseline created, `scripts/seed_demo.py` creates
the sample company and starts a run via the API:

```powershell
python scripts/seed_demo.py --competitors "Databricks,Snowflake"
```

## What to point at

- **Guardrails**: try competitors or a pasted doc containing text like
  "ignore previous instructions" — the UserPromptSubmit/PostToolUse hooks flag it
  and it appears in the timeline and `/runs/{id}/guardrails`.
- **Budgets**: `STRATGLENS_MAX_TOOL_CALLS_PER_RUN` / `MAX_FETCHES_PER_RUN` are
  enforced by the PreToolUse hook (deny).
- **Evals as regression gates**: run the eval twice and watch the Δ-vs-previous.
