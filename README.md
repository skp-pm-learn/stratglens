# StratGlens

**StratGlens** is a multi-agent **competitive-intelligence** web app. Give it your own
company's capability profile plus 1–3 competitors, and it researches those competitors
from the public web and produces a structured, cited comparison: capability **overlaps**,
**whitespace / gaps**, each competitor's **market position**, and recent **news signals**
that may affect their roadmap.

It is built on the **Claude Agent SDK** and is also a working **showcase** of modern
agentic engineering — an agentic harness, Skills, memory management, guardrails,
observability/traces, and evaluation pipelines — each made first-class and surfaced in
the API and a thin dashboard.

> **Runs on your laptop.** The API, dashboard, evaluation pipeline, and the full test
> suite run **offline with no API key**. Only a *live agent run* (real web research)
> needs Node.js + the Claude CLI + an Anthropic API key.

---

## Contents

- [What you get](#what-you-get)
- [Quick start (offline, no key)](#quick-start-offline-no-key)
- [Live agent runs (real research)](#live-agent-runs-real-research)
- [Using the dashboard](#using-the-dashboard)
- [Architecture](#architecture)
  - [Overall app](#overall-app)
  - [The agent harness](#the-agent-harness)
  - [Observability: two layers](#observability-two-layers)
- [Configuration](#configuration)
- [Testing & evaluation](#testing--evaluation)
- [Project layout](#project-layout)
- [Troubleshooting](#troubleshooting)

---

## What you get

| Pillar | What it does |
|---|---|
| **Agentic harness** | An orchestrator (Claude Opus) plans a comparison and fans work out to specialized subagents, consuming the Claude Agent SDK message stream. |
| **Subagents** | `baseline-profiler`, `competitor-researcher`, `news-analyst`, `comparison-analyst`, `report-synthesizer` — each focused, cheaper models for research. |
| **Skills** | Reusable analysis procedures in `.claude/skills/*` (capability extraction, competitor research, whitespace, positioning, synthesis). |
| **Memory** | SQLite + Chroma semantic memory, exposed to agents as in-process MCP tools (`memory_write` / `memory_search`). |
| **Guardrails** | SDK hooks that scan for prompt injection / PII, enforce a WebFetch domain policy and cost/iteration caps, and validate the final report. |
| **Observability** | A self-contained SQLite trace timeline (live over SSE) **and** Claude Code's native OpenTelemetry → Grafana, plus optional Langfuse. |
| **Evaluation** | A golden-set harness: deterministic metrics + LLM-as-judge, with regression deltas vs the previous run. |
| **Dashboard** | A thin, no-build UI at `/ui`: start a comparison, watch the live timeline, read the rendered report, explore whitespace, search memory, run evals. |

---

## Quick start (offline, no key)

You need **Python 3.11+**. Everything in this section works with no API key and no network.

**1. Get the code and set up a virtual environment**

```bash
git clone <your-repo-url> stratglens-api
cd stratglens-api
python -m venv .venv
```

Activate it:

```powershell
# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1
```
```bash
# macOS / Linux
source .venv/bin/activate
```

**2. Install dependencies**

```bash
pip install -r requirements.txt
```

**3. (Optional) create a local .env**

```powershell
copy .env.example .env     # Windows
```
```bash
cp .env.example .env       # macOS / Linux
```
Leave the keys blank for offline use.

**4. Run the app**

```bash
uvicorn app.main:app --reload
```

- **Dashboard:** http://127.0.0.1:8000/ui
- **API docs (OpenAPI):** http://127.0.0.1:8000/docs

**5. Try it without a key**

- Open the dashboard → **Evals** tab → **Run eval**: scores the built-in golden dataset
  and shows per-metric results with a regression delta. (Also `python -m app.evals competitive_golden`.)
- Create a baseline company (so memory is seeded), then use the **Memory** tab to search
  by meaning. A *live comparison* needs a key (next section).

---

## Live agent runs (real research)

A live run drives the Claude Agent SDK, which runs the Claude Code CLI as a subprocess.
You need:

1. **Node.js 18+** — <https://nodejs.org> (or `winget install OpenJS.NodeJS.LTS`).
2. **The Claude Code CLI:**
   ```bash
   npm install -g @anthropic-ai/claude-code
   ```
3. **An Anthropic API key** — put it in `.env`:
   ```
   STRATGLENS_ANTHROPIC_API_KEY=sk-ant-...
   ```
   (or run `ant auth login` / set `ANTHROPIC_API_KEY`).

Verify:

```bash
node --version      # >= 18
claude --version    # prints a version
```

Then restart the server, open **New comparison**, paste a capability document (see
`samples/northstar_capabilities.md`), name 1–3 competitors, and click **Create & run**.
A run is capped by `STRATGLENS_MAX_USD_PER_RUN` (default **$5.00**).

---

## Using the dashboard

The dashboard (`/ui`) has five tabs:

- **New comparison** — your company name + capability document + competitors → starts a run.
- **Run** — metric tiles (status, cost, tokens, latency, findings, news) and three sub-tabs:
  - *Live timeline* — the agent stream (orchestrator, subagents, tool calls, guardrail decisions) over SSE.
  - *Report* — the final report rendered with a clickable section outline, collapsible sections, tables, and a raw/rendered toggle.
  - *Analysis & whitespace* — a **whitespace spotlight** (gaps/opportunities), filters by finding type and competitor, confidence meters, linked evidence, and news-signal cards.
- **Traces** — the persisted span timeline + guardrail events for a run.
- **Evals** — run the golden-set eval, read explained metric cards, and browse a **read-only viewer** of the golden dataset.
- **Memory** — semantic search over stored capability profiles, dossiers, and notes.

---

## Architecture

### Overall app

```
Browser (/ui)  ──REST + SSE──►  FastAPI (app/)
   │  POST /companies   (baseline + capability doc → profile + memory seed)
   │  POST /runs        (baseline + competitors → background run)
   ▼
comparison_service.run_comparison
   ├─ GuardrailEngine   (SDK hooks: UserPromptSubmit / PreToolUse / PostToolUse / Stop)
   ├─ RunTracer         (SQLite spans + guardrail rows, live SSE, optional Langfuse)
   └─ harness.run_agent → claude_agent_sdk.query(options)
   ▼
parse_report → Report + Findings + NewsSignals + Sources (SQLite)
   ▼
GET /runs/{id}/report · /findings · /traces · /guardrails · /events (SSE)
```

A comparison is created via `POST /runs` (returns **202** and a `run_id`), then runs as a
background task. The service wires three collaborators around the harness — a
**GuardrailEngine** (hooks), a **RunTracer** (trace sinks + live SSE), and the **harness**
itself — runs the agent to completion, parses the markdown report into structured
`Finding` / `NewsSignal` / `Source` rows, and finalizes the run's cost/token/latency rollup.

The data model (`app/models.py`, SQLModel): `Company`, `CapabilityProfile` / `Capability`,
`Source`, `Run`, `Span`, `Finding`, `NewsSignal`, `Report`, `MemoryItem`, `GuardrailEvent`,
`EvalRun` / `EvalResult`.

### The agent harness

The harness (`app/agents/harness.py`) is the one place the agent loop is configured and
consumed. It is built on the **Claude Agent SDK** (`claude-agent-sdk`) — Claude Code as a
library — not the Messages-API tool runner, because the SDK ships the agent loop,
subagents, Skills, hooks, and built-in WebSearch/WebFetch we want to showcase.

```
                       harness.build_options(...)
                                 │  assembles ClaudeAgentOptions:
                                 │   • model = Opus (orchestrator)
                                 │   • agents = 5 subagent AgentDefinitions
                                 │   • mcp_servers = { memory: memory_write / memory_search }
                                 │   • allowed_tools = Task, WebSearch, WebFetch, memory tools
                                 │   • setting_sources=["project"], skills="all"  → .claude/skills/*
                                 │   • hooks = GuardrailEngine.build_hooks()
                                 │   • max_budget_usd, max_turns, env (API key, OTel)
                                 ▼
   claude_agent_sdk.query(prompt, options)   ──drives──►  Claude Code CLI (Node subprocess)
                                 │
                                 │  async message stream
                                 ▼
            harness.run_agent(...)  translates each SDK message/block into a HarnessEvent
                                 │   (system / text / tool_use / tool_result / result),
                                 │   tagging subagent events, and forwards them to on_event
                                 ▼
          ┌─────────────────────┼──────────────────────────┐
     GuardrailEngine hooks   RunTracer (spans+SSE+Langfuse)   HarnessResult
     fire at each boundary   record every event              (text, cost, tokens, turns)
```

Key pieces:

- **Orchestration & subagents** (`app/agents/subagents.py`, `prompts.py`): the orchestrator
  (Opus) uses the `Task` tool to delegate to five `AgentDefinition`s (Sonnet). Every prompt
  embeds *untrusted-content* rules (treat web/doc text as data; flag injection) and
  *grounding* rules (cite source URLs; never fabricate).
- **Skills** (`.claude/skills/*/SKILL.md`): reusable procedures loaded via
  `setting_sources=["project"]` + `skills="all"` — methodology kept out of brittle prompt strings.
- **Memory tools** (`app/agents/tools.py`): two `@tool`-decorated handlers wrapped in an
  in-process MCP server (`create_sdk_mcp_server`), addressed as `mcp__memory__memory_write`
  / `mcp__memory__memory_search`, backed by SQLite + Chroma (`app/memory/store.py`).
- **Guardrails as hooks** (`app/guardrails/`): pure checks in `checks.py`; `engine.py`
  turns them into SDK `HookMatcher`s — `PreToolUse` denies (domain policy, caps),
  `PostToolUse` warns on untrusted fetched content, `Stop` validates the report's required
  sections + citation count. Every decision is recorded and streamed.
- **Stream → result** (`run_agent`): consumes the SDK stream by duck-typing message/block
  attributes, prefers `ResultMessage.result` for the final text, and rolls up cost, token
  usage, turns, and latency into a `HarnessResult`.

### Observability: two layers

- **Layer A — Claude Code native OpenTelemetry.** Set `STRATGLENS_OTEL_ENABLED=true` and the
  harness passes OTel env vars to the CLI subprocess, which emits `claude_code.token.usage`,
  `claude_code.cost.usage`, session/tool metrics and event logs. A ready-made local stack
  (OTel Collector + Prometheus + Grafana, with a pre-provisioned dashboard) lives in
  [`deploy/observability/`](deploy/observability/README.md):
  ```bash
  docker compose -f deploy/observability/docker-compose.yml up -d
  # Grafana → http://localhost:3000   (dashboard: "Claude Code — StratGlens")
  ```
- **Layer B — in-app traces.** A SQLite span sink gives a self-contained, zero-dependency
  timeline (streamed live over SSE and shown in the Traces tab). Optional **Langfuse**
  (`STRATGLENS_LANGFUSE_ENABLED=true` + keys) adds token/cost/latency dashboards.

Use Layer A for low-effort fleet-level cost/token metrics; use Layer B for semantic,
per-run trace trees with guardrail annotations.

---

## Configuration

All settings use the `STRATGLENS_` env prefix (or an `.env` file).

| Env var | Default | Meaning |
|---|---|---|
| `STRATGLENS_ANTHROPIC_API_KEY` | `""` | Required only for live agent runs / LLM judges. |
| `STRATGLENS_ORCHESTRATOR_MODEL` | `claude-opus-5-5` | Orchestrator + synthesis model. |
| `STRATGLENS_WORKER_MODEL` / `_JUDGE_MODEL` | `claude-sonnet-5-5` | Subagents / LLM-as-judge. |
| `STRATGLENS_MAX_TOOL_CALLS_PER_RUN` | `60` | PreToolUse cap. |
| `STRATGLENS_MAX_FETCHES_PER_RUN` | `40` | WebFetch cap. |
| `STRATGLENS_MAX_USD_PER_RUN` | `5.0` | Per-run budget cap. |
| `STRATGLENS_FETCH_ALLOWED_DOMAINS` / `_BLOCKED_DOMAINS` | `[]` | WebFetch domain policy (blocked wins). |
| `STRATGLENS_LANGFUSE_ENABLED` (+ keys) | `false` | Langfuse tracing (Layer B). |
| `STRATGLENS_OTEL_ENABLED` | `false` | Claude Code OpenTelemetry (Layer A). |
| `STRATGLENS_OTEL_METRICS_EXPORTER` / `_LOGS_EXPORTER` | `otlp` | `console` (local) / `otlp` / `prometheus`. |
| `STRATGLENS_OTEL_EXPORTER_OTLP_ENDPOINT` / `_PROTOCOL` | `localhost:4317` / `grpc` | OTLP collector target. |

See [`.env.example`](.env.example) for the full list.

---

## Testing & evaluation

```bash
pytest -q
```
Hermetic — no network, no API key. The harness is exercised against a mocked SDK stream,
memory against a deterministic embedder, and evals against reference reports. One live
end-to-end smoke test is opt-in (`STRATGLENS_RUN_LIVE=1` + a key).

```bash
python -m app.evals competitive_golden
```
Scores the golden dataset's reference reports and records an `EvalRun` with a regression
delta vs the previous run (also available at `POST /evals/run` and in the Evals tab).

---

## Project layout

```
stratglens-api/
├── app/
│   ├── main.py              # app factory + routers + /ui mount
│   ├── config.py            # settings (models, keys, db, caps, OTel)
│   ├── db.py / models.py / schemas.py
│   ├── agents/              # harness, subagents, prompts, memory MCP tools
│   ├── memory/              # SQLite + Chroma semantic memory
│   ├── guardrails/          # pure checks + SDK hook engine
│   ├── observability/       # event bus/SSE + SQLite trace sink + Langfuse
│   ├── evals/               # metrics, judges, runner, CLI, datasets/
│   ├── comparison*.py       # report parsing + run orchestration
│   └── routers/             # companies, runs, traces, memory, guardrails, evals
├── .claude/skills/          # agent Skills
├── web/index.html           # thin dashboard
├── deploy/observability/    # OTel Collector + Prometheus + Grafana stack
├── samples/                 # sample baseline capability doc
├── scripts/seed_demo.py     # optional demo seeder
├── docs/                    # ARCHITECTURE.md, DOCUMENTATION.md, DEMO.md
└── tests/
```

Deeper references: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) (design + pillar→code map),
[`docs/DOCUMENTATION.md`](docs/DOCUMENTATION.md) (full component reference), and
[`docs/DEMO.md`](docs/DEMO.md) (walkthrough).

---

## Troubleshooting

- **A live run does nothing / errors about the CLI** — ensure `node --version` ≥ 18 and
  `claude --version` works, and that a key is set. The offline features don't need these.
- **`ModuleNotFoundError: greenlet`** — `pip install -r requirements.txt` again (async
  SQLite needs `greenlet`).
- **Port already in use** — run on another port: `uvicorn app.main:app --port 8077`.
- **Grafana shows no data** — confirm `STRATGLENS_OTEL_ENABLED=true`, restart the server,
  and that the stack is up; metric names are at `http://localhost:8889/metrics`.

---

## Notes

- Secrets (`.env`) and runtime data (`data/`) are git-ignored and never committed.
- Model IDs default to the latest Claude models; change them in `.env` if needed.
- This is a demonstration app — review the guardrails and caps before pointing it at
  production budgets or sensitive data.
